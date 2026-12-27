"""`ggfat stop` ends the dashboard and never another program that took over its process number."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

COMMAND = Path(__file__).resolve().parent.parent / "bin" / "ggfat"
WAIT_S = 10


class Stop(unittest.TestCase):
    def setUp(self):
        # a copy of the command in its own folder, so that a dashboard running on this machine is out of reach
        self.root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.root)
        for folder in ("bin", "server", "home"):
            (self.root / folder).mkdir()
        shutil.copy(COMMAND, self.root / "bin" / "ggfat")
        self.dashboard = self.root / "server" / "nonos_local.py"
        self.dashboard.write_text("import time\ntime.sleep(60)\n")
        self.pid_file = self.root / "home" / ".dashboard.pid"

    def start(self, *args):
        proc = subprocess.Popen([sys.executable, *args])
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        return proc

    def stop(self):
        env = {**os.environ, "NONOS_LOCAL_HOME": str(self.root / "home")}
        done = subprocess.run(["bash", str(self.root / "bin" / "ggfat"), "stop"],
                              env=env, capture_output=True, text=True, timeout=WAIT_S)
        return done.stdout.strip()

    def test_the_dashboard_is_stopped(self):
        proc = self.start(str(self.dashboard))
        self.pid_file.write_text(f"{proc.pid}\n")
        self.assertEqual(self.stop(), "stopped")
        self.assertNotEqual(proc.wait(WAIT_S), 0)
        self.assertFalse(self.pid_file.exists())

    def test_another_program_with_the_saved_number_lives_on(self):
        proc = self.start("-c", "import time; time.sleep(60)")
        self.pid_file.write_text(f"{proc.pid}\n")
        self.assertEqual(self.stop(), "not running")
        self.assertIsNone(proc.poll())
        self.assertFalse(self.pid_file.exists())

    def test_nothing_running(self):
        self.assertEqual(self.stop(), "not running")


if __name__ == "__main__":
    unittest.main()
