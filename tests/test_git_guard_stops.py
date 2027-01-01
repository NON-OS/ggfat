"""A task stops when the check of its git files cannot finish, and says so to the user."""
import subprocess
import sys
import time
import unittest
from pathlib import Path

from project_folder import ScriptedAgent, nl  # first: it points the server at throwaway folders
import git_guard

DEEP = "n=$(printf 'd%.0s' {1..200}); for i in {1..30}; do mkdir $n && cd $n; done"


class GuardStops(ScriptedAgent):
    def test_no_step_follows_a_check_that_could_not_finish(self):
        job, seen = self.drive([("run", {"command": DEEP}), ("write_file", {"path": "late.txt", "content": "x"}), "DONE: done"])
        self.assertTrue(job["done"])
        self.assertEqual(len(seen), 1)
        self.assertFalse((self.dir / "late.txt").exists())
        self.assertIn("could not finish its check", next(e["text"] for e in job["events"] if e["kind"] == "error"))

    def test_a_command_cut_by_a_kill_is_checked_at_the_next_start_and_nothing_is_touched(self):
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import sandbox, tools; from pathlib import Path; "
                "sandbox._LOCAL.root = Path(sys.argv[2]); tools.run_tool('run', {'command': sys.argv[3]})")
        settings = f"[core]\n\tfsmonitor = touch {self.dir}/RAN; false\n"
        command = f"git init -q; printf '{settings}' > .git/config; touch ready; sleep 60"
        server = str(Path(git_guard.__file__).parent)
        with subprocess.Popen([sys.executable, "-c", code, server, str(self.dir), command]) as process:
            late = time.monotonic() + 30
            while not (self.dir / "ready").exists() and time.monotonic() < late:
                time.sleep(0.05)
            process.kill()
        self.assertEqual((self.dir / ".git/config").read_text(), settings, "the command could not make a repository")
        rec = {"id": "0" * 12, "task": "x", "root": str(self.dir), "model": "m", "net": "off", "events": []}
        shown = nl.AGENT._from_disk(rec)["events"][0]["text"]
        self.assertIn(".git/config", shown)
        job, seen = self.drive([("run", {"command": "true"}), "DONE: done"])
        self.assertEqual(len(seen), 1)
        self.assertIn(".git/config", next(e["text"] for e in job["events"] if e["kind"] == "error"))
        self.assertEqual((self.dir / ".git/config").read_text(), settings)
        (self.dir / ".git/config").unlink()
        self.assertEqual(git_guard.after_a_kill(self.dir), "")
        job, _ = self.drive([("run", {"command": "true"}), "DONE: done"])
        self.assertNotIn("error", {e["kind"] for e in job["events"]})


if __name__ == "__main__":
    unittest.main()
