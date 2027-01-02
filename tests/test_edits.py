"""The agent's edits: land despite wrong indentation, never guess, and report a file that no longer parses."""
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from project_folder import ProjectFolder  # first: it points the server at throwaway folders
import edits
import nonos_local as nl
import sandbox


class Edits(ProjectFolder):
    SRC = "class A:\n    def go(self):\n        x = 1\n        return x\n"

    def test_wrong_indentation_lands_where_it_belongs(self):
        out, line = edits.indent_match(self.SRC, "x = 1\nreturn x", "x = 2\nif x:\n    return x")
        self.assertEqual(line, 3)
        self.assertEqual(out, "class A:\n    def go(self):\n        x = 2\n        if x:\n            return x\n")

    def test_never_guesses(self):
        self.assertIsNone(edits.indent_match("  a\n  b\n  a\n", "a", "c"))                       # two places
        self.assertIsNone(edits.indent_match(self.SRC, "x = 9", "x = 2"))                        # no place
        self.assertIsNone(edits.indent_match(self.SRC, "\n\n", "x"))                             # nothing to look for
        self.assertIsNone(edits.indent_match("if a:\n        b\n", "if a:\n    b", "if a:\n    c"))   # different shape
        self.assertIsNone(edits.indent_match(self.SRC, "    x = 1", "y = 1"))                    # leaves its block

    def test_lines_that_stand_there_are_not_added_again(self):
        list_ = "# Review\n\n- b is wrong\n- c is wrong\n"
        self.assertFalse(edits.already_added(list_, "- b is wrong", "- a is wrong\n- b is wrong"))
        self.assertTrue(edits.already_added("# Review\n\n- a is wrong\n- b is wrong\n", "- b is wrong", "- a is wrong\n- b is wrong"))
        self.assertTrue(edits.already_added(self.SRC + "        # end\n", "x = 1\nreturn x", "x = 1\nreturn x\n# end"))     # its indentation is off
        self.assertFalse(edits.already_added(self.SRC, "return x", "x = 1\nif x:\n    return x"))
        self.assertFalse(edits.already_added("{\n  {\n  }\n}\n", "  }", "  }\n}"))                 # one more bracket may be missing
        self.assertFalse(edits.already_added("    return x\n", "return x", "    return x"))          # deeper by one level
        self.assertFalse(edits.already_added(self.SRC, "", "x\n"))

    def test_the_same_lines_elsewhere_do_not_stop_an_edit(self):
        # old fits once, in go(); the same two lines at another depth are another place
        src = "def f():\n    n = 1\n    total += n\n\n\nclass A:\n    def go(self):\n        n = 1\n        return n\n"
        self.assertFalse(edits.already_added(src, "        n = 1", "        n = 1\n        total += n"))
        # an old that fits nowhere as it is, and two places without its indentation: nobody knows which one is meant
        self.assertFalse(edits.already_added(src, "          n = 1", "          n = 1\n          total += n"))

    def test_a_missed_edit_shows_the_real_lines(self):
        src = "a = 1\ntext = text.strip().replace(\",\", \"\")\nb = 2\n"
        self.assertEqual(edits.closest(src, "text = text.strip().replace(',', '')\nb = 3"), 'text = text.strip().replace(",", "")\nb = 2')
        self.assertEqual(edits.closest(src, "import socket"), "")

    def test_a_broken_file_is_reported_at_once(self):
        sandbox._LOCAL.root = self.dir
        self.addCleanup(sandbox._LOCAL.__dict__.pop, "root", None)
        self.assertIn("no longer parses", nl.run_tool("write_file", {"path": "a.py", "content": "def f(:\n"}))
        self.assertNotIn("WARNING", nl.run_tool("write_file", {"path": "a.py", "content": self.SRC}))
        self.assertIn("indentation adjusted", nl.run_tool("edit_file", {"path": "a.py", "old": "x = 1\nreturn x", "new": "return 1"}))
        self.assertIn("no longer parses", nl.run_tool("write_file", {"path": "a.json", "content": "{,}"}))

    def test_a_python_that_cannot_read_toml_still_starts(self):
        code = ("import sys; sys.modules['tomllib'] = None; sys.path.insert(0, sys.argv[1])\n"      # None: as if it was not there
                "import edits; from pathlib import Path; print(edits.syntax_note(Path('a.toml'), 'x = ') == '')")
        said = subprocess.run([sys.executable, "-c", code, str(Path(edits.__file__).parent)], capture_output=True, text=True, check=False)
        self.assertEqual((said.stdout, said.stderr), ("True\n", ""))


if __name__ == "__main__":
    unittest.main()
