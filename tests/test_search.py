"""The agent's search: a file that does not exist is not a file without matches, and what is left out is said."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from project_folder import ProjectFolder, ScriptedAgent, write  # first: it points the server at throwaway folders
import agent
import project
import search


class Search(ProjectFolder):
    def test_a_missing_file_is_said_with_the_names_that_are_there(self):
        # on 28 December the 35B searched eleven files that do not exist, and every answer was "(no matches)"
        write(self.dir, {"tools/server/server-context.cpp": "x", "tools/server/server-models.cpp": "x"})
        with self.assertRaises(ValueError) as said:
            search.search(self.dir, self.dir / "tools/server/server-model.cpp", "shift")
        self.assertIn("there is no tools/server/server-model.cpp", str(said.exception))
        self.assertIn("tools/server/server-models.cpp", str(said.exception))
        with self.assertRaises(ValueError):
            search.search(self.dir, self.dir / "no/such/folder/a.c", "shift")

    def test_one_file_shows_far_more_than_a_folder_and_says_what_is_left_out(self):
        write(self.dir, {"big.c": "shift\n" * 200, "small.c": "shift\n"})
        alone = search.search(self.dir, self.dir / "big.c", "shift").splitlines()
        self.assertEqual(alone[79], "big.c:80:shift")
        self.assertIn("120 further matches not shown, from line 81", alone[80])
        folder = search.search(self.dir, self.dir, "shift")
        self.assertEqual((folder.count("\nbig.c:") + folder.startswith("big.c:"), "small.c:1:shift" in folder), (8, True))
        self.assertIn("big.c (32 or more)", folder)

    def test_a_broken_pattern_is_an_error_and_no_match_is_not(self):
        write(self.dir, {"a.c": "x"})
        with self.assertRaises(ValueError):
            search.search(self.dir, self.dir, "a[")
        self.assertEqual(search.search(self.dir, self.dir, "zebra"), "(no matches)")


class Questions(ScriptedAgent):
    LOOK = ("search", {"pattern": "add"})

    def told(self, seen):
        return "\n".join(str(m["content"]) for m in seen[-1] if m["role"] != "assistant")

    def test_a_question_is_answered_even_when_the_model_goes_round(self):
        write(self.dir, {"calc.py": self.GOOD})

        def model():
            for _ in range(2 * agent.STALL + 1):
                yield self.LOOK
            yield "DONE: add is in calc.py, line 1"
        job, seen = self.drive(model(), task="where is add?")
        final = [e["text"] for e in job["events"] if e["kind"] == "final"]
        self.assertEqual(len(final), 1)
        self.assertIn("calc.py, line 1", final[0])
        self.assertIn("not checked", final[0])
        self.assertEqual(project.verdict(job)[0], "failed")          # never counts as work done
        self.assertNotIn("make the next change", self.told(seen))    # there is none to make

    def test_the_same_search_again_switches_search_off_until_something_new_is_read(self):
        write(self.dir, {"calc.py": self.GOOD, "b.py": "x = 1\n"})
        read = [("read_file", {"path": "calc.py"}), ("read_file", {"path": "b.py"})]
        _, seen = self.drive([self.LOOK, self.LOOK, self.LOOK, self.LOOK, *read, self.LOOK, self.LOOK, *read, ("tree", {}), self.LOOK])
        held = ["search is off" in m["content"] for m in seen[-1] if m["role"] == "tool"]
        self.assertEqual(held[:7], [False, False, True, True, False, False, False])
        self.assertEqual(held[7:], [True, False, False, False, True])           # the second time it stays off
        self.assertEqual(self.told(seen).count("calc.py:1:def add"), 1)         # an old result is not sent again

    def test_a_result_that_was_trimmed_may_be_looked_up_again(self):
        self.assertTrue(agent.still_there([{"role": "tool", "content": "<<< a.c:1:x >>>"}], "a.c:1:x"))
        self.assertFalse(agent.still_there([{"role": "tool", "content": "[trimmed]"}, {"role": "user", "content": "a.c:1:x"}], "a.c:1:x"))

    def test_searches_that_find_nothing_get_another_way(self):
        write(self.dir, {"calc.py": self.GOOD})
        _, seen = self.drive([("search", {"pattern": f"zebra{i}"}) for i in range(agent.EMPTY_SEARCHES)])
        self.assertIn("searches in a row found nothing", self.told(seen))


if __name__ == "__main__":
    unittest.main()
