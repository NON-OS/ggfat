"""A command ends with GGFAT, also where the sandbox does not see to that."""
import contextlib
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from project_folder import nl  # first: it points the server at throwaway folders
import last_will
import tools

RUN = ("import sys; sys.path.insert(0, sys.argv[1]); import last_will, os, tools; from pathlib import Path; last_will.NEEDED = True; "
       "tools.run_group(['/bin/sh', '-c', sys.argv[3]], Path(sys.argv[2]), dict(os.environ), 60)")


class LastWill(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)

    def until(self, true, why):
        late = time.monotonic() + 20
        while not true():
            self.assertLess(time.monotonic(), late, why)
            time.sleep(0.02)

    def quiet(self):
        """True when nothing writes to the file any more."""
        size = (self.dir / "out").stat().st_size
        time.sleep(0.3)
        return (self.dir / "out").stat().st_size == size

    def test_a_command_and_its_children_end_when_ggfat_is_killed(self):
        loop = "while :; do echo x >> out; sleep 0.02; done"
        ggfat = subprocess.Popen([sys.executable, "-c", RUN, str(Path(nl.__file__).parent), str(self.dir), f"({loop}) & echo $$ > pid; {loop}"])
        self.addCleanup(lambda: [ggfat.kill(), ggfat.wait()])
        self.until(lambda: (self.dir / "out").exists() and (self.dir / "pid").exists() and (self.dir / "pid").read_text().strip(), "it never ran")
        group = int((self.dir / "pid").read_text())
        try:
            self.assertFalse(self.quiet())
            ggfat.send_signal(signal.SIGKILL)
            ggfat.wait()
            self.until(self.quiet, "the command went on without GGFAT")
        finally:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(group, signal.SIGKILL)

    def test_a_watcher_leaves_with_the_command_and_ends_nothing(self):
        started = []
        with mock.patch.object(last_will, "NEEDED", True), \
                mock.patch.object(last_will, "watch", side_effect=lambda pid, real=last_will.watch: started.append(real(pid)) or started[0]):
            self.assertEqual(tools.run_group(["/bin/sh", "-c", "echo hi; exit 3"], self.dir, dict(os.environ), 20)[:2], (3, "hi\n"))
        self.assertEqual(started[0].returncode, 0)
        with subprocess.Popen(["sleep", "60"], start_new_session=True) as other:
            try:
                watcher = last_will.watch(other.pid)
                last_will.over(watcher)
                self.assertEqual(watcher.returncode, 0)
                self.assertIsNone(other.poll())
            finally:
                other.kill()

    def test_the_shell_of_a_mac_reads_the_same_line(self):
        for shell in filter(os.path.exists, ("/bin/sh", "/bin/bash", "/bin/zsh")):
            with self.subTest(shell), subprocess.Popen(["sleep", "60"], start_new_session=True) as command:
                self.addCleanup(command.kill)
                subprocess.run([shell, "-c", last_will.WAIT, "sh", str(command.pid)], stdin=subprocess.DEVNULL, check=True)
                self.assertEqual(command.wait(5), -signal.SIGKILL)

    def test_a_watcher_that_was_ended_stops_no_command(self):
        watcher = last_will.watch(os.getpid() + 10_000_000)
        watcher.kill()
        time.sleep(0.1)
        last_will.over(watcher)


if __name__ == "__main__":
    unittest.main()
