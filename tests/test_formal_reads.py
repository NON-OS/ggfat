"""Reads cover the tensor: every request the engine makes to the disk for a prompt, against formal/NonosFormal/Reads.lean.

llama_moe_fast_upload and the read-ahead for long prompts run word for word on a real file. The test program notes each
pread, and looks at every byte that arrives and every byte that must stay as it was.
"""

import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from itertools import groupby
from pathlib import Path

import engine_code
import moe_cache_code
from lean_model import verdicts

BLOCK, PART = 4096, 256 << 20        # as in moe_fast_read_one on Linux and llama_moe_fast_upload
FILE = 9_000_001                     # ends in the middle of a block


@unittest.skipUnless(sys.platform == "linux", "a Mac reads in another way, and the test notes requests through a Linux call")
class Reads(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="ggfat-reads-"))
        cls.addClassCleanup(shutil.rmtree, cls.tmp, ignore_errors=True)
        src = engine_code.patched_source(cls.tmp)
        moe_cache_code.write(src, cls.tmp)
        cls.program = engine_code.compile_program(src, "reads_main.cpp", moe_cache_code.FILES, cls.tmp)
        cls.rng = random.Random(20270104)
        cls.file = cls.tmp / "model.bin"
        cls.file.write_bytes(cls.rng.randbytes(FILE))

    def compare(self, file, cases, kb):
        """cases: (way, start of the tensor, bytes of an expert, which experts are wanted)"""
        out = subprocess.run([str(self.program), str(file)], input="".join(f"{w} {s} {b} {e}\n" for w, s, b, e in cases), capture_output=True,
                             text=True, timeout=120, env={"LLAMA_MOE_FAST_PROMPT_KB": str(kb), "LLAMA_MOE_IO_THREADS": "4"})
        self.assertEqual(out.returncode, 0, out.stderr[-500:])
        lines = []
        for way, start, size, wanted in cases:
            at, ranges = start, []
            for want, run in groupby(wanted):
                n = len(list(run)) * size
                ranges += [f"{at}:{n}"] if want == "1" else []
                at += n
            piece = 2048 if way == "ahead" else kb
            lines.append(f"D {BLOCK} {piece * 1024} {PART if way == 'staged' else 0} {','.join(ranges)}")
        requests = 0
        for case, real, lean in zip(cases, out.stdout.splitlines(), verdicts(lines), strict=True):
            want = sorted(tuple(map(int, r.split(":"))) for r in lean.split(","))
            self.assertEqual(real, ",".join(f"{a}:{b}" for a, b in want), case)
            requests += len(want)
        return requests

    def test_every_request_is_the_one_the_model_makes(self):
        for kb in (64, 100, 2048):
            cases = []
            for i in range(240):
                experts = self.rng.randint(1, 12)
                size = self.rng.choice([1, 4096, 65536, 65537, self.rng.randint(1, FILE // experts)])
                size = min(size, FILE // experts)
                spare = FILE - size * experts
                start = self.rng.choice([0, spare, spare // 4096 * 4096, self.rng.randint(0, spare)])        # also right up to the end of the file
                wanted = "".join(self.rng.choice("0111") for _ in range(experts - 1)) + "1"
                cases.append((("direct", "staged", "ahead")[i % 3], start, size, wanted))
            self.assertGreater(self.compare(self.file, cases, kb), 300)

    def test_a_range_bigger_than_one_part_is_read_whole(self):
        big = self.tmp / "big.bin"
        with open(big, "wb") as f:           # mostly a hole, with something to find around the border between the parts
            f.truncate(PART + 3_000_000)
            for at in (5, PART - 70_000, PART + 2_900_000):
                f.seek(at)
                f.write(self.rng.randbytes(90_000))
        self.addCleanup(big.unlink)
        self.assertGreater(self.compare(big, [("staged", 5, PART + 2_999_995, "1")], 16384), 16)


if __name__ == "__main__":
    unittest.main()
