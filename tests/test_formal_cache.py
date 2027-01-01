"""The expert cache is never wrong: the engine's moe_cache_lru against the Lean model in formal/NonosFormal/Cache.lean.

The struct is copied word for word out of the patched llama.cpp and planned with random passes. Lean is given the slots the
engine chose, says whether each choice was allowed, and has to arrive at the same tables.
"""

import os
import random
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import engine_code
from lean_model import verdicts

HEAD = ["static bool moe_follow_enabled() {", "struct moe_cache_lru {"]


class ExpertCache(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="ggfat-cache-"))
        cls.addClassCleanup(shutil.rmtree, cls.tmp, ignore_errors=True)
        code = engine_code.patched_source(cls.tmp) / "src" / "llama-moe-cache.cpp"
        (cls.tmp / "moe_cache_lru.inc").write_text("".join(engine_code.function(code, h) for h in HEAD))
        cls.program = engine_code.compile_program(cls.tmp, "cache_main.cpp", [], cls.tmp, flags=["-D_GLIBCXX_ASSERTIONS"])
        cls.cases = cls.make_cases(random.Random(20270102), 400)

    @staticmethod
    def make_cases(rng, n):
        out = []
        for i in range(n):
            layers, experts = rng.randint(1, 4), rng.randint(2, 12)
            slots = rng.randint(1, layers * experts + 2)
            used = rng.randint(1, min(4, experts))
            zero, cpu = (rng.randint(1, 4), rng.randint(1, 3)) if i % 4 == 0 else (0, 0)
            passes = []
            for k in range(rng.randint(5, 40)):
                liked = rng.sample(range(experts), max(used, experts // 2))      # some experts are picked more often
                picks = [e for _ in range(rng.randint(1, 4)) for e in rng.sample(liked if rng.random() < 0.7 else range(experts), used)]
                passes.append((k % layers, used, picks))
            out.append((layers, experts, slots, zero, cpu, passes))
        return out

    def engine(self, follow):
        lines = [f"{la} {ex} {sl} {z} {c} " + ";".join(f"{il}/{u}/{','.join(map(str, p))}" for il, u, p in ps)
                 for la, ex, sl, z, c, ps in self.cases]
        out = subprocess.run([str(self.program)], input="\n".join(lines) + "\n", capture_output=True, text=True, timeout=120,
                             env={**os.environ, "LLAMA_MOE_FOLLOW": follow})
        self.assertEqual(out.returncode, 0, out.stderr[-500:])
        return [[p.split("/") for p in line.split(";")] for line in out.stdout.splitlines()]

    def test_the_tables_are_those_of_the_model_for_both_rules_of_choice(self):
        for follow in ("1", "0"):
            lines, want = [], []
            for (la, ex, sl, _, _, passes), got in zip(self.cases, self.engine(follow), strict=True):
                done = [(il, p, g) for (il, _, p), g in zip(passes, got, strict=True) if g != ["full"]]
                if not done:
                    continue
                lines.append(f"C {la} {ex} {sl} " + ";".join(f"{il}/{','.join(map(str, p))}/{g[1]}" for il, p, g in done))
                want.append(";".join(f"{g[3]}/{g[4]}" for _, _, g in done))
            self.assertGreater(len(lines), 300)
            for line, real, lean in zip(lines, want, verdicts(lines), strict=True):
                self.assertEqual(real, lean, line)

    def test_every_expert_a_pass_picks_is_there_or_left_to_the_processor(self):
        given_away = on_cpu = refused = 0
        for follow in ("1", "0"):
            for (la, ex, sl, zero, _, passes), got in zip(self.cases, self.engine(follow), strict=True):
                before = ["-1"] * (la * ex)
                for (il, used, picks), g in zip(passes, got, strict=True):
                    if g == ["full"]:
                        self.assertGreater(len(set(picks)), sl)
                        refused += 1
                        continue
                    hits, fills, cpu, held, after = g[0], g[1], g[2], g[3].split(","), g[4].split(",")
                    filled = {int(f.split(":")[0]) for f in fills.split(",")} if fills != "-" else set()
                    place = {int(e): int(s) for e, s in (f.split(":") for f in cpu.split(","))} if cpu != "-" else {}
                    left = set(place)
                    for t in range(0, len(picks), used):        # a place holds the result of one expert for each token
                        of_token = [place[e] for e in picks[t:t + used] if e in place]
                        self.assertEqual(len(of_token), len(set(of_token)))
                        self.assertTrue(all(sl <= p < sl + zero for p in of_token))
                    missing = {e for e in picks if before[il * ex + e] == "-1"}
                    self.assertEqual(filled | left, missing)
                    self.assertFalse(filled & left)
                    self.assertEqual(int(hits), len(set(picks)) - len(missing))
                    for e in set(picks) - left:
                        self.assertEqual(held[int(after[il * ex + e])], str(il * ex + e))
                    given_away += sum(1 for b, a in zip(before, after, strict=True) if b != "-1" and a == "-1")
                    on_cpu += len(left)
                    before = after
        self.assertGreater(min(given_away, on_cpu, refused), 100, "the cases do not reach every branch")


if __name__ == "__main__":
    unittest.main()
