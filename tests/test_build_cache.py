"""What a compiler keeps lasts for the whole job, and no longer."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from project_folder import ScriptedAgent  # first: it points the server at throwaway folders
from tools import run_env


class BuildCache(ScriptedAgent):
    def test_the_next_command_finds_what_the_last_one_built(self):
        job, _ = self.drive([("run", {"command": 'echo built > "$GOCACHE/kept" && echo "at $GOCACHE"'}), ("run", {"command": 'cat "$GOCACHE/kept"'}), "DONE: ok"])
        first, second = (e["text"] for e in job["events"] if e["kind"] == "result")
        self.assertIn("built", second)
        folder = Path(first.split("at ")[1].split("\n")[0])
        self.assertIn("ggfat-build-", folder.name)
        self.assertFalse(folder.exists())

    def test_without_a_job_there_is_none(self):
        self.assertNotIn("GOCACHE", run_env("off", ""))


if __name__ == "__main__":
    unittest.main()
