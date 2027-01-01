"""The comparison of a model with and without lighter tables, on answers that are known."""
import math
import runpy
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "research" / "lighter-tables" / "compare.py"


class Lighter(unittest.TestCase):
    def setUp(self):
        self.compare = runpy.run_path(str(SCRIPT))

    def rows(self, *rows: tuple, first: int = 64) -> dict:
        """Each row: chance of the next token, own choice, chance of the choice as it is, guess."""
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "a.tsv"
            file.write_text("".join(f"0\t{first + i}\t7\t{math.log(chance)}\t{top}\t{math.log(same)}\t{guess}\n" for i, (chance, top, same, guess) in enumerate(rows)))
            return self.compare["read"](str(file))

    def test_the_first_tokens_of_a_text_do_not_count(self):
        self.assertEqual(list(self.rows((0.5, 1, 0.5, 1), (0.5, 1, 0.5, 1), first=63)), [(0, 64)])

    def test_a_choice_that_changes_where_the_model_was_unsure_is_told_from_one_where_it_was_sure(self):
        old = self.rows((0.5, 1, 0.9, 1), (0.5, 2, 0.4, 3), (0.5, 3, 0.8, 3), (0.5, 4, 0.8, 4))
        new = self.rows((0.25, 9, 0.3, 9), (0.25, 9, 0.2, 3), (0.25, 3, 0.8, 9), (0.25, 4, 0.8, 9))
        f = self.compare["figures"](old, new, list(old))
        self.assertEqual((f["other choice"], f["sure and other"], f["guesses right"]), (0.5, 0.25, 0.25))
        self.assertAlmostEqual(f["chance lost"], (0.6 + 0.2) / 4)
        self.assertAlmostEqual(f["perplexity"], 4)
        self.assertAlmostEqual(f["times"], 2)


if __name__ == "__main__":
    unittest.main()
