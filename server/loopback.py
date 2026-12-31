"""Requests to the model process on this machine. They never use a proxy, whatever the environment says: a prompt sent
to 127.0.0.1 must not leave through one."""
from __future__ import annotations

import contextlib
import http.client
import socket
import threading
import urllib.request

_DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _hang_up(sock: socket.socket, stop: threading.Event) -> None:
    while not stop.wait(0.2):
        if sock.fileno() < 0:           # the answer was read to its end
            return
    with contextlib.suppress(OSError):
        sock.shutdown(socket.SHUT_RDWR)


def open_local(request: str | urllib.request.Request, timeout: float, stop: threading.Event | None = None):
    """The open response. URLError when nothing answers, HTTPError when it refuses.
    `stop` ends the connection as soon as it is set, also while the other side has nothing to say yet: a model that reads
    a long prompt is silent for a minute and more. Whoever waits for the answer then gets an OSError, an HTTPException or its end."""
    if stop is None:
        return _DIRECT.open(request, timeout=timeout)

    class Connection(http.client.HTTPConnection):
        def connect(self):
            super().connect()
            threading.Thread(target=_hang_up, args=(self.sock, stop), daemon=True).start()

    class Handler(urllib.request.HTTPHandler):
        def http_open(self, req):
            return self.do_open(Connection, req)

    return urllib.request.build_opener(urllib.request.ProxyHandler({}), Handler).open(request, timeout=timeout)
