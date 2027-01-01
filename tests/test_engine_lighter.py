"""engine/lighter.cpp, compiled with the engine's own ggml: lighter copies of a model's tables in a file of their own."""
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from engine_code import compile_program, patched_source

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "server"))
import throwaway  # noqa: F401  first: it points the server at throwaway folders
import gguf_header
import moe_cache_code

GGML = ["ggml/src/ggml.c", "ggml/src/ggml-quants.c", "ggml/src/ggml-threading.cpp", "ggml/src/gguf.cpp"]
F32, Q8_0 = 0, 8


def text(s: str) -> bytes:
    return struct.pack("<Q", len(s)) + s.encode()


def model(path: Path, tables: dict[str, list[float]], width: int = 64) -> Path:
    """A GGUF file of F32 tables, each of one row if no width is given."""
    head, data = b"GGUF" + struct.pack("<IQQ", 3, len(tables), 0), b""
    for name, numbers in tables.items():
        head += text(name) + struct.pack("<IQQIQ", 2, width or len(numbers), len(numbers) // (width or len(numbers)), F32, len(data))
        data += struct.pack(f"<{len(numbers)}f", *numbers)
        data += b"\0" * (-len(data) % 32)
    path.write_bytes(head + b"\0" * (-len(head) % 32) + data)
    return path


class Lighter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        keep = tempfile.TemporaryDirectory()
        cls.addClassCleanup(keep.cleanup)
        cls.dir = Path(keep.name)
        source = patched_source(cls.dir)
        (source / "ggml/src/ggml-version.h").write_text(moe_cache_code.VERSION)
        cls.program = compile_program(source, str(REPO / "engine" / "lighter.cpp"), GGML, cls.dir)
        cls.numbers = [((i * 37) % 201 - 100) / 50 for i in range(64 * 48)]

    def lighter(self, source: Path, which: str, kind: str = "q8_0", *more: str | Path) -> subprocess.CompletedProcess:
        return subprocess.run([self.program, self.dir / "out.gguf", kind, which, source, *more], capture_output=True, text=True)

    def tables(self) -> tuple[dict, dict[str, bytes]]:
        """The settings of the file it wrote, and the bytes of every table."""
        data = (self.dir / "out.gguf").read_bytes()
        settings, tables = gguf_header.parse_header(data, len(data))
        start = len(data) - tables[-1]["offset"] - tables[-1]["bytes"]
        return settings, {t["name"]: data[start + t["offset"]:][:t["bytes"]] for t in tables}

    def test_the_tables_keep_their_numbers(self):
        wanted = {"a.weight": self.numbers, "b.weight": self.numbers[::-1]}
        self.assertEqual(self.lighter(model(self.dir / "m.gguf", wanted), ".").returncode, 0)
        tables = self.tables()[1]
        self.assertEqual(list(tables), list(wanted))
        for name, numbers in wanted.items():
            self.assertEqual(len(tables[name]), len(numbers) // 32 * 34)
            for block in range(len(numbers) // 32):
                scale, *whole = struct.unpack_from("<e32b", tables[name], 34 * block)
                for number, got in zip(numbers[32 * block:][:32], whole, strict=True):
                    self.assertAlmostEqual(number, scale * got, delta=0.51 * scale + 1e-3)

    def test_only_the_tables_asked_for_are_taken_and_never_lookup_tables_or_experts(self):
        names = ["blk.0.attn_q.weight", "output.weight", "token_embd.weight", "per_layer_token_embd.weight", "blk.0.ffn_up_exps.weight"]
        source = model(self.dir / "m.gguf", dict.fromkeys(names, self.numbers))
        for which, taken in ((".", names[:2]), ("f32$", names[:2]), ("^output", names[1:2])):
            self.assertEqual(self.lighter(source, which).returncode, 0)
            self.assertEqual(list(self.tables()[1]), taken)
        self.assertEqual(self.lighter(source, "q6_K$").returncode, 1)

    def test_the_columns_that_a_text_used_most_are_kept_closest(self):
        source = model(self.dir / "m.gguf", {"a.weight": self.numbers})
        used = [1000.0 if column % 32 == 5 else 0.001 for column in range(64)]

        def off(*more) -> float:
            self.assertEqual(self.lighter(source, ".", "q4_0", *more).returncode, 0)
            table, total = self.tables()[1]["a.weight"], 0.0
            for at in range(5, len(self.numbers), 32):       # a block is its scale and 32 numbers of 4 bits, the second 16 in the high halves
                scale, halves = struct.unpack_from("<e16s", table, 18 * (at // 32))
                total += abs(self.numbers[at] - scale * ((halves[5] & 15) - 8))
            return total
        matters = model(self.dir / "used.gguf", {"a.weight.in_sum2": used, "a.weight.counts": [2.0]}, width=0)
        self.assertLess(off("--matters", matters), off() / 2)
        other = model(self.dir / "used.gguf", {"b.weight.in_sum2": used, "b.weight.counts": [2.0]}, width=0)
        self.assertEqual(self.lighter(source, ".", "q4_0", "--matters", other).returncode, 1)

    def test_the_file_says_which_model_it_was_made_from(self):
        said = []
        for numbers in (self.numbers, self.numbers, [0.5, *self.numbers[1:]]):
            self.lighter(model(self.dir / "m.gguf", {"a.weight": numbers}), ".")
            said.append(self.tables()[0]["nonos.lighter.of"])
        self.assertEqual(said[0], said[1])
        self.assertNotEqual(said[0], said[2])

    def test_a_model_that_cannot_be_read_leaves_the_file_from_before(self):
        self.lighter(model(self.dir / "m.gguf", {"a.weight": self.numbers}), ".")
        before = (self.dir / "out.gguf").read_bytes()
        cut = self.dir / "cut.gguf"
        cut.write_bytes((self.dir / "m.gguf").read_bytes()[:-100])
        self.assertEqual(self.lighter(cut, ".").returncode, 1)
        self.assertEqual((self.dir / "out.gguf").read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
