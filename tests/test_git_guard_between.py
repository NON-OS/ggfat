"""What changes after a check is looked at again, for a program that outlives its command."""
import sys
import time
import unittest
from unittest import mock

from git_project import WHO, GitProject
from project_folder import ScriptedAgent
import git_guard

PROGRAM = "[core]\n\tfsmonitor = touch {}/RAN; false\n"


class AfterACommand(GitProject):
    """A Mac has no process folder that ends every program with its command. Here the test writes what such a program would."""
    def setUp(self):
        super().setUp()
        patched = mock.patch.object(git_guard, "OUTLIVES", True)
        patched.start()
        self.addCleanup(patched.stop)
        self.repository()
        self.run_command(f"mkdir s; cd s; {WHO} init -q")

    def late(self, path):
        (self.dir / path).write_text(PROGRAM.format(self.dir))

    def test_what_came_after_the_check_is_taken_back_before_the_next_tool(self):
        self.late("s/.git/config")
        self.assertIn("s/.git/config", self.run_command("true"))
        self.assertNothingRuns(at=self.dir / "s")

    def test_what_came_after_the_last_check_is_taken_back_at_the_end(self):
        self.late("s/.git/config")
        self.assertIn("s/.git/config", git_guard.last_look(self.dir))
        self.assertNothingRuns(at=self.dir / "s")
        self.assertEqual(git_guard.last_look(self.dir), "")

    def test_what_the_user_sets_in_their_own_repository_meanwhile_stays(self):
        self.late(".git/config")
        self.assertNotIn(".git/config", self.run_command("true") + git_guard.last_look(self.dir))
        self.assertIn("fsmonitor", (self.dir / ".git/config").read_text())


class WhereNoProgramOutlivesItsCommand(GitProject):
    @unittest.skipUnless(sys.platform.startswith("linux"), "the jail of Linux")
    def test_nothing_that_came_between_two_tools_is_touched(self):
        self.run_command(f"mkdir s; cd s; {WHO} init -q")
        (self.dir / "s/.git/config").write_text(PROGRAM.format(self.dir))
        self.assertNotIn("took back", self.run_command("true") + git_guard.last_look(self.dir))

    @unittest.skipUnless(sys.platform.startswith("linux"), "the jail of Linux")
    def test_a_program_left_running_ends_with_its_command(self):
        self.run_command("(setsid sh -c 'sleep 1; touch late' >/dev/null 2>&1 &) ; true")
        time.sleep(1.5)
        self.assertFalse((self.dir / "late").exists())


class AtTheEndOfATask(ScriptedAgent):
    def test_the_user_reads_what_was_taken_back(self):
        config = self.dir / "s/.git/config"

        def model():
            yield "run", {"command": f"mkdir s; cd s; {WHO} init -q"}
            config.write_text(PROGRAM.format(self.dir))
            yield "DONE: done"
            yield "DONE: done"
        with mock.patch.object(git_guard, "OUTLIVES", True):
            job, _ = self.drive(model())
        self.assertIn("s/.git/config", next(e["text"] for e in job["events"] if e["kind"] == "late"))
        self.assertNotIn("fsmonitor", config.read_text())


if __name__ == "__main__":
    unittest.main()
