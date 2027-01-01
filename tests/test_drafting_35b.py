"""The count of right guesses: the page says what the script prints, and the script counts small cases right."""
import runpy
import subprocess
import sys
import unittest
from pathlib import Path

FOLDER = Path(__file__).resolve().parent.parent / "research" / "drafting-35b"


class Drafting35B(unittest.TestCase):
    def setUp(self):
        self.count = runpy.run_path(str(FOLDER / "guesses.py"))
        # the text is 1 2 3 4 5: from 1 two guesses are right and the third is not, from 4 the first is right
        self.run_ = {"tokens": [1, 2, 3, 4, 5], "guesses": [[[2, .9], [3, .5], [9, .5]], [], [], [[5, .8], [6, .1], [7, .1]], []]}

    def test_the_page_shows_what_the_script_prints(self):
        said = subprocess.run([sys.executable, str(FOLDER / "guesses.py")], capture_output=True, text=True, check=True).stdout.strip()
        self.assertIn(said, (FOLDER / "README.md").read_text())

    def test_guesses_count_up_to_the_first_wrong_one(self):
        self.assertEqual(self.count["passes"](self.run_, 1000, self.count["fixed"](3)), [(3, 2), (3, 1)])
        self.assertEqual(self.count["per_pass"]([(3, 2), (3, 1)]), 2.5)

    def test_a_dropped_guess_is_paid_for(self):
        """Below 0.4 in all, the third guess of the first pass and the second of the next are made and not sent."""
        ms = 2 * self.count["PASS"] + 5 * (3 + 2) + 1 * (2 + 1)
        self.assertAlmostEqual(self.count["with_floor"](self.run_, .4, 3, 5, 1), 1000 * 5 / ms)

    def test_a_kept_guess_in_the_notes_is_refused(self):
        sys.path.insert(0, str(FOLDER))
        self.addCleanup(sys.path.remove, str(FOLDER))
        import collect
        self.assertEqual(collect.parsed("7 1 2:0.9:3:4\n8 2 5:0.25:6:7\n"), {"tokens": [1, 2], "guesses": [[[2, 0.9]], [[5, 0.25]]]})
        with self.assertRaises(ValueError):
            collect.parsed("7 1 2:0.9:3:4\n9 2 5:0.25:6:7\n")
        run = {"tokens": [1, 2, 3], "guesses": [[[2, .9], [3, .8], [7, .7], [8, .6]], [[9, .5], [9, .4], [9, .3]], [[4, .9]]]}
        self.assertEqual([len(ahead) for ahead in collect.that_count(run)["guesses"]], [3, 2, 1])


if __name__ == "__main__":
    unittest.main()
