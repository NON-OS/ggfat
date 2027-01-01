"""The offsets of the matrix unit of Intel processors, compiled out of the patch. engine/amx_check.cpp checks the products themselves."""
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from engine_code import PATCH

CXX = shutil.which("c++")
PROGRAM = """#include <cstdint>
#include <initializer_list>
#include <cstdio>
struct ggml_tensor { int64_t ne[4]; size_t nb[4]; };
%s
int main() {
    ggml_tensor shared = {{64, 8, 1, 1}, {4, 256, 2048, 2048}}, own = {{64, 8, 3, 2}, {4, 256, 2048, 6144}};
    for (auto * t : {&shared, &own}) {
        for (int i = 0; i < 6; ++i) { printf("%%lld ", (long long) ggml_batch_offset_src0(t, i, 3)); }
    }
}
"""


def added() -> str:
    part = re.search(r"^diff --git a/\S*amx/mmq\.cpp .*?(?=^diff --git |\Z)", PATCH.read_text(), re.M | re.S)
    return "\n".join(line[1:] for line in part[0].splitlines() if line.startswith("+") and not line.startswith("+++")) if part else ""


class MatrixUnit(unittest.TestCase):
    @unittest.skipUnless(CXX, "needs a C++ compiler")
    def test_a_weight_shared_by_all_batches_is_never_read_past_its_end(self):
        function = re.search(r"^inline int64_t ggml_batch_offset_src0.*?^}", added(), re.M | re.S)
        self.assertIsNotNone(function, "the patch has no offset of its own for the weight")
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "t.cpp").write_text(PROGRAM % function[0])
            subprocess.run([CXX, "-std=c++17", "t.cpp", "-o", "t"], cwd=folder, check=True)
            said = subprocess.run([f"{folder}/t"], capture_output=True, text=True, check=True).stdout.split()
        self.assertEqual([int(x) for x in said], [0] * 6 + [0, 2048, 4096, 6144, 8192, 10240])

    def test_offsets_in_bytes_are_added_to_bytes(self):
        """Added to a float pointer, they pointed four times too far: wrong numbers, and some of them past the end."""
        uses = re.findall(r"\(([a-z_ ]+) \*\) ?\(?\(?([a-z]+ )?([a-z]+) ?\*\) ?dst->data \+ dst_offset\)", added())
        self.assertEqual([kind for *_, kind in uses], ["char"] * 3)


if __name__ == "__main__":
    unittest.main()
