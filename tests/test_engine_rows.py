"""Two to eight rows against weights that are read once (LLAMA_METAL_ROWS=own): the engine's Metal kernels, compiled out of the patch,
run on the processor against the same weights unpacked one by one."""
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

import engine_code

PROGRAM = """#include "metal_on_cpu.h"
%(structs)s
%(table)s
%(kernels)s
static float weight(const block_q6_K & b, int i) {
    const int low = b.ql[i/128*64 + i%%64], at = i%%128/32;
    const int q = ((i%%128 < 64 ? low : low >> 4) & 15) | ((b.qh[i/128*32 + i%%32] >> 2*at & 3) << 4);
    return (float) b.d*b.scales[i/16]*(q - 32);
}
static float weight(const block_iq4_xs & b, int i) {
    const int g = i/32, scale = (b.scales_l[g/2] >> 4*(g%%2) & 15) | ((b.scales_h >> 2*g & 3) << 4);
    return (float) b.d*(scale - 32)*kvalues_iq4nl_f[b.qs[g*16 + i%%16] >> (i%%32 < 16 ? 0 : 4) & 15];
}
template<typename block, typename F> bool right(int nr1, int nr0, int rows, int heights, int batches, int shared, F run) {
    const int nb = 3, cols = nb*256, nsg = 2, kinds = batches/shared;
    std::vector<block> x(nb*heights*kinds);
    for (size_t i = 0; i < x.size()*sizeof(block); ++i) { ((uint8_t *) x.data())[i] = rand(); }
    for (auto & b : x) { b.d = (half) (0.001*(1 + rand() %% 9)); }
    std::vector<float> y(cols*rows*batches), out(heights*rows*batches, NAN);
    for (auto & v : y) { v = (rand() %% 2001 - 1000)/1000.0f; }
    ggml_metal_kargs_mul_mv_ext args = {};
    args.ne00 = args.ne10 = cols; args.ne01 = args.ne0 = heights; args.ne02 = kinds; args.ne11 = args.ne1 = rows; args.ne12 = batches;
    args.nb01 = nb*sizeof(block); args.nb02 = args.nb03 = args.nb01*heights;
    args.nb11 = cols*4; args.nb12 = args.nb13 = args.nb11*rows;
    FC_rows_nsg = nsg; FC_rows_ne12 = batches; FC_rows_r2 = shared; FC_rows_r3 = 1;
    for (uint32_t m = 0; m < (uint32_t) batches; ++m) for (uint32_t c = 0; c < (uint32_t) ((rows + nr1 - 1)/nr1); ++c) for (uint32_t r = 0; r < (uint32_t) ((heights + nr0*nsg - 1)/(nr0*nsg)); ++r)
        for (int sg = 0; sg < nsg; ++sg) { simdgroup([&](int lane) { run(args, (const char *) x.data(), (const char *) y.data(), (char *) out.data(), uint3{ r, c, m }, lane, sg); }); }
    for (int m = 0; m < batches; ++m) for (int c = 0; c < rows; ++c) for (int r = 0; r < heights; ++r) {
        double sum = 0, size = 0;
        for (int i = 0; i < cols; ++i) { const double p = (double) weight(x[(m/shared*heights + r)*nb + i/256], i%%256)*y[(m*rows + c)*cols + i]; sum += p; size += std::abs(p); }
        if (!(std::abs(out[(m*rows + c)*heights + r] - sum) <= 1e-5*size)) { printf("%%d rows, %%d x %%d, batch %%d: %%g and not %%g\\n", rows, r, c, m, out[(m*rows + c)*heights + r], sum); return false; }
    }
    return true;
}
#define BOTH(nr1, nr0, rows) \\
    for (int heights : { 1, 5, 8 }) for (int shared : { 1, 2 }) { \\
        float values[32]; \\
        if (!right<block_q6_K>(nr1, nr0, rows, heights, 2, shared, [](auto & a, auto x, auto y, auto d, uint3 g, int l, int s) { kernel_nonos_rows_q6_K<nr1, nr0>(a, x, y, d, g, l, s); })) return 1; \\
        if (!right<block_iq4_xs>(nr1, nr0, rows, heights, 2, shared, [&](auto & a, auto x, auto y, auto d, uint3 g, int l, int s) { kernel_nonos_rows_iq4_xs<nr1, nr0>(a, x, y, d, values, g, l, s); })) return 1; \\
    }
int main() {
    BOTH(2, 2, 2) BOTH(3, 2, 3) BOTH(4, 2, 4) BOTH(5, 1, 5) BOTH(6, 1, 6) BOTH(8, 1, 7) BOTH(8, 1, 8)
    puts("right");
}
"""
WAYS = """#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <initializer_list>
enum ggml_type { %(types)s };
struct ggml_tensor { ggml_type type; int64_t ne[2]; size_t nb[2]; const ggml_tensor * src[2]; };
static size_t ggml_type_size(ggml_type) { return 4; }
static bool ggml_is_transposed(const ggml_tensor * t) { return t->nb[0] > t->nb[1]; }
%(enum)s
%(chooser)s
int main() {
    for (ggml_type type : { GGML_TYPE_Q6_K, GGML_TYPE_IQ4_XS, GGML_TYPE_IQ3_S, GGML_TYPE_IQ2_S })
        for (int rows : { 1, 2, 8, 9 }) {
            ggml_tensor w = { type, { 512, 4 }, { 4, 512 }, {} }, x = { GGML_TYPE_F32, { 512, rows }, { 4, 2048 }, {} }, op = { GGML_TYPE_F32, { 4, rows }, { 4, 16 }, { &w, &x } };
            putchar('0' + nonos_rows_for(&op));
        }
}
"""


