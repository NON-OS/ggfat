import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path

from notes.__main__ import main


class List(unittest.TestCase):
    def test_plain(self):
        with tempfile.TemporaryDirectory() as folder:
            os.environ["NOTES_FILE"] = str(Path(folder) / "n.txt")
            main(["add", "milk"])
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                main(["list"])
            self.assertEqual(out.getvalue(), "1. [ ] milk\n")
