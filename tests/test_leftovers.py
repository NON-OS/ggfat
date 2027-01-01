"""Marks of unfinished work in the lines a job added are found before it hands over. Code that was there before is left alone."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from project_folder import ProjectFolder, ScriptedAgent, write  # first: it points the server at throwaway folders
import leftovers


def added(name, text):
    return f"--- /dev/null\n+++ b/{name}\n@@ -0,0 +1,9 @@\n" + "".join(f"+{line}\n" for line in text.splitlines())


class Found(ProjectFolder):
    def rows(self, name, text):
        write(self.dir, {name: text})
        return leftovers.found(added(name, text), self.dir)

    def test_what_is_found(self):
        for name, text, want in (("a.py", "x = 1\n# TODO: finish\n", "a.py:2: an unfinished mark"), ("a.rs", "let x = read().unwrap();\n", "can crash"),
                                 ("a.rs", "unsafe { go() }\n", "without a // SAFETY"), ("a.ts", "// simplified version\n", "not finished"),
                                 ("a.py", "try:\n    x()\nexcept Exception: pass\n", "hides every error"), ("a.rs", "todo!()\n", "unfinished code")):
            self.assertIn(want, "\n".join(self.rows(name, text)), text)

    def test_what_is_fine(self):
        for name, text in (("a.py", "todo = []\nprint(todo)\n"), ("README.md", "# TODO list app\n"), ("a.rs", "// SAFETY: set once at start.\nunsafe { go() }\n"),
                           ("a.rs", "fn f() {}\n#[cfg(test)]\nmod t { fn a() { f().unwrap(); } }\n"), ("tests/a.rs", "f().unwrap();\n"),
                           ("a.py", 'help="a placeholder"\n'), ("a.rs", "x.unwrap_or(0);\n"), ("Makefile", "# TODO\n")):
            self.assertEqual(self.rows(name, text), [], text)

    def test_only_added_lines_count(self):
        diff = "+++ b/a.py\n@@ -1,3 +7,3 @@\n # TODO old\n-# TODO gone\n+x = 1\n+# FIXME\n"
        self.assertEqual(leftovers.found(diff, self.dir), ["a.py:9: an unfinished mark: # FIXME"])

    def test_a_long_list_is_cut(self):
        text = leftovers.note(added("a.py", "# TODO\n" * 20), self.dir)
        self.assertIn("... and 8 more", text)


class InTheReview(ScriptedAgent):
    def test_the_model_is_told_and_old_code_is_not_its_fault(self):
        write(self.dir, {"old.py": "# TODO from before\nx = 1\n"})
        job, seen = self.drive([("edit_file", {"path": "old.py", "old": "x = 1", "new": "x = 2"}), ("write_file", {"path": "new.py", "content": "# TODO later\ny = 1\n"}),
                                "DONE: ok", "DONE: ok"])
        told = next(e["text"] for e in job["events"] if e["kind"] == "leftovers")
        self.assertEqual(told, "new.py:1: an unfinished mark: # TODO later")
        self.assertIn("new.py:1", seen[-1][-1]["content"])


if __name__ == "__main__":
    unittest.main()
