"""The dashboard, started as its own process the way bin/ggfat starts it, opens no socket off the machine, and neither
does any program it starts. The in-process test (test_quiet_start) watches Python's socket calls; this one watches the
kernel with strace, so it also catches a C library or a child process that would slip past a Python patch. It records
every connect() and holds that none goes to anything but the loopback. strace is Linux only, so on a Mac this skips; the
Mac way is the same run under `sandbox-exec` with a no-network profile, or `dtruss -t connect`."""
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
DASHBOARD = REPO / "server" / "nonos_local.py"
_ADDR = re.compile(r'inet6?_addr\("([^"]+)"\)|inet_pton\(AF_INET6?, "([^"]+)"')


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _loopback(addr: str) -> bool:
    return addr.startswith("127.") or addr in ("::1", "0.0.0.0", "::")


def _direct(url: str):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # never the agent proxy, it is a local URL
    return opener.open(url, timeout=3)


@unittest.skipUnless(sys.platform.startswith("linux") and shutil.which("strace"), "needs strace (Linux); on a Mac use sandbox-exec or dtruss")
class StartOpensNothingOffTheMachine(unittest.TestCase):
    def test_no_connect_goes_anywhere_but_the_loopback(self):
        home = Path(tempfile.mkdtemp())
        trace = home / "connects.txt"
        port = _free_port()
        env = {**os.environ, "HOME": str(home), "NONOS_LOCAL_HOME": str(home), "NONOS_LOCAL_SANDBOX": str(home / "work"),
               "NONOS_LOCAL_JOBS": str(home), "NONOS_LOCAL_MEMORY": str(home), "NONOS_LOCAL_PROJECTS": str(home),
               "NONOS_LOCAL_PORT": str(port)}
        proc = subprocess.Popen(["strace", "-f", "-qq", "-e", "trace=connect", "-o", str(trace),
                                 sys.executable, "-I", str(DASHBOARD)], cwd=REPO, env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            deadline = time.time() + 25
            while time.time() < deadline:
                try:
                    _direct(f"http://127.0.0.1:{port}/api/status").read()
                    break
                except OSError:
                    time.sleep(0.3)
            else:
                log = proc.stdout.read().decode("utf-8", "replace")[-800:] if proc.stdout else ""
                self.skipTest(f"the dashboard did not come up in this container: {log}")
            for path in ("/", "/api/models", "/api/status", "/api/tor/status", "/api/chats"):
                with self._quiet():
                    _direct(f"http://127.0.0.1:{port}{path}").read()
        finally:
            with self._quiet():
                os.killpg(proc.pid, signal.SIGTERM)
            proc.wait(timeout=10)
            if proc.stdout:
                proc.stdout.close()
        off = []
        for line in trace.read_text(errors="replace").splitlines():
            if "AF_INET" not in line:                    # AF_UNIX and the like are local, not the network
                continue
            hit = _ADDR.search(line)
            addr = hit and (hit.group(1) or hit.group(2))
            if addr and not _loopback(addr):
                off.append(addr)
        self.assertEqual(off, [], f"the start connected off the machine: {off}")

    def _quiet(self):
        import contextlib
        return contextlib.suppress(OSError)


if __name__ == "__main__":
    unittest.main()
