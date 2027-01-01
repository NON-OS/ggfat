"""What big chunks need in memory: the page says what the script prints, and the measured setups come out as they went."""
import contextlib
import io
import runpy
import unittest
from pathlib import Path

FOLDER = Path(__file__).resolve().parent.parent / "research" / "chunk-memory"


class ChunkMemory(unittest.TestCase):
    def setUp(self):
        self.script = runpy.run_path(str(FOLDER / "needs.py"))

    def test_the_page_shows_what_the_script_prints(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.script["main"]()
        self.assertIn(out.getvalue(), (FOLDER / "README.md").read_text())

    def test_what_ggfat_runs_today_fits(self):
        for context, chunk in ((32768, 8192), (131072, 4096)):
            self.assertLessEqual(self.script["needs"](context, chunk, 3072), self.script["FITS"])

    def test_groups_need_less_than_the_whole_tables_but_not_less_than_none(self):
        for chunk, working in self.script["IN_GROUPS"].items():
            self.assertLess(working, self.script["WORKING"][131072][chunk])
            self.assertGreater(working, self.script["without_tables"](chunk))


if __name__ == "__main__":
    unittest.main()