class Rows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.source = engine_code.patched_source(Path(cls.tmp.name))

    def compiled(self, name, text, *more):
        folder = Path(self.tmp.name)
        (folder / f"{name}.cpp").write_text(text)
        subprocess.run(["c++", "-std=c++17", "-O1", "-w", "-g", "-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-I", str(Path(__file__).parent),
                        f"{name}.cpp", *more, "-o", name], cwd=folder, check=True)
        return folder / name

    def test_every_row_gets_the_sum_of_its_own_numbers_with_every_weight(self):
        metal, common = self.source / "ggml/src/ggml-metal", (self.source / "ggml/src/ggml-common.h").read_text()
        kernels = (metal / "kernels/nonos_rows.metal").read_text().replace('#include "common.h"', "")
        kernels = re.sub(r"constant short (\w+) +\[\[function_constant.*", r"static short \1;", kernels)
        structs = [re.search(r"typedef struct \{[^}]*\} " + name + ";", text)[0] for name, text in
                   (("block_q6_K", common), ("block_iq4_xs", common), ("ggml_metal_kargs_mul_mv_ext", (metal / "ggml-metal-impl.h").read_text()))]
        table = re.search(r"constexpr constant static float kvalues_iq4nl_f.*?;", (metal / "kernels/common.h").read_text(), re.S)[0]
        program = self.compiled("rows", PROGRAM % {"structs": "\n".join(structs), "table": table, "kernels": re.sub(r"\[\[.*?\]\]", "", kernels)})
        done = subprocess.run([program], capture_output=True, text=True, timeout=60)
        self.assertEqual((done.stdout, done.returncode), ("right\n", 0), done.stderr[-800:])

    def test_a_way_that_cannot_do_an_operation_leaves_it_to_llama_cpp(self):
        metal = self.source / "ggml/src/ggml-metal"
        chooser = engine_code.passage(metal / "ggml-metal-common.cpp", "static const char * const NONOS_ROWS_NAMES[]", "// the fewest src1 rows at which")
        enum = re.search(r"enum nonos_rows \{.*?\};", (metal / "ggml-metal-common.h").read_text())[0]
        program = self.compiled("ways", WAYS % {"types": ", ".join(sorted(set(re.findall(r"GGML_TYPE_\w+", chooser)) | {"GGML_TYPE_IQ2_S"})), "enum": enum, "chooser": chooser})
        for way, said in ((None, "0000" * 4), ("fast", "0000" * 4), ("one", "0110" * 4), ("ext", "0220" * 3 + "0000"), ("mm", "0440" * 4), ("own", "0550" * 2 + "0000" * 2)):
            env = {k: v for k, v in os.environ.items() if k != "LLAMA_METAL_ROWS"} | ({"LLAMA_METAL_ROWS": way} if way else {})
            self.assertEqual(subprocess.run([program], env=env, capture_output=True, text=True, timeout=20).stdout, said, way)


if __name__ == "__main__":
    unittest.main()
