"""Split work is the same work: the engine's own cache code between the router and the two passes, against formal/NonosFormal/Split.lean.

copy, fetch, queue_ahead, fetch_queued and copy_b are compiled word for word, with the real reads from a real file. Only the
GPU is made up (formal/real/late_gpu.h): it works as late as it may, which is when a race shows. It looks at every byte it uses.
"""

import os
import random
import re
import shutil
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import engine_code
from lean_model import verdicts

LAYERS, EXPERTS, SIZES, SLOTS = 5, 12, (5000, 300), 13        # as in formal/real/split_cache.h
SPLIT_WAYS = [{}, {"LLAMA_MOE_QUEUE": "1"}, {"LLAMA_MOE_EARLY": "4"}, {"LLAMA_MOE_QUEUE": "1", "LLAMA_MOE_EARLY": "4"},
              {"LLAMA_MOE_DIRECT_MAPS": "1"}, {"LLAMA_MOE_FOLLOW": "0"}]
VERSION = "".join(f"#define GGML_{n}\n" for n in ('VERSION "test"', 'COMMIT "test"', "VERSION_MAJOR 1", "VERSION_MINOR 1", "VERSION_PATCH 1"))


def cache_code(source: Path) -> str:
    """The engine's file up to the end of struct impl, without the constructor: that one needs a loaded model."""
    path = source / "src" / "llama-moe-cache.cpp"
    text = path.read_text()
    text = text[:text.index(impl := engine_code.function(path, "struct llama_moe_cache::impl {")) + len(impl)]
    text, n = re.subn(r"^    impl\(const llama_model & model.*?^    }\n", "    impl() {}\n", text, flags=re.M | re.S)
    if n != 1:
        raise AssertionError("the constructor of the cache was not found")
    helpers = "".join(engine_code.function(path, h) for h in ("int32_t llama_moe_cache::route_protect() {", "float llama_moe_cache::route_need() {"))
    return '#define private public\n#include "llama-moe-cache.h"\n#undef private\n' + text + helpers


class SplitWork(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="ggfat-split-"))
        cls.addClassCleanup(shutil.rmtree, cls.tmp, ignore_errors=True)
        src = engine_code.patched_source(cls.tmp)
        (cls.tmp / "moe_cache_impl.inc").write_text(cache_code(src))
        (cls.tmp / "ggml-version.h").write_text(VERSION)
        cls.program = engine_code.compile_program(src, "split_main.cpp", [
            "ggml/src/ggml.c", "ggml/src/ggml-threading.cpp", "src/llama-mmap.cpp", "src/llama-impl.cpp"], cls.tmp, flags=["-fsanitize=address", "-g"])
        experts = bytearray()
        for il in range(LAYERS):
            for ip, size in enumerate(SIZES):
                for e in range(EXPERTS):
                    experts += bytes((i * 7 + il * 53 + ip * 101 + e * 29 + (i >> 8) * 13) & 255 for i in range(size))
        cls.model = cls.tmp / "experts.bin"
        cls.model.write_bytes(experts + b"more")
        cls.seeds = random.Random(20270103).sample(range(10**6), 6)

    def runs(self, ways, stops="0"):
        """(what was set, the lines printed) for every way, kind of memory and seed. The program itself stops at a wrong byte."""
        def one(job):
            way, writable, seed = job
            out = subprocess.run([str(self.program), str(self.model), str(seed), "60", writable, stops], capture_output=True, text=True, timeout=100,
                                 env={**os.environ, **way, "ASAN_OPTIONS": "detect_leaks=0", "LLAMA_MOE_IO_THREADS": "4"})
            return job, out
        jobs = [(way, writable, seed) for way in ways for writable in "10" for seed in self.seeds]
        with ThreadPoolExecutor(4) as pool:
            for job, out in pool.map(one, jobs):
                found = re.findall(r"WRONG.*|ERROR: AddressSanitizer: \S+|not provided.*", out.stderr)
                self.assertEqual(out.returncode, 0, f"{job}: {found or out.stderr[-500:]}")
                yield job, out.stdout.splitlines()

    def test_both_passes_together_use_each_picked_expert_once_and_whole(self):
        lines, want, in_a, in_b = [], [], 0, 0
        for job, printed in self.runs(SPLIT_WAYS):
            self.assertEqual(len(printed), 60 * LAYERS)
            for kind in range(2):                       # layers of one kind share their slots
                passes, slots = [], []
                for il, picks, a, b in (p.split("/") for p in printed):
                    if int(il) % 2 == kind:
                        read = sorted({(int(e), s) for e, s in zip(picks.split(","), b.split(","), strict=True) if s != "-1"})
                        passes.append(f"{il}/{picks}/{','.join(f'{e}:{s}' for e, s in read) or '-'}")
                        slots.append(f"{a}/{b}")
                        in_a, in_b = in_a + len(picks.split(",")) - b.count(",") - 1 + b.split(",").count("-1"), in_b + len(read)
                lines.append(f"S {SLOTS} " + ";".join(passes))
                want.append((job, ";".join(slots)))
        for line, (job, real), lean in zip(lines, want, verdicts(lines), strict=True):
            self.assertEqual(real, lean, f"{job}: {line[:200]}")
        self.assertGreater(min(in_a, in_b), 1000, "one of the two passes had hardly any work")

    def test_one_pass_alone_uses_each_picked_expert_once_and_whole(self):
        for job, printed in self.runs([{"LLAMA_MOE_SPLIT": "0"}, {"LLAMA_MOE_SPLIT": "0", "LLAMA_MOE_EARLY": "4"}]):
            self.assertEqual(len(printed), 60 * LAYERS, job)

    def test_a_stop_between_the_passes_leaves_no_read_behind(self):
        new = sum(printed.count("new") for _, printed in self.runs(SPLIT_WAYS, stops="1"))
        self.assertGreater(new, 100, "hardly any answer was stopped")


if __name__ == "__main__":
    unittest.main()
