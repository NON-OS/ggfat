"""A model that goes in circles on failing tests starts again from the state of the work, without the steps that led into the circle."""
import itertools
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from project_folder import ScriptedAgent, write  # first: it points the server at throwaway folders
import fresh_start
from prompts import USER_SAID

START = "this is a fresh start"
SAME = ("edit_file", {"path": "calc.py", "old": "return a - b", "new": "return a - b"})


class FreshStart(ScriptedAgent):
    def circle(self, *before):
        write(self.dir, {"calc.py": "def add(a, b):\n    return 0\n", "test_calc.py": self.TEST})
        first = ("write_file", {"path": "calc.py", "content": self.BAD})
        return self.drive(itertools.chain([("plan", {"steps": ["[ ] fix add"]}), first, *before], [SAME] * 3, [("write_file", {"path": "calc.py", "content": self.GOOD})], ["DONE: fixed"] * 9))

    def test_it_starts_again_with_its_changes_its_plan_and_what_fails(self):
        job, seen = self.circle()
        again = next(m for m in seen if START in str(m[-1]["content"]))
        said = again[-1]["content"]
        for part in ("+    return a - b", "[ ] fix add", "FAIL", "test_add"):
            self.assertIn(part, said)
        self.assertEqual([m["role"] for m in again], ["system", "user", "user"])
        self.assertEqual(again[:2], seen[0][:2])                       # what it has read at the top is not read again
        self.assertEqual(job["verified"], "passed")

    def test_the_third_try_of_an_edit_that_changes_nothing_is_a_circle(self):
        _, seen = self.circle()
        self.assertEqual(next(n for n, m in enumerate(seen) if START in str(m[-1]["content"])), 5)          # plan, first, and three times the same

    def test_what_the_user_said_stays(self):
        told = {"role": "user", "content": USER_SAID.format(text="leave b.py as it is")}
        msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": "task"}, {"role": "assistant", "content": "x"}, told, {"role": "user", "content": "go on"}]
        fresh_start.begin(msgs, 2, "+key = sk-ant-api03-" + "a" * 90, "one test fails")
        self.assertEqual([msgs[0]["content"], msgs[1]["content"], msgs[2]], ["s", "task", told])
        self.assertEqual(len(msgs), 4)
        self.assertNotIn("a" * 90, msgs[3]["content"])                  # a secret in a changed line is not shown
        self.assertTrue(msgs[3]["content"].endswith("one test fails"))


if __name__ == "__main__":
    unittest.main()
