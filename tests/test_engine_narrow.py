"""Which way the GPU multiplies a BF16 table with a few tokens, asked of the patched engine's own rule.

Measured on a MacBook Air M5 on 1 January 2027, engine/rows_bench.cpp of 117b53e, no model: 320 x 10240 with 3 tokens took 111 us
the way llama.cpp takes from 1 to 3 tokens and 64 to 65 us the way it takes from 4 on; 10240 x 320 took 62 and 65."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from engine_code import function, patched_source

CXX = shutil.which("c++")
PROGRAM = """#include "ggml.h"
#include <cstdio>
#include <initializer_list>
%s
int main() {
    for (ggml_type type : {GGML_TYPE_BF16, GGML_TYPE_Q6_K, GGML_TYPE_F32}) {
        for (auto shape : {std::initializer_list<int64_t>{320, 10240}, {10240, 320}, {2560, 2560}}) {
            ggml_tensor t{};
            t.type = type; t.ne[0] = shape.begin()[0]; t.ne[1] = shape.begin()[1];
            printf("%%d ", (int) ggml_metal_mul_mv_mma_rows_min(&t));
        }
    }
}
"""


@unittest.skipUnless(CXX, "needs a C++ compiler")
class Narrow(unittest.TestCase):
    def test_only_a_bf16_table_of_many_short_rows_changes_its_way(self):
        with tempfile.TemporaryDirectory() as folder:
            source = patched_source(Path(folder))
            rule = function(source / "ggml/src/ggml-metal/ggml-metal-common.cpp", "static int64_t ggml_metal_mul_mv_mma_rows_min(")
            (Path(folder) / "t.cpp").write_text(PROGRAM % rule)
            subprocess.run([CXX, "-std=c++17", f"-I{source}/ggml/include", "t.cpp", "-o", "t"], cwd=folder, check=True)
            said = subprocess.run([f"{folder}/t"], capture_output=True, text=True, check=True).stdout.split()
        self.assertEqual([int(x) for x in said], [2, 4, 4, 2, 2, 2, 6, 6, 6])


if __name__ == "__main__":
    unittest.main()
