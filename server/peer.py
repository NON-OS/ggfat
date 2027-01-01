"""Whose program is at the other end of a connection. An address on this computer is open to everyone who has an account on it, and
so the chats of one user would be open to the others."""
from __future__ import annotations

import os
import socket
import sys
from pathlib import Path

TABLES = (Path("/proc/net/tcp"), Path("/proc/net/tcp6"))        # Linux only. A Mac has no such list


def _written(end: tuple) -> tuple[str, str]:
    """An address and port as the two lists write them. A program that uses IPv6 is in the second one, also with an IPv4 address."""
    short = f"{int.from_bytes(socket.inet_aton(end[0]), sys.byteorder):08X}"
    marker = f"{int.from_bytes(bytes([0, 0, 255, 255]), sys.byteorder):08X}"
    return f"{short}:{end[1]:04X}", f"{'0' * 16}{marker}{short}:{end[1]:04X}"


def _owner(client: tuple, server: tuple) -> int | None:
    """The user whose socket goes from `client` to `server`. None when no open socket does. The port alone does not say whose it is:
    another user can take the port of an open page of this user, from 127.0.0.2."""
    for table, here, there in zip(TABLES, _written(client), _written(server), strict=True):
        for line in table.read_text().splitlines()[1:]:
            part = line.split()
            if (part[1], part[2]) == (here, there) and part[9] != "0":
                return int(part[7])                      # a socket without an inode was closed, and then the user is a made-up 0
    return None


def is_ours(client: tuple, server: tuple) -> bool:
    """Whether the program that connected from `client` belongs to this user, or to the administrator, who can read everything anyway."""
    try:
        return _owner(client, server) in (os.getuid(), 0)
    except FileNotFoundError:                            # not Linux, or no IPv6 and nothing found before it
        return not TABLES[0].exists()
