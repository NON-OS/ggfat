"""The user can stop an answer at any moment: the engine's expert cache, stopped at random places, never uses memory that is gone.

A cache goes and a new one comes after every stop and around every long prompt, while threads may still read experts into the
old one. The engine's code for that runs word for word (formal/real/stops_main.cpp says what is made up), under the address
sanitizer and the thread sanitizer. This is a test and no proof: it finds only what its random runs come across.
"""

import os
import re
import shutil
import subprocess
import tempfile
import unittest
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import engine_code
import moe_cache_code

LAYERS, EXPERTS, SIZES = 6, 12, (20000, 300, 9000)        # as in formal/real/stops_cache.h
AHEAD = {"LLAMA_MOE_PROMPT_AHEAD": "3"}                     # as the server sets it for long prompts
WAYS = [AHEAD, {**AHEAD, "LLAMA_MOE_EARLY": "8"}, {**AHEAD, "LLAMA_MOE_QUEUE": "1"}, {**AHEAD, "LLAMA_MOE_QUEUE": "1", "LLAMA_MOE_EARLY": "12"},
        {"LLAMA_MOE_DIRECT_MAPS": "1", "LLAMA_MOE_EARLY": "4"}, {**AHEAD, "LLAMA_MOE_SPLIT": "0", "LLAMA_MOE_EARLY": "8"}]
WRONG = r"WRONG.*|ERROR: AddressSanitizer: \S+|WARNING: ThreadSanitizer: .*|GGML_ASSERT.*|not provided.*"


class Stops(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="ggfat-stops-"))
        cls.addClassCleanup(shutil.rmtree, cls.tmp, ignore_errors=True)
        src = engine_code.patched_source(cls.tmp)
        pieces = moe_cache_code.lending_code(src)
        pieces["picks"] = engine_code.passage(src / "src" / "llama-context.h", "    struct copy_experts_info {", "    copy_experts_info copy_experts;\n")
        pieces["change"] += engine_code.function(src / "src" / "llama-context.cpp", "bool llama_context::sched_copy_experts(")

        def program(sanitizer):
            out = cls.tmp / sanitizer
            out.mkdir()
            for name, code in pieces.items():
                (out / f"reading_{name}.inc").write_text(code + "\n")
            (out / "moe_cache_class.inc").write_text(moe_cache_code.class_code(src))
            moe_cache_code.write(src, out)
            return engine_code.compile_program(src, "stops_main.cpp", moe_cache_code.FILES, out, flags=[f"-fsanitize={sanitizer}", "-g"])
        with ThreadPoolExecutor(2) as pool:
            cls.address, cls.thread = pool.map(program, ("address", "thread"))
        cls.model = cls.tmp / "experts.bin"
        cls.model.write_bytes(b"".join(bytes((i * 7 + il * 53 + ip * 101 + e * 29 + (i >> 8) * 13) & 255 for i in range(size))
                                       for il in range(LAYERS) for ip, size in enumerate(SIZES) for e in range(EXPERTS)) + b"more")

    def runs(self, program, ways, seeds, calls, one_in):
        """Runs every way with every seed. Returns what happened in all of them together, and the lines each one printed."""
        def one(job):
            way, seed = job
            return job, subprocess.run([str(program), str(self.model), str(seed), str(calls), str(seed % 2), str(one_in)], capture_output=True, text=True, timeout=100,
                                       env={**os.environ, **way, "LLAMA_MOE_IO_THREADS": "4", "ASAN_OPTIONS": "detect_leaks=0", "TSAN_OPTIONS": "halt_on_error=1"})
        seen, printed = Counter(), []
        with ThreadPoolExecutor(4) as pool:
            for job, out in pool.map(one, [(way, seed) for way in ways for seed in seeds]):
                self.assertEqual(out.returncode, 0, f"{job}: {re.findall(WRONG, out.stderr)[:3] or out.stderr[-500:]}")
                printed.append([line.split(":") for line in out.stdout.splitlines()])
                self.assertEqual(len(printed[-1]), calls, job)
                seen["stopped"] += sum(result == "2" for _, result, _ in printed[-1])
                seen["long prompts"] += out.stderr.count("nonos_read: a long prompt")
                for what, line in (("read ahead", r"read ahead for prompts: (\d+) weights used"), ("read early", r"read early: \d+ experts, (\d+) of them needed")):
                    seen[what] += sum(map(int, re.findall(line, out.stderr)))
        return seen, printed

    def test_a_stop_at_any_place_leaves_no_read_behind_and_no_wrong_expert(self):
        seen, _ = self.runs(self.address, WAYS, range(1, 7), 50, 60)
        for what in ("stopped", "long prompts", "read ahead", "read early"):
            self.assertGreater(seen[what], 200, seen)

    def test_no_two_threads_use_the_same_memory_at_once(self):
        seen, _ = self.runs(self.thread, WAYS[:4], (1, 2), 20, 60)
        for what in ("stopped", "long prompts", "read ahead", "read early"):
            self.assertGreater(seen[what], 20, seen)

    def test_memory_does_not_grow_with_every_long_prompt(self):
        early = {**AHEAD, "LLAMA_MOE_EARLY": "8"}
        seen, printed = self.runs(self.address, [early], (1, 2, 3), 300, 0)
        self.assertGreater(seen["long prompts"], 100)
        for lines in printed:
            held = [int(held) for tokens, _, held in lines if tokens == "1"]        # with the whole cache, one token after the other
            self.assertLess(max(held[-10:]), 1.3 * max(held[10:20]), "the memory of early reads stays when their cache goes")


if __name__ == "__main__":
    unittest.main()
