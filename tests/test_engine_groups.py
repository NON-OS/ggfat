"""Sparse attention in groups of tokens: the switch, and the memory it is there for, read out of the patch."""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_engine_passes import PATCH

CXX = shutil.which("c++")
PROGRAM = """#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
%s
int main() { qsa_group(); printf("%%lld", (long long) qsa_group()); }
"""


def added() -> str:
    part = re.search(r"^diff --git a/src/models/qwen4exp\.cpp .*?(?=^diff --git |\Z)", PATCH.read_text(), re.M | re.S)
    return "\n".join(line[1:] for line in part[0].splitlines() if line.startswith("+") and not line.startswith("+++"))


class Groups(unittest.TestCase):
    @unittest.skipUnless(CXX, "needs a C++ compiler")
    def test_a_chunk_goes_through_at_once_unless_asked(self):
        function = re.search(r"^static int64_t qsa_group\(\) \{.*?^}", added(), re.M | re.S)
        self.assertIsNotNone(function, "the patch has no switch for groups")
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "t.cpp").write_text(PROGRAM % function[0])
            subprocess.run([CXX, "-std=c++17", "t.cpp", "-o", "t"], cwd=folder, check=True)
            for asked, group in ((None, "0"), ("0", "0"), ("-5", "0"), ("1024", "1024")):
                env = {k: v for k, v in os.environ.items() if k != "LLAMA_QSA_GROUP"} | ({"LLAMA_QSA_GROUP": asked} if asked else {})
                ran = subprocess.run([f"{folder}/t"], env=env, capture_output=True, text=True, check=True)
                self.assertEqual(ran.stdout, group, asked)

    def test_the_groups_are_not_gathered_in_a_tensor_that_lives_as_long_as_the_graph(self):
        """A tensor without an operation gets its memory before anything runs: one for each layer was 2.3 GB for chunks of 8,192."""
        self.assertIn("ggml_set_2d_inplace", added())
        self.assertNotIn("ggml_new_tensor", added())


if __name__ == "__main__":
    unittest.main()
