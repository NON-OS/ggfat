"""ggfat start: the dashboard keeps running when the program that started it is stopped."""
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SERVER = """import http.server, os
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b"{}")
    def log_message(self, *a): pass
http.server.HTTPServer(("127.0.0.1", int(os.environ["NONOS_LOCAL_PORT"])), H).serve_forever()
"""


class Start(unittest.TestCase):
    def test_the_dashboard_loads_without_the_cryptography_package(self):
        code = ("import sys; sys.modules['cryptography'] = None; sys.path[:0] = ['tests', 'server']; import throwaway, agent, http_api, project_memory\n"
                "from pathlib import Path; from types import SimpleNamespace\n"
                "print(project_memory.recall(Path('.'), SimpleNamespace(model='m')))")
        run = subprocess.run([sys.executable, "-c", code], cwd=REPO, capture_output=True, text=True, timeout=60)
        self.assertEqual((run.returncode, run.stdout.splitlines()[-1:]), (0, ["([], '', '')"]), run.stderr[-500:])

    def test_the_dashboard_starts_without_asking_a_name_server(self):
        code = ("import sys; sys.path[:0] = ['tests', 'server']; import throwaway, nonos_local, socket; from unittest import mock\n"
                "with mock.patch.object(socket, 'getfqdn', side_effect=AssertionError('asked')), nonos_local.Server(('127.0.0.1', 0), nonos_local.Handler) as server:\n"
                "    print(server.server_name, server.server_port == server.server_address[1])")
        run = subprocess.run([sys.executable, "-c", code], cwd=REPO, capture_output=True, text=True, timeout=60)
        self.assertEqual((run.returncode, run.stdout.splitlines()[-1:]), (0, ["127.0.0.1 True"]), run.stderr[-500:])

    def test_both_installers_ask_for_the_cryptography_package(self):
        for name in ("install.sh", "install-linux.sh"):
            self.assertRegex((REPO / "scripts" / name).read_text(), r'(?m)^[^#\n]*install .*-r "\$REPO/scripts/requirements\.txt"', name)
        self.assertRegex((REPO / "scripts/requirements.txt").read_text(), r"(?m)^cryptography==")

    def test_every_command_finds_its_files_the_way_ggfat_starts_it(self):
        programs = set(re.findall(r'exec "\$PY" -I "\$REPO/(\S+\.py)"', (REPO / "bin/ggfat").read_text()))
        self.assertIn("scripts/speed.py", programs)
        for program in programs:
            run = subprocess.run([sys.executable, "-I", str(REPO / program), "--help"], capture_output=True, text=True, timeout=60)
            self.assertEqual(run.returncode, 0, program + "\n" + run.stderr[-600:])

    def test_before_an_installation_a_python_that_is_too_old_is_passed_over(self):
        with tempfile.TemporaryDirectory() as tmp:
            for tool in ("bash", "readlink", "dirname", "env", "sed"):
                os.symlink(shutil.which(tool), Path(tmp, tool))
            old = Path(tmp, "python3")
            old.write_text("#!/bin/bash\nexit 1\n")
            old.chmod(0o755)
            env = {"PATH": tmp, "HOME": tmp}
            run = subprocess.run([shutil.which("bash"), str(REPO / "bin/ggfat"), "fit", "--help"], env=env, capture_output=True, text=True, timeout=60)
            self.assertEqual((run.returncode, run.stdout.strip()), (1, "this needs Python 3.10 or newer: run scripts/install.sh first"), run.stderr)
            new = Path(tmp, "python3.12")
            new.write_text(f'#!/bin/bash\nexec "{sys.executable}" "$@"\n')
            new.chmod(0o755)
            run = subprocess.run([shutil.which("bash"), str(REPO / "bin/ggfat"), "fit", "--help"], env=env, capture_output=True, text=True, timeout=60)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertIn("usage", run.stdout)

    def test_outlives_the_group_that_started_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for folder in ("repo/bin", "repo/server", "home/venv/bin", "path"):
                (root / folder).mkdir(parents=True)
            shutil.copy(REPO / "bin/ggfat", root / "repo/bin/ggfat")
            (root / "repo/server/nonos_local.py").write_text(SERVER)
            python = root / "home/venv/bin/python"
            python.write_text(f'#!/bin/bash\nexec "{sys.executable}" "$@"\n')
            for name in ("open", "xdg-open"):     # no browser window from a test
                (root / "path" / name).write_text("#!/bin/bash\n")
                (root / "path" / name).chmod(0o755)
            python.chmod(0o755)
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                port = s.getsockname()[1]
            env = {**os.environ, "NONOS_LOCAL_HOME": str(root / "home"), "NONOS_LOCAL_PORT": str(port),
                   "PATH": f"{root / 'path'}:{os.environ['PATH']}"}
            env.pop("NONOS_LOCAL_BROWSER", None)
            ggfat = [str(root / "repo/bin/ggfat")]
            shell = subprocess.Popen(["bash", "-c", '"$0" start; sleep 60', *ggfat], env=env, start_new_session=True,
                                     stdout=subprocess.PIPE, text=True)
            try:
                self.assertIn("GGFAT: http", shell.stdout.readline())
                os.killpg(shell.pid, signal.SIGTERM)
                shell.wait(10)
                time.sleep(0.5)
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/status", timeout=5) as reply:
                    self.assertEqual(reply.status, 200)
            finally:
                shell.stdout.close()
                stopped = subprocess.run([*ggfat, "stop"], env=env, capture_output=True, text=True)
            self.assertIn("stopped", stopped.stdout)


if __name__ == "__main__":
    unittest.main()
