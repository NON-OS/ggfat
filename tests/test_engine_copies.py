"""Copying text of the prompt (LLAMA_SPEC_COPY): the engine's code, compiled out of the patch, writes an edited file back from the old one.

The model is played by the finished text: it takes the tokens of a copy that are right, and then writes one of its own."""
import random
import subprocess
import tempfile
import unittest
from itertools import chain
from pathlib import Path

import engine_code

PROGRAM = """#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <string>
#include <vector>
#define LOG_DBG(...)
typedef int32_t llama_token;
typedef std::vector<llama_token> llama_tokens;
%s
// per line: the way (0 as llama.cpp, 1 ours), size_ngram, size_mgram, tokens of the prompt, tokens of the answer, and then both
int main() {
    int way, n, m, a, b;
    while (scanf("%%d %%d %%d %%d %%d", &way, &n, &m, &a, &b) == 5) {
        llama_tokens text(a + b);
        for (auto & t : text) { if (scanf("%%d", &t) != 1) return 1; }
        common_ngram_simple_config config { (uint16_t) n, (uint16_t) m };
        common_ngram_copy copy;
        for (int i = a + 1; i < a + b;) {       // the first token is the model's own
            llama_tokens history(text.begin(), text.begin() + i - 1);
            llama_tokens out = way ? copy.draft(config, history, text[i - 1]) : common_ngram_simple_draft(config, history, text[i - 1]);
            int right = 0;
            while (right < (int) out.size() && i + right < a + b && out[right] == text[i + right]) right++;
            printf("%%d/%%d ", right, (int) out.size());
            i += right + 1;
        }
        puts("");
    }
}
"""


class Copies(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        folder = Path(cls.tmp.name)
        source = engine_code.patched_source(folder) / "common"
        pieces = [engine_code.function(source / "ngram-map.h", "struct common_ngram_simple_config {"),
                  engine_code.function(source / "ngram-map.h", "struct common_ngram_copy {"),
                  engine_code.function(source / "ngram-map.cpp", "llama_tokens common_ngram_simple_draft("),
                  engine_code.function(source / "ngram-map.cpp", "llama_tokens common_ngram_copy::draft(")]
        (folder / "copies.cpp").write_text(PROGRAM % "\n".join(pieces))
        subprocess.run(["c++", "-std=c++17", "-O1", "-g", "-fsanitize=address,undefined", "-fno-sanitize-recover=all", "copies.cpp", "-o", "copies"],
                       cwd=folder, check=True)
        cls.old = [1000 + i for i in range(600)]                      # no token twice, so a copy can only come from its own place

    def passes(self, prompt, answer, way=1, key=12, most=48):
        """(right, sent) of every pass."""
        line = " ".join(map(str, [way, key, most, len(prompt), len(answer), *prompt, *answer]))
        out = subprocess.run([f"{self.tmp.name}/copies"], input=line, capture_output=True, text=True, timeout=20)
        self.assertEqual(out.returncode, 0, out.stderr[-600:])
        return [tuple(map(int, p.split("/"))) for p in out.stdout.split()]

    def alone(self, passes):
        """How many passes after the first copy had nothing to copy."""
        sent = [s for _, s in passes]
        return sent[next(i for i, s in enumerate(sent) if s):].count(0)

    def test_a_copy_doubles_while_it_is_right_and_never_gets_longer_than_allowed(self):
        sent = [s for _, s in self.passes(self.old, self.old) if s]
        self.assertEqual(sent[:5], [12, 24, 48, 48, 48])
        for most in (20, 5):
            self.assertEqual(max(s for _, s in self.passes(self.old, self.old, most=most)), most)

    def test_only_the_first_lines_have_nothing_to_copy(self):
        self.assertEqual(sum(s == 0 for _, s in self.passes(self.old, self.old)), 11)      # until 12 tokens are there

    def test_after_a_change_it_goes_on_with_four_equal_tokens(self):
        new = [5, 6, 7]
        for what, answer, wait in (("one token is another", [*self.old[:200], 5, *self.old[201:]], 3), ("something is added", self.old[:200] + new + self.old[200:], 5),
                                   ("something is gone", self.old[:200] + self.old[260:], 2)):
            ours, before = self.passes(self.old, answer), self.passes(self.old, answer, way=0)
            self.assertLessEqual(self.alone(ours), wait + 1, what)
            self.assertGreaterEqual(self.alone(before), 10, what)
            self.assertEqual(ours[-1][0], min(ours[-1]), what)

    def test_after_a_change_a_copy_is_short_again(self):
        sent = [s for _, s in self.passes(self.old, [*self.old[:300], 5, *self.old[301:]]) if s]
        self.assertIn(12, sent[sent.index(48):])

    def test_text_that_is_not_in_the_prompt_is_never_guessed(self):
        self.assertEqual({s for _, s in self.passes(self.old, list(range(5000, 5400)))}, {0})

    def test_any_text_is_safe_and_edits_take_fewer_passes_than_before(self):
        rng, ours, before = random.Random(20270101), 0, 0
        for _ in range(60):
            few = rng.choice([2, 5, 50, 4000])
            old = [rng.randrange(few) for _ in range(rng.randint(1, 700))]
            new = list(old)
            for _ in range(rng.randint(0, 6)):
                at = rng.randint(0, len(new))
                new[at:at + rng.randint(0, 20)] = [rng.randrange(few) for _ in range(rng.randint(0, 20))]
            new.append(1)
            key, most = rng.randint(1, 14), rng.randint(1, 60)
            ours += len(self.passes(old, new, 1, key, most))
            before += len(self.passes(old, new, 0, key, most))
        self.assertLess(ours, before)

    def test_text_that_only_looks_like_the_old_one_is_soon_left_alone(self):
        phrase, dice = list(range(12)), random.Random(1)
        always_another = [t for _ in range(40) for t in (*phrase, *(dice.randrange(10**4, 10**9) for _ in range(20)))]
        new = [t for _ in range(40) for t in (*phrase, *(dice.randrange(10**4, 10**9) for _ in range(20)))]
        self.assertIn(sum(s > 0 for _, s in self.passes(always_another, new)), range(1, 4))
        self.assertGreater(sum(s > 0 for _, s in self.passes(always_another, new, way=0)), 30)       # llama.cpp tries every time

    def test_a_good_copy_makes_up_for_earlier_misses(self):
        phrase, dice = list(range(12)), random.Random(2)
        misses = [[*phrase, *(dice.randrange(10**4, 10**9) for _ in range(20))] for _ in range(6)]
        new = [[*phrase, 7, 8, 9] for _ in range(3)]
        seen = self.passes([*chain(*misses), *self.old], [*chain(*new), *self.old[:300], 5, *self.old[301:]])
        self.assertLess(max([r for r, s in seen if s][:2]), 6)        # misses
        good = seen[seen.index((48, 48)):]
        self.assertEqual([s for _, s in good].count(0), 4)            # the four tokens after the change


if __name__ == "__main__":
    unittest.main()
