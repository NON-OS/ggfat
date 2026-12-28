"""The tests never touch the GGFAT that is installed on this computer, whatever the shell has set."""
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent
SHOW = """import sys; sys.path[:0] = [{tests!r}, {server!r}]
import {first}
import checkpoints, config, jobstore, memory_store, parking, project_store, signing, tuned
from pathlib import Path
print(config.HOME, config.SANDBOX, jobstore.DIR, memory_store.DIR, project_store.DIR, parking.FOLDER, tuned.FILE, signing.SIGNER.dir,
      checkpoints.history_of(Path("/x")), sep="\\n")
print(config.PORT, config.BACKEND_PORT)"""


class Throwaway(unittest.TestCase):
    def test_what_the_shell_has_set_is_replaced(self):
        with tempfile.TemporaryDirectory() as real:
            names = ("HOME", "SANDBOX", "JOBS", "MEMORY", "PROJECTS")
            env = {**os.environ, **{f"NONOS_LOCAL_{n}": real for n in names}, "HOME": real, "NONOS_LOCAL_PORT": "7777"}
            for first in ("throwaway", "project_folder"):
                code = SHOW.format(tests=str(TESTS), server=str(TESTS.parent / "server"), first=first)
                *folders, ports = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True).stdout.splitlines()
                self.assertEqual(len(folders), 9)
                self.assertEqual([f for f in folders if real in f], [])
                self.assertEqual(ports, "47777 48801")
            self.assertEqual(os.listdir(real), [])

    def test_every_test_comes_here_before_the_server(self):
        for file in TESTS.glob("test_*.py"):
            after = re.search(r"^sys\.path.*\n(?:.*\n)*?(?:import|from) +(\w+)", file.read_text(), re.M)
            if after:
                self.assertIn(after[1], ("throwaway", "project_folder"), file.name)


if __name__ == "__main__":
    unittest.main()
