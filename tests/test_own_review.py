"""Before it hands over, the model reviews its work once: a new project as a whole, in one that was there before only its own changes.

On 2 January the 35B had repaired three faults and was told to check the README example. There was no README, so it wrote one, and a
.gitignore, and a new start of the program: 27 of 77 minutes."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from project_folder import ScriptedAgent, write  # first: it points the server at throwaway folders
from prompts import REVIEW, REVIEW_CHANGE


class OwnReview(ScriptedAgent):
    def reviews(self):
        """What a job that fixes add is asked to review, by the first line of each request."""
        _, seen = self.drive([("write_file", {"path": "calc.py", "content": self.GOOD}), "DONE: fixed", "DONE: reviewed"])
        said = [str(m["content"]) for m in seen[-1] if m["role"] == "user"]
        return [text in "\n".join(said) for text in (REVIEW, REVIEW_CHANGE)]

    def test_a_new_project_is_reviewed_as_a_whole(self):
        self.assertEqual(self.reviews(), [True, False])

    def test_in_a_project_that_was_there_only_the_changes_are_reviewed(self):
        write(self.dir, {"calc.py": self.BAD, "tests/test_calc.py": self.TEST})
        self.assertEqual(self.reviews(), [False, True])


if __name__ == "__main__":
    unittest.main()
