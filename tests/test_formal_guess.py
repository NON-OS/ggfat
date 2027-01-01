"""Guessing does not change the answer: llama.cpp's own sampling code against the Lean model in formal/NonosFormal/Guess.lean.

common/sampling.cpp, its samplers and its grammar are compiled whole out of the patched llama.cpp. Only the model is made
up (formal/real/guess_model.h): its numbers depend on the tokens before a position and on nothing else. A real GPU can
break that, and this test cannot see it.
"""

import random
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import engine_code
from lean_model import verdicts

LONG = 16       # tokens written in each case
ENDS = {"10", "11"}


class Guessing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="ggfat-guess-"))
        cls.addClassCleanup(shutil.rmtree, cls.tmp, ignore_errors=True)
        src = engine_code.patched_source(cls.tmp)
        replay = engine_code.function(src / "tools/server/server-context.cpp", "static std::vector<llama_token> server_accept_replay(")
        (cls.tmp / "server_accept_replay.inc").write_text(replay)
        cls.program = engine_code.compile_program(src, "guess_main.cpp", [
            "common/sampling.cpp", "common/reasoning-budget.cpp", "src/llama-sampler.cpp", "src/llama-grammar.cpp", "src/llama-impl.cpp"], cls.tmp)
        cls.rng = random.Random(20270101)

    def engine(self, cases):
        out = subprocess.run([str(self.program)], input="\n".join(cases) + "\n", capture_output=True, text=True, timeout=120)
        self.assertEqual(out.returncode, 0, out.stderr[-500:])
        self.assertEqual(len(out.stdout.splitlines()), len(cases))
        return out.stdout.splitlines()

    def befores(self, n):
        return [",".join(str(self.rng.randrange(12)) for _ in range(self.rng.randint(1, 9))) for _ in range(n)]

    def guesses(self, answer):
        """Guesses for a whole answer: right ones, half right ones, wrong ones and none."""
        out, at = [], 0
        while at < len(answer):
            want = self.rng.randint(0, 8)
            guess = answer[at:at + want]
            keep = len(guess)
            if guess and self.rng.random() < 0.6:
                keep = self.rng.randrange(len(guess))
                guess = [*guess[:keep], str(self.rng.randrange(12)), *(str(self.rng.randrange(12)) for _ in guess[keep + 1:])]
            out.append(",".join(guess) or "-")
            at += max(1, keep)
        return ";".join(out)

    def cases(self, sampler, n):
        """(tokens before, guesses, the answer written one by one by the real sampler)"""
        befores = self.befores(n)
        ones = self.engine([f"one {sampler} {b} {LONG}" for b in befores])
        return [(b, self.guesses(one.split(";")), one.split(";")) for b, one in zip(befores, ones, strict=True)]

    def test_the_engine_keeps_the_tokens_the_model_keeps(self):
        cases = self.cases("plain", 1500)
        lines = [f"{way} plain {b} {g}" for b, g, _ in cases for way in ("guess", "again")] + [f"one plain {b} {LONG}" for b, _, _ in cases]
        for line, real, lean in zip(lines, self.engine(lines), verdicts(["G " + x for x in lines]), strict=True):
            self.assertEqual(real, lean, line)

    def test_no_guess_changes_the_answer(self):
        for sampler in ("plain", "repeats", "grammar", "probabilities"):
            cases = self.cases(sampler, 600)
            kept = 0
            for way in ("guess", "again"):
                for (before, guess, one), got in zip(cases, self.engine([f"{way} {sampler} {b} {g}" for b, g, _ in cases]), strict=True):
                    passes = [p.split(",") for p in got.split(";")]
                    tokens = [t for p in passes for t in p]
                    both = min(len(tokens), len(one))
                    self.assertEqual(tokens[:both], one[:both], f"{way} {sampler} after {before} with {guess}")
                    kept += sum(len(p) - 1 for p in passes)
            self.assertGreater(kept, 1000, f"{sampler}: hardly any guess was right, so this tested nothing")

    def test_an_end_of_answer_is_the_last_token_a_pass_keeps(self):
        seen = 0
        cases = self.cases("plain", 1500)
        for (before, guess, _), got in zip(cases, self.engine([f"guess plain {b} {g}" for b, g, _ in cases]), strict=True):
            for g, p in zip(guess.split(";"), got.split(";"), strict=True):
                new, guessed = p.split(","), 0 if g == "-" else g.count(",") + 1
                for i, t in enumerate(new):
                    if t in ENDS:
                        seen += 1
                        self.assertTrue(i + 1 == len(new) or i + 1 == guessed, f"after {before}: {g} gave {p}")
        self.assertGreater(seen, 100)


if __name__ == "__main__":
    unittest.main()
