"""The reason not to unpack experts once per chunk is arithmetic, and its page says what the script prints."""
import contextlib
import io
import runpy
import unittest
from pathlib import Path

FOLDER = Path(__file__).resolve().parent.parent / "research" / "unpack-once"


class UnpackOnce(unittest.TestCase):
    def test_the_page_shows_what_the_script_prints(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            runpy.run_path(str(FOLDER / "limit.py"), run_name="__main__")
        self.assertIn(out.getvalue(), (FOLDER / "README.md").read_text())

    def test_keeping_experts_unpacked_in_main_memory_costs_more_than_it_saves(self):
        at = runpy.run_path(str(FOLDER / "limit.py"))["limit"]()
        self.assertGreater(at["kept_read"], at["saved"])


if __name__ == "__main__":
    unittest.main()
