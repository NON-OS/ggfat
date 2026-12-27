"""Requests to the model process on this machine. They never use a proxy, whatever the environment says: a prompt sent
to 127.0.0.1 must not leave through one."""
from __future__ import annotations

import urllib.request

_DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def open_local(request: str | urllib.request.Request, timeout: float):
    """The open response. URLError when nothing answers, HTTPError when it refuses."""
    return _DIRECT.open(request, timeout=timeout)
