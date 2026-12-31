"""The Linux sandbox: one writable folder, no home, no network, no other processes, and no way around it."""
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from project_folder import ProjectFolder  # first: it points the server at throwaway folders
import nonos_local as nl
import sandbox


def writable(*folders: str) -> str:
    """The first of these a test may write to: only root may use the ones a system keeps for itself."""
    return next(f for f in folders if os.access(f, os.W_OK))


@unittest.skipUnless(sys.platform.startswith("linux"), "the Linux sandbox")
class LinuxSandbox(ProjectFolder):
    def run_in(self, cmd, **kw):
        p = subprocess.run(sandbox.jailed(["/bin/bash", "-c", cmd], folder=self.dir, **kw), capture_output=True, text=True, timeout=30)
        return p.returncode, p.stdout + p.stderr

    def test_only_the_work_folder_can_be_written(self):
        self.assertEqual(self.run_in("echo x > in.txt")[0], 0)
        self.assertTrue((self.dir / "in.txt").exists())
        for where in (str(Path.home() / "x"), "/etc/x", "/usr/x", "/run/x", str(self.dir.parent / "x")):
            if where.startswith(str(nl.SANDBOX)):
                continue                    # the throwaway HOME of the commands: writable, never on disk
            self.assertNotEqual(self.run_in(f"echo x > {where}")[0], 0, where)
        self.run_in(f"echo x > {self.dir.parent}/leak")
        self.assertFalse((self.dir.parent / "leak").exists())

    def test_home_and_protected_files_are_gone(self):
        with tempfile.TemporaryDirectory(dir=Path.home()) as d, tempfile.TemporaryDirectory(dir=writable("/var", "/var/tmp")) as v:
            (Path(d) / "secret").write_text("hunter2")
            (Path(v) / "secret").write_text("hunter3")
            (Path(v) / "file").write_text("hunter4")
            with mock.patch.object(sandbox, "FORBIDDEN_PATHS", [Path(v) / "file"]):
                self.assertNotIn("hunter4", self.run_in(f"cat {v}/file")[1])
            with mock.patch.object(sandbox, "FORBIDDEN_PATHS", [Path(v)]):
                self.assertNotIn("hunter3", self.run_in(f"cat {v}/secret")[1])
            self.assertNotIn("hunter2", self.run_in(f"cat {d}/secret")[1])

    def test_no_network_and_no_unix_sockets_in_either_mode(self):
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        unix = Path(writable("/run", f"/run/user/{os.getuid()}", "/var/tmp"), f"nl-test-{os.getpid()}.sock")
        us = socket.socket(socket.AF_UNIX)
        us.bind(str(unix))
        us.listen(1)
        self.addCleanup(srv.close)
        self.addCleanup(us.close)
        self.addCleanup(unix.unlink)
        for net in ("off", "tor"):
            code, out = self.run_in(f"python3 -c \"import socket; socket.create_connection(('127.0.0.1',{srv.getsockname()[1]}),2)\"", net=net)
            self.assertNotEqual(code, 0, out)
            code, out = self.run_in(f"python3 -c \"import socket; socket.socket(socket.AF_UNIX).connect('{unix}')\"", net=net)
            self.assertNotEqual(code, 0, out)

    def test_other_processes_are_invisible(self):
        self.assertLess(int(self.run_in("ls /proc | grep -c '^[0-9]'")[1]), 8)

    def test_no_bubblewrap_means_no_command(self):
        with mock.patch("linux_sandbox.shutil.which", return_value=None), self.assertRaises(PermissionError):
            self.run_in("true")


if __name__ == "__main__":
    unittest.main()
