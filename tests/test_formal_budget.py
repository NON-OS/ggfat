"""The expert cache keeps to its memory, and lends it to a long prompt: the engine's code against formal/NonosFormal/Budget.lean and Slots.lean.

The code runs word for word. The cache and the scheduler around it only count bytes, so what the big chunks really need on a
computer is not tested here.
"""

import random
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import throwaway  # noqa: F401  first: it points the server at throwaway folders
import engine
import engine_code
import moe_cache_code
from lean_model import verdicts

MIB = 1 << 20
SCALES = 2              # kinds of scale a tensor can have, LLAMA_MOE_CACHE_SCALE_COUNT


def lending_code(source: Path) -> dict:
    """The pieces of src/llama-context.cpp and .h that formal/real/lending_main.cpp includes."""
    code, head = source / "src" / "llama-context.cpp", source / "src" / "llama-context.h"
    return {"state": engine_code.passage(head, "    struct {\n        uint32_t chunk = 0; // 0: off", "} reading;"),
            "start": engine_code.passage(code, "        if (cparams.moe_cache_size > 0) {\n            moe_cache = std::make_unique", "\n        }\n\n        sched_reserve();"),
            "switch": engine_code.passage(code, "    if (cparams.moe_cache_size > 0 && !moe_cache) {", "\n    }\n")
            + engine_code.passage(code, "    if (reading.chunk > 0) {\n        // the last chunks", "\n    }\n"),
            "stopped": engine_code.passage(code, "            if (status == GGML_STATUS_ABORTED && moe_cache) {", "\n            }\n"),
            "change": "".join(engine_code.function(code, f) for f in ("void llama_context::set_reading(bool on) {", "void llama_context::new_moe_cache(bool on) {"))}


def sizing_code(source: Path) -> str:
    """The part of the cache's constructor that gives out the slots, as a function."""
    path = source / "src" / "llama-moe-cache.cpp"
    size = engine_code.passage(path, "        n_zero = cpu_share > 0.0f ?", "\n        };\n")
    share = engine_code.passage(path, "        for (group & g : groups) {\n            const device & d", "                continue;\n            }\n")
    return "    impl() {}\n    void give_slots(size_t size, double split_sum) {\n" + size + share + "        }\n    }\n"


