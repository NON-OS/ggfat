"""The running dashboard asks no name server and opens no socket off the machine. test_start.py holds that the bind does no getfqdn.
Here a recorder stands over every name question (getaddrinfo with a name, gethostbyname, gethostbyaddr, getnameinfo, getfqdn) and
every socket connect to anything but 127.0.0.1 or ::1, while the real server answers the requests a browser makes on open: the page,
the model list, the status, the Tor status, and a chat load. At the end the recorder's list must be empty. A numeric connection to
the loopback asks no name server and is let through; a connection to the local Tor ports is loopback and also fine."""
import http.client
import socket
import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import throwaway  # noqa: F401  a server test loads this first; it cleans up what an import leaves behind
import nonos_local

_NAME_FUNCS = ("gethostbyname", "gethostbyname_ex", "gethostbyaddr", "getnameinfo", "getfqdn")


def _loopback(host) -> bool:
    if not isinstance(host, str):
        return False
    for family in (socket.AF_INET, socket.AF_INET6):
        try:
            packed = socket.inet_pton(family, host)
            return packed in (socket.inet_pton(socket.AF_INET, "127.0.0.1"), socket.inet_pton(socket.AF_INET6, "::1"))
        except OSError:
            continue
    return False


class Recorder:
    """Records every name question and every off-machine connect, and keeps them from reaching the network, so a clean
    run produces an empty list and a leaky one cannot actually leak during the test."""

    def __init__(self):
        self.asked = []
        self._orig = {}

    def __enter__(self):
        self._orig["getaddrinfo"] = socket.getaddrinfo
        self._orig["connect"] = socket.socket.connect
        for name in _NAME_FUNCS:
            self._orig[name] = getattr(socket, name)
        watch = self

        def getaddrinfo(host, *a, **k):
            if _loopback(host):
                return watch._orig["getaddrinfo"](host, *a, **k)
            watch.asked.append(("getaddrinfo", host))
            raise socket.gaierror(f"name lookup blocked in test: {host!r}")

        def connect(sock, address):
            host = address[0] if isinstance(address, tuple) else address
            if _loopback(host):
                return watch._orig["connect"](sock, address)
            watch.asked.append(("connect", host))
            raise OSError(f"off-machine connect blocked in test: {host!r}")

        socket.getaddrinfo = getaddrinfo
        socket.socket.connect = connect
        for name in _NAME_FUNCS:
            setattr(socket, name, self._refuse(name))
        return self

    def __exit__(self, *exc):
        socket.getaddrinfo = self._orig["getaddrinfo"]
        socket.socket.connect = self._orig["connect"]
        for name in _NAME_FUNCS:
            setattr(socket, name, self._orig[name])

    def _refuse(self, name):
        def call(*a, **k):
            self.asked.append((name, a[:1]))
            raise OSError(f"name question blocked in test: socket.{name}{a[:1]}")
        return call


class RunningDashboard(unittest.TestCase):
    def test_opening_and_using_the_dashboard_asks_no_name_server(self):
        server = nonos_local.Server((nonos_local.HOST, 0), nonos_local.Handler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with Recorder() as seen:
                for path in ("/", "/api/models", "/api/status", "/api/tor/status",
                             "/api/chats", "/api/chats/none", "/api/setup", "/api/agent/current"):
                    conn = http.client.HTTPConnection(nonos_local.HOST, port, timeout=8)
                    conn.request("GET", path)                 # what the page asks for on open, a chat load included
                    conn.getresponse().read()                 # drain, whatever the status; we judge only the name/connect list
                    conn.close()
                self.assertEqual(seen.asked, [])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
