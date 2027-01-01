"""Guessing from the first words of the vocabulary only (LLAMA_DRAFT_VOCAB): the engine's own rule, compiled out of the patch."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import engine_code

FEW, MARK = 1000, 5000           # the short list holds the words 0 to 999, and from 5000 on come the marks of a chat
PROGRAM = """#include "nonos-words.h"
#include <cstdio>
enum { MARK = 5000 };
// per line: how many tokens, and then the tokens of the text so far. Out: 1 when the next step has to score every word
int main() {
    auto words = nonos_draft_words::from_env();
    for (int n; scanf("%d", &n) == 1;) {
        std::vector<int32_t> text(n);
        for (auto & t : text) { if (scanf("%d", &t) != 1) return 1; }
        words.all = words.needs_all(text, [](int32_t t) { return t >= MARK; });
        putchar('0' + words.all);
    }
}
"""


class Words(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        folder = Path(cls.tmp.name)
        (folder / "words.cpp").write_text(PROGRAM)
        subprocess.run(["c++", "-std=c++17", "-O1", "-g", "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
                        "-I", str(engine_code.patched_source(folder) / "common"), "words.cpp", "-o", "words"], cwd=folder, check=True)

    def every_word(self, *texts, few=str(FEW)):
        """For each text in turn: does the step after it score every word?"""
        env = {k: v for k, v in os.environ.items() if k != "LLAMA_DRAFT_VOCAB"} | ({"LLAMA_DRAFT_VOCAB": few} if few else {})
        lines = "\n".join(" ".join(map(str, [len(t), *t])) for t in texts)
        out = subprocess.run([f"{self.tmp.name}/words"], input=lines, env=env, capture_output=True, text=True, timeout=20)
        self.assertEqual(out.returncode, 0, out.stderr[-600:])
        return [c == "1" for c in out.stdout]

    @staticmethod
    def text(outside, of=256):
        return [FEW + 1] * outside + [7] * (of - outside)

    def test_without_the_switch_every_word_is_scored(self):
        for few in (None, "0", "-5", "many"):
            self.assertEqual(self.every_word(self.text(0), few=few), [True], few)

    def test_a_text_in_a_language_the_list_does_not_hold_gets_every_word(self):
        self.assertEqual(self.every_word(self.text(0), self.text(200)), [False, True])

    def test_only_the_last_part_of_the_text_counts(self):
        self.assertEqual(self.every_word(self.text(256) + self.text(0)), [False])
        self.assertEqual(self.every_word(self.text(0) + self.text(256)), [True])

    def test_a_text_on_the_border_does_not_change_the_list_at_every_step(self):
        between = self.text(24)                                                  # between one word in 16 and one in 8
        self.assertEqual(self.every_word(self.text(0), between, between), [False] * 3)
        self.assertEqual(self.every_word(self.text(200), between, between), [True] * 3)

    def test_the_marks_of_a_short_chat_are_no_foreign_words(self):
        self.assertEqual(self.every_word([MARK, 7, 8, MARK + 1, MARK, 9, MARK + 2]), [False])

    def test_no_text_at_all_is_safe(self):
        self.assertEqual(len(self.every_word([])), 1)
