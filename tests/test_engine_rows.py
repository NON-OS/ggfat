"""engine/rows_bench.cpp on a small table: it stops when its two ways of reading do not give the same numbers."""
import random
import re
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

from engine_code import compile_program, patched_source
from test_engine_lighter import GGML, text

import moe_cache_code

REPO = Path(__file__).resolve().parent.parent
Q4_0, ROWS = 2, 20_000


class Rows(unittest.TestCase):
    def test_both_ways_read_the_same_numbers_also_where_a_row_reaches_into_the_next_block(self):
        with tempfile.TemporaryDirectory() as folder:
            source = patched_source(Path(folder))
            (source / "ggml/src/ggml-version.h").write_text(moe_cache_code.VERSION)
            program = compile_program(source, str(REPO / "engine" / "rows_bench.cpp"), GGML, Path(folder))
            head = b"GGUF" + struct.pack("<IQQ", 3, 1, 0) + text("per_layer_token_embd.weight") + struct.pack("<IQQIQ", 2, 128, ROWS, Q4_0, 0)
            draw = random.Random(1)
            row = b"".join(struct.pack("<e16s", 1 + block / 7, draw.randbytes(16)) for block in range(4 * 97))
            model = Path(folder) / "m.gguf"
            model.write_bytes(head + b"\0" * (-len(head) % 32) + (row * (ROWS * 4 // (4 * 97) + 1))[:ROWS * 72])
            said = subprocess.run([program, model], capture_output=True, text=True)
        self.assertEqual((said.returncode, said.stderr), (0, ""))
        self.assertEqual(re.findall(r"^(\d+) rows, ms", said.stdout, re.M), ["88", "67646"])


if __name__ == "__main__":
    unittest.main()
