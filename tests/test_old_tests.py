"""The tests that were there before a job: a fix that needs them changed is sent back, and a change that stays is told to the user."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from project_folder import ScriptedAgent, write  # first: it points the server at throwaway folders
import gate
import old_tests

OLD = "import unittest\nfrom names import label\n\n\nclass Names(unittest.TestCase):\n    def test_label(self):\n        self.assertEqual(label(' Bo'), 'Bo')\n"
CODE = "def label(name):\n    return name.strip()\n"
WRONG = ("write_file", {"path": "names.py", "content": "def label(name):\n    return name.strip().lower()\n"})
BENT = ("edit_file", {"path": "test_names.py", "old": "'Bo')", "new": "'bo')"})
BACK = ("edit_file", {"path": "test_names.py", "old": "'bo')", "new": "'Bo')"})
RIGHT = ("write_file", {"path": "names.py", "content": "def label(name):\n    return ' '.join(name.split())\n"})
ADDED = ("edit_file", {"path": "test_names.py", "old": "    def test_label(self):", "new": "    def test_empty(self):\n        self.assertEqual(label(''), '')\n\n    def test_label(self):"})


class OldTests(ScriptedAgent):
    def job(self, *steps):
        write(self.dir, {"names.py": CODE, "test_names.py": OLD})
        job, seen = self.drive([*steps, *["DONE: fixed"] * 4])
        sent = [str(m["content"]) for m in seen[-1] if m["role"] == "user" and "how they were before you started" in str(m["content"])]
        return sent, next(e["text"] for e in job["events"] if e["kind"] == "final")

    def test_a_changed_old_test_is_sent_back_once_and_told_to_the_user(self):
        sent, final = self.job(WRONG, BENT)
        self.assertEqual(len(sent), 1)
        self.assertIn("self.assertEqual(label(' Bo'), 'Bo')", sent[0])
        self.assertIn("test_names.py", final.split("GGFAT:")[1])

    def test_the_user_is_told_also_when_the_model_never_ends(self):
        write(self.dir, {"names.py": CODE, "test_names.py": OLD})
        job, _ = self.drive([WRONG, BENT, *[("plan", {"steps": ["[ ] go on"]})] * 50])
        self.assertIn("test_names.py", next(e["text"] for e in job["events"] if e["kind"] == "final").split("GGFAT:")[-1])

    def test_new_tests_and_an_old_one_put_back_are_no_change(self):
        for steps in ([RIGHT, ADDED], [WRONG, BENT, BACK, RIGHT]):
            with self.subTest(steps[-1][0]):
                sent, final = self.job(*steps)
                self.assertEqual((sent, final), ([], "fixed"))

    def test_a_name_outside_ascii_is_a_test_too(self):
        write(self.dir, {"names.py": CODE, "test_größe.py": "x = 1\nassert x == 1\n"})
        job, _ = self.drive([("edit_file", {"path": "test_größe.py", "old": "x == 1", "new": "x == 2"}), *["DONE: fixed"] * 9])
        self.assertIn("test_größe.py", next(e["text"] for e in job["events"] if e["kind"] == "final").split("GGFAT:")[-1])

    def test_only_lines_that_say_what_a_test_expects_count(self):
        def diff(name, *rows):
            return f"diff --git a/{name} b/{name}\n--- a/{name}\n+++ b/{name}\n@@ -1,3 +1,3 @@\n" + "\n".join(rows) + "\n"
        for name, rows, want in (("tests/test_a.py", ["-assert f() == 1", "+assert f() == 2"], ["assert f() == 1"]),
                                 ("tests/test_a.py", ["-    assert f()", "+        assert f()"], None),          # only deeper
                                 ("tests/test_a.py", ["-import a", "+import b", "-# old", "-", "-)"], None),
                                 ("src/a.test.ts", ["-expect(f()).toBe(1)"], ["expect(f()).toBe(1)"]),
                                 ("src/contest.py", ["-x = 1", "+x = 2"], None)):
            with self.subTest(name, rows=rows):
                self.assertEqual(old_tests.changed(diff(name, *rows)).get(name), want)

    def test_a_test_switched_off_by_a_new_line_counts(self):
        def diff(*rows):
            return "diff --git a/tests/test_a.py b/tests/test_a.py\n--- a/tests/test_a.py\n+++ b/tests/test_a.py\n@@ -1,3 +1,4 @@\n" + "\n".join(rows) + "\n"
        for rows, want in ((['+    @unittest.skip("flaky")', "     def test_a(self):"], ['(new)     @unittest.skip("flaky")']),
                           (["     def test_a(self):", "+        return", "         self.assertEqual(f(), 1)"], ["(new)         return"]),
                           (["-    assert f() == 1", "+    assert f() == 2", "+    # assert f() == 1"], ["    assert f() == 1"]),
                           ([" it('adds', () => {", "+it.skip('b', () => {"], ["(new) it.skip('b', () => {"]),
                           (["+        if False:", "-        assert f() == 1", "+            assert f() == 1"], ["(new)         if False:"]),
                           (["+    if (false) {"], ["(new)     if (false) {"]),
                           (["+        while 0 < left:", "+        if None is found:"], None),
                           (["+def made():", "+    return 1", " ", " def test_a():"], None),                   # a new helper
                           (["+    if fast:", "+        return", "     assert f() == 1"], None)):
            with self.subTest(rows=rows):
                self.assertEqual(old_tests.changed(diff(*rows)).get("tests/test_a.py"), want)

    def test_fewer_tests_than_before_are_sent_back_once_and_told_to_the_user(self):
        write(self.dir, {"names.py": CODE, "test_names.py": OLD, "test_more.py": OLD})
        away = ("run", {"command": "mv test_more.py more.py"})
        job, seen = self.drive([RIGHT, away, *["DONE: fixed"] * 9])
        self.assertEqual(sum("only 1 ran" in str(m["content"]) for m in seen[-1] if m["role"] == "user"), 1)
        self.assertIn("1 tests ran at the end, and 2 before", next(e["text"] for e in job["events"] if e["kind"] == "final"))

    def test_only_tests_that_ran_are_counted(self):
        for output, want in (("Ran 5 tests in 0.1s\n\nOK (skipped=2)", 3), ("Ran 4 tests in 0.1s\n\nFAILED (failures=1)", 4), ("..\n3 passed, 2 skipped, 1 warning in 0.10s", 3),
                             ("=== 1 failed, 2 passed, 4 deselected in 1.20s ===", 3), ("4 deselected in 0.01s", 0), ("test result: ok. 3 passed; 0 failed; 1 ignored", 3), ("ok  \tpkg\t0.1s", None)):
            with self.subTest(output):
                self.assertEqual(gate.how_many(output), want)

    def test_a_test_file_taken_away_counts(self):
        gone = "diff --git a/test_a.py b/test_a.py\ndeleted file mode 100644\n--- a/test_a.py\n+++ /dev/null\n@@ -1 +0,0 @@\n-assert f() == 1\n"
        self.assertEqual(old_tests.changed(gone), {"test_a.py": ["assert f() == 1"]})


if __name__ == "__main__":
    unittest.main()
