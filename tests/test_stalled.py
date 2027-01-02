"""A model that only repeats itself is noticed: GGFAT runs the tests, tells it the result, and at last ends the job.

On 28 December a job on a server had 25 passing tests and never said so: for over an hour it sent the same plan and ran
the same tests again, and GGFAT waited for its DONE."""
import itertools
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from project_folder import ScriptedAgent  # first: it points the server at throwaway folders
import agent
import project

PLAN = ("plan", {"steps": ["[ ] fix add", "[ ] run the tests"]})
TESTS = ("run", {"command": "python3 -m unittest discover -s tests 2>&1 | tail -4"})


class Stalled(ScriptedAgent):
    def files(self, code):
        return [("write_file", {"path": "calc.py", "content": code}), ("write_file", {"path": "tests/test_calc.py", "content": self.TEST})]

    def finals(self, job):
        return [e["text"] for e in job["events"] if e["kind"] == "final"]

    def test_finished_work_is_checked_and_ended(self):
        job, seen = self.drive(itertools.chain(self.files(self.GOOD), itertools.cycle([PLAN, TESTS])))
        self.assertTrue(any("they pass" in str(m["content"]) for m in seen[-2] if m["role"] == "user"))
        self.assertEqual(self.finals(job), [agent.NO_PROGRESS])
        self.assertEqual(project.verdict(job), ("done", ""))
        self.assertLess(len(seen), 2 + 2 + 2 * agent.STALL + 2)

    def test_told_that_the_tests_pass_it_can_still_report(self):
        def model():
            yield from self.files(self.GOOD)
            for _ in range(agent.STALL // 2 + 1):
                yield PLAN
                yield TESTS
            yield "DONE: add works"
            yield "DONE: add works"
        job, _ = self.drive(model())
        self.assertEqual(self.finals(job), ["add works"])

    def test_failing_tests_are_shown_and_never_count_as_done(self):
        job, seen = self.drive(itertools.chain(self.files(self.BAD), itertools.cycle([PLAN])))
        self.assertTrue(any("I ran `" in str(m["content"]) for m in seen[-2] if m["role"] == "user"))
        self.assertEqual(project.verdict(job)[0], "failed")

    def test_the_same_note_again_is_told_how_to_end(self):
        # on 1 January the 35B had written its report, and then saved the note that it was finished again and again
        note = ("note", {"text": "REPORT.md is written. Task complete."})
        job, seen = self.drive([("write_file", {"path": "REPORT.md", "content": "all good\n"}), *[note] * 9, "DONE: ok", "DONE: ok"])
        self.assertIn("reply DONE:", seen[3][-1]["content"] + seen[3][-2]["content"])
        self.assertEqual(len(job["notes"]), 1)
        self.assertTrue(any(e["kind"] == "stalled" for e in job["events"]))

    def test_the_same_plan_again_switches_the_plan_tool_off_until_a_file_changes(self):
        # on 28 December a job designed a B-tree and then sent its plan 17 times instead of writing the code
        other = ("plan", {"steps": ["[ ] something else"]})
        job, seen = self.drive([PLAN, PLAN, PLAN, other, self.files(self.GOOD)[0], PLAN, "DONE: x", "DONE: x"])
        held = ["plan tool is off" in m["content"] for m in seen[-1] if m["role"] == "tool"]
        self.assertEqual(held, [False, False, True, True, False, False])
        self.assertEqual(job["plan"], PLAN[1]["steps"])
        self.assertEqual([e["kind"] for e in job["events"]].count("stalled"), 1)

    def test_the_list_of_tools_never_changes_during_a_job(self):
        # it stands at the top of the prompt: on 1 January one tool less made the 35B read 13600 tokens again
        self.drive([PLAN, PLAN, PLAN, PLAN, *[("search", {"pattern": "add"})] * 4, *self.files(self.GOOD), PLAN, "DONE: x", "DONE: x"])
        self.assertGreater(len(self.offered), 8)
        self.assertEqual([names for names in self.offered if names and names != self.offered[0]], [])

    def test_a_model_that_changed_nothing_has_failed(self):
        job, _ = self.drive(itertools.cycle([PLAN]))
        self.assertEqual(self.finals(job), [])
        self.assertEqual(project.verdict(job)[0], "failed")

    def test_edits_that_change_nothing_are_not_progress(self):
        # on 28 December a job replaced a line with the same line again and again, and each time counted as an edit
        same = ("edit_file", {"path": "calc.py", "old": "return a - b", "new": "return a - b"})
        job, seen = self.drive(itertools.chain(self.files(self.BAD), itertools.cycle([same])))
        self.assertTrue(any("nothing changed" in str(m["content"]) for m in seen[3] if m["role"] == "tool"))
        self.assertLess(len(seen), 50)
        self.assertEqual(project.verdict(job)[0], "failed")

    def test_adding_the_same_lines_again_is_not_progress(self):
        # on 2 January the 35B put one finding into its report nine times with the same edit, and each time counted as progress
        add = ("edit_file", {"path": "calc.py", "old": "def add(a, b):", "new": "LIMIT = 9\n\n\ndef add(a, b):"})
        job, seen = self.drive(itertools.chain(self.files(self.BAD), itertools.cycle([add])))
        self.assertEqual((self.dir / "calc.py").read_text().count("LIMIT = 9"), 1)
        self.assertLess(len(seen), 50)
        self.assertEqual(project.verdict(job)[0], "failed")

    def test_a_model_that_never_ends_still_leaves_a_report(self):
        # on 2 January the 35B had fixed everything, ran the same two commands until GGFAT ended the job, and the user got no report
        asked = []
        with mock.patch.object(agent.BACKEND, "complete", lambda key, msgs, **kw: asked.append(msgs) or "calc.py now adds."):
            job, _ = self.drive(itertools.chain(self.files(self.GOOD), itertools.cycle([PLAN])))
        self.assertTrue(self.finals(job)[0].endswith("calc.py now adds."), self.finals(job))
        [[question]] = asked                            # alone: inside its circle it would only repeat itself
        for part in ("fix add", "+    return a + b", "The project's tests at the end: passed."):
            self.assertIn(part, question["content"])

    def test_going_back_and_forth_is_not_progress(self):
        there, back = (("edit_file", {"path": "calc.py", "old": a, "new": b}) for a, b in (("a - b", "a // b"), ("a // b", "a - b")))
        job, seen = self.drive(itertools.chain(self.files(self.BAD), itertools.cycle([there, back])))
        self.assertTrue(any("back and forth" in str(m["content"]) for m in seen[4] if m["role"] == "tool"))
        self.assertLess(len(seen), 50)
        self.assertEqual(project.verdict(job)[0], "failed")

    def test_steady_work_is_never_interrupted(self):
        steps = []
        for i in range(12):
            steps += [("plan", {"steps": [f"[ ] part {i}"]}), ("write_file", {"path": f"m{i}.txt", "content": str(i)})]
        _, seen = self.drive(steps)
        self.assertFalse(any("repeated yourself" in str(m["content"]) for m in seen[-1]))


if __name__ == "__main__":
    unittest.main()
