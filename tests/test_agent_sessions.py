"""Agent sessions: kept, opened again, undone, and their ids never become a path."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from project_folder import ScriptedAgent, write  # first: it points the server at throwaway folders
import nonos_local as nl


class Sessions(ScriptedAgent):
    def test_an_old_session_opens_again_and_can_be_undone(self):
        write(self.dir, {"calc.py": self.BAD})
        job, _ = self.drive([("write_file", {"path": "calc.py", "content": self.GOOD})])
        nl.AGENT.jobs.pop(job["id"])                        # as after an hour, or a restart
        self.assertIn(job["id"], [s["id"] for s in nl.AGENT.sessions()])
        self.assertTrue(nl.AGENT.get(job["id"])["events"])
        while nl.AGENT.get(job["id"])["snaps"]:
            nl.AGENT.undo(job["id"])
        self.assertEqual((self.dir / "calc.py").read_text(), self.BAD)
        for bad in ("../../etc/passwd", "x" * 12, ""):
            with self.assertRaises(KeyError):
                nl.AGENT.get(bad)


if __name__ == "__main__":
    unittest.main()
