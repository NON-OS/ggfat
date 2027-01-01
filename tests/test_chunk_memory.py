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

    def test_leaving_the_tables_out_never_needs_more(self):
        for chunk, working in self.script["WORKING"][131072].items():
            self.assertLess(self.script["without_tables"](chunk), working)


if __name__ == "__main__":
    unittest.main()