class Budget(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="ggfat-budget-"))
        cls.addClassCleanup(shutil.rmtree, cls.tmp, ignore_errors=True)
        src = engine_code.patched_source(cls.tmp)
        for name, code in lending_code(src).items():
            (cls.tmp / f"reading_{name}.inc").write_text(code + "\n")
        moe_cache_code.write(src, cls.tmp, instead=sizing_code(src))
        cls.lending = engine_code.compile_program(src, "lending_main.cpp", [], cls.tmp)
        cls.sizing = engine_code.compile_program(src, "slots_main.cpp", moe_cache_code.FILES, cls.tmp)
        cls.rng = random.Random(20270105)

    def compare(self, program, real_lines, lean_lines):
        out = subprocess.run([str(program)], input="\n".join(real_lines) + "\n", capture_output=True, text=True, timeout=120)
        self.assertEqual(out.returncode, 0, out.stderr[-500:])
        got = out.stdout.splitlines()
        for case, real, lean in zip(lean_lines, got, verdicts(lean_lines), strict=True):
            self.assertEqual(real, lean, case)
        return got

    def test_a_long_prompt_borrows_from_the_cache_and_gives_it_back(self):
        real, lean, limits = [], [], []
        for i in range(600):
            chunk, mib = self.rng.choice([(1024, 3072), (512, 100), (8, 1), (0, 0), (1024, 0), (8192, 3072), (1024, 99999)])
            big, size = self.rng.choice([4096, 8192]), self.rng.randint(1, 12000) * MIB
            usual_work, big_work = self.rng.randint(1, 900) * MIB, self.rng.randint(900, 7000) * MIB
            lends = chunk > 0 and mib > 0 and chunk < big
            sizes = [1, 2, 31, 32, 33, 300, 2 * chunk, 2 * chunk + 1, big]
            calls = ",".join(str(max(1, self.rng.choice(sizes))) + "!" * (self.rng.random() < 0.15) for _ in range(self.rng.randint(1, 30)))
            setting = f"{chunk},{mib}" if chunk or i % 2 else self.rng.choice(["-", "0", "off", "1024"])
            real.append(f"{setting} {big} {size} {usual_work if lends else big_work} {big_work} {calls}")
            lean.append(f"M {chunk} {mib} {big} {size} {usual_work if lends else big_work} {big_work} {calls}")
            limits.append(max(size + usual_work, min(mib * MIB, size) + big_work) if lends else size + big_work)
        got = self.compare(self.lending, real, lean)
        self.assertTrue(all(int(g.split(",")[-1]) <= limit for g, limit in zip(got, limits, strict=True)))
        self.assertGreater(sum(bool(re.search(r"\b1:\d+:", g)) for g in got), 200)

    def after(self, calls):
        """What is left after each call: a cache of 10 GiB, of which a long prompt leaves 3, with 1 byte to work in and 2 for big chunks."""
        out = subprocess.run([str(self.lending)], input=f"1024,3072 8192 {10240 * MIB} 1 2 {calls}\n", capture_output=True, text=True, timeout=60, check=True)
        return [re.sub(r":\d+$", "", state) for state in out.stdout.split(",")[:-1]]

    def test_after_a_cache_that_did_not_fit_the_next_call_has_one(self):
        whole, lent = f"0:{10240 * MIB}:1", f"1:{3072 * MIB}:2"
        for calls, want in (("5000?,300", ["ended", whole]), ("5000?,5000", ["ended", lent]), ("5000?,1", ["ended", whole]),
                            ("5000,1?,300", [lent, "ended", whole]), ("5000,1?,5000", [lent, "ended", lent]), ("300?,300", [whole, whole])):
            self.assertEqual(self.after(calls), want, calls)

    def test_a_long_prompt_without_memory_for_big_chunks_is_read_in_the_usual_ones(self):
        whole = f"0:{10240 * MIB}:1"
        self.assertEqual(self.after("5000%,5000%,300,1,5000"), [whole] * 5)

    def test_the_slots_fit_in_the_budget(self):
        real, lean = [], []
        for _ in range(400):
            used, share = self.rng.choice([(4, 0), (8, 0), (10, 0.5), (70, 0.5)])
            split, others = self.rng.randint(1, 30), self.rng.choice([0, self.rng.randint(1, 30)])
            groups, hosts = [], 0
            for _ in range(self.rng.randint(1, 4)):
                layers, experts = self.rng.randint(1, 9), self.rng.choice([16, 100, 160])
                tensors = [self.rng.randint(1, 5000) for _ in range(self.rng.randint(1, 3))]
                rows = [self.rng.choice([0, 0, 1, 64]) for _ in range(SCALES * len(tensors))]
                host = layers * experts * sum(tensors)
                hosts += host
                groups.append(f"{layers}/{experts}/{host}/{self.rng.choice([0, 7])}/{','.join(map(str, tensors))}/{','.join(map(str, rows))}")
            case = f"{self.rng.randint(1, hosts * 2)} {split} {split + others} {self.rng.choice([1, 32, 128, 16384])} {used}"
            real.append(f"{case} {share} {';'.join(groups)}")
            lean.append(f"B {case} {min(used, 64) if share else 0} {';'.join(groups)}")
        slots = [int(n) for line in self.compare(self.sizing, real, lean) for n in line.split(",")]
        self.assertGreater(len(set(slots)), 100)
        self.assertGreater(slots.count(0), 20)

    def test_the_server_only_lends_what_the_cache_can_spare(self):
        """Every cache size at which the server switches the big chunks on leaves the cache bigger than what it keeps while it reads."""
        spec = {"engine": "nonos", "moe_cache": {"reserve_gb": 8}, "args": ["-c", "32768", "-ub", "1024", "-b", "1024"]}
        with mock.patch("engine.sys.platform", "darwin"), mock.patch.object(engine, "engine_binary", return_value=str(self.lending)), \
                mock.patch.object(engine, "_can", {}), mock.patch.object(engine.Path, "read_bytes", return_value=b"nonos_read"), mock.patch.dict("os.environ"):
            engine.os.environ.pop(engine.READ, None)
            for context in ("32768", "262144"):
                spec["args"][1] = context
                on = []
                for mib in range(1024, 20000, 512):
                    with mock.patch.object(engine, "moe_cache_mib", return_value=mib):
                        on += [mib] if engine.reads_big(spec) else []
                self.assertGreater(len(on), 10)
                lean = verdicts([f"M {engine.big_reads(1024)[engine.READ].replace(',', ' ')} {engine.read_chunk(spec['args'])} {m * MIB} 0 0 4000,1" for m in on])
                self.assertEqual(lean, [f"1:{engine.READ_CACHE * MIB}:0:2,0:{m * MIB}:0:3,{m * MIB}" for m in on])


if __name__ == "__main__":
    unittest.main()
