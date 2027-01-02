"""A review covers the code it was given, and its findings stand on lines that exist."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from project_folder import ProjectFolder, ScriptedAgent, write  # first: it points the server at throwaway folders
import prompts
import review_check

CODE = {"a.py": "x = 1\n\ny = 2\n", "sub/b.py": "z = 3\n", "tests/test_a.py": "t = 1\n"}


class WhatIsAsked(unittest.TestCase):
    def test_a_review_of_code(self):
        for task, want in (("Review https://github.com/a/b for bugs", True), ("do a security audit of this", True),
                           ("You are a senior smart-contract security auditor. Find LIVE, EXPLOITABLE bugs in the program", True), ("find and fix the bugs", False),
                           ("build a review app", False), ("fix the login", False), ("write a preview", False)):
            self.assertEqual(review_check.asked(task), want, task)

    def test_a_goal_that_also_makes_something_is_more_than_a_review(self):
        self.assertTrue(review_check.only_a_review("Review the code for bugs.\n\nFor each one write a fix."))
        self.assertFalse(review_check.only_a_review("Build the vault, then review it."))

    def test_lines_named_in_a_report(self):
        text = "`./src/a.rs:12` and src/a.rs:12, lib.rs:L7. Not http://localhost:80/x.html:3, 10:30 or 127.0.0.1:80"
        self.assertEqual(review_check.places(text), [("src/a.rs", 12), ("lib.rs", 7)])


class WhatStandsThere(ProjectFolder):
    def test_the_named_line_is_shown_and_a_wrong_one_is_called_out(self):
        write(self.dir, CODE)
        text = review_check.quoted(self.dir, [("b.py", 1), ("a.py", 90), ("gone.py", 2), ("/etc/passwd.py", 1), ("v1.2", 3)])
        self.assertIn("sub/b.py:1:\n>    1  z = 3", text)
        self.assertIn("a.py:90: the file ends at line 3", text)
        self.assertIn("gone.py:2: there is no such file", text)
        self.assertNotIn("v1.2", text)


class InAJob(ScriptedAgent):
    def told(self, job):
        return [e.get("why") for e in job["events"] if e["kind"] == "review"]

    def test_it_goes_back_for_files_it_has_not_read(self):
        write(self.dir, CODE)
        job, seen = self.drive([("read_file", {"path": "a.py"}), "DONE: fine", ("read_file", {"path": "sub/b.py"}), "DONE: b.py:1 is wrong", "DONE: b.py:1"],
                               task="Review this code")
        self.assertEqual(self.told(job), ["files", "lines"])
        sent = seen[2][-1]["content"]
        self.assertIn("sub/b.py (1 lines)", sent)
        self.assertNotIn("a.py", sent.replace("sub/b.py", ""))
        self.assertIn("z = 3", seen[4][-1]["content"])

    def test_a_file_read_in_part_is_not_read(self):
        write(self.dir, {"a.py": CODE["a.py"]})
        _, seen = self.drive([("read_file", {"path": "a.py", "end": 1}), "DONE: fine", "DONE: fine"], task="Review this code")
        self.assertIn("a.py (3 lines, from line 3 on)", seen[2][-1]["content"])

    def test_several_files_read_in_one_step_are_all_read(self):
        write(self.dir, CODE)
        job, seen = self.drive([("read_files", {"paths": ["a.py", "sub/b.py", "gone.py"]}), "DONE: fine"], task="Review this code")
        self.assertEqual(self.told(job), [])
        self.assertIn("gone.py:", seen[1][-1]["content"])

    def test_a_failed_read_does_not_end_the_job(self):
        job, _ = self.drive([("read_file", {"path": "gone.py"}), "DONE: fine"])
        self.assertEqual([e["text"] for e in job["events"] if e["kind"] == "error"], [])

    def test_files_that_do_not_fit_are_named(self):
        write(self.dir, {"big.py": "x = 1\n" * 1500, "more.py": "y = 1\n" * 1500})
        _, seen = self.drive([("read_files", {"paths": ["big.py", "more.py"]}), "DONE: fine"], task="Review this code")
        self.assertIn("read them next: more.py", seen[1][-1]["content"])

    def test_it_may_end_when_it_will_not_read_more(self):
        write(self.dir, CODE)
        job, _ = self.drive(["DONE: fine"] * 9, task="Review this code")
        self.assertEqual(self.told(job), ["files"])
        self.assertEqual([e["text"] for e in job["events"] if e["kind"] == "final"], ["fine"])

    def test_the_report_file_is_checked_and_not_reviewed_as_code(self):
        write(self.dir, {"a.py": "x = 1\n"})
        job, seen = self.drive([("read_file", {"path": "a.py"}), ("write_file", {"path": "REVIEW.md", "content": "a.py:40 is wrong\n"}), "DONE: see REVIEW.md", "DONE: ok"],
                               task="Review this code")
        self.assertEqual(self.told(job), ["lines"])
        self.assertIn("a.py:40: the file ends at line 1", seen[3][-1]["content"])

    def test_only_code_that_is_left_is_reviewed_as_code(self):
        proof, report = ("write_file", {"path": "proof.py", "content": "print(1)\n"}), ("write_file", {"path": "REVIEW.md", "content": "a.py:1 is wrong\n"})
        for name, steps, want in (("left there", [proof], True), ("deleted again", [proof, ("run", {"command": "python3 proof.py && rm proof.py"})], False),
                                  ("renamed", [proof, ("run", {"command": "mv proof.py keep.py"})], True),
                                  ("in an ignored folder", [("write_file", {"path": "out/proof.py", "content": "print(1)\n"})], True),
                                  ("made by a command", [("run", {"command": "echo 'print(1)' > made.py"})], True),
                                  ("a file of the project", [("run", {"command": "echo 'x = 2' > a.py"})], True)):
            with self.subTest(name):
                for old in self.dir.glob("*.*"):
                    old.unlink()
                write(self.dir, {"a.py": "x = 1\n", ".gitignore": "out/\n"})
                _, seen = self.drive([("read_file", {"path": "a.py"}), *steps, report, *["DONE: see REVIEW.md"] * 4], task="Review this code")
                self.assertEqual(any(str(m["content"]).startswith(prompts.REVIEW_CHANGE) for m in seen[-1]), want)

    def test_a_written_report_is_checked_after_two_repeated_calls(self):
        same = ("run", {"command": "echo ok"})
        for task, steps in (("Review this code", 5), ("Describe this code", 7)):       # in other tasks a repeated check can still have a reason
            with self.subTest(task):
                write(self.dir, {"a.py": "x = 1\n"})
                job, _ = self.drive([("read_file", {"path": "a.py"}), ("write_file", {"path": "REVIEW.md", "content": "a.py:1 is wrong\n"}), *[same] * 9], task=task)
                kinds = [e["kind"] for e in job["events"]]
                self.assertEqual(kinds[:kinds.index("stalled")].count("step"), steps)

    def test_it_is_told_to_write_the_report_after_enough_tests(self):
        write(self.dir, {"a.py": "x = 1\n"})
        runs = [("run", {"command": f"echo {n}"}) for n in range(review_check.RUNS_BEFORE_REPORT)]
        _, seen = self.drive([("read_file", {"path": "a.py"}), *runs, ("write_file", {"path": "REVIEW.md", "content": "a.py:1 is wrong\n"}), *runs, "DONE: ok"],
                             task="Review this code. Write REVIEW.md with your findings.")
        told = [m["content"] for m in seen[-1] if m["role"] == "user" and "REVIEW.md is not there yet" in m["content"]]
        self.assertEqual(len(told), 1)

    def test_other_tasks_are_left_alone(self):
        write(self.dir, CODE)
        job, _ = self.drive(["DONE: fine"])
        self.assertEqual(self.told(job), [])


if __name__ == "__main__":
    unittest.main()
