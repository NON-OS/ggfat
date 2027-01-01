"""Ends a command when GGFAT itself is killed.

The Linux jail dies with GGFAT. macOS has no such rule: a command went on by itself and could still write after the next start had
checked its git files. A small shell beside the command holds a pipe that only GGFAT can write to. The kernel closes the pipe when
GGFAT dies, however that happens, and the shell then ends the command and all it started. What made a process group of its own
goes on: there the next start only names what changed."""
from __future__ import annotations

import contextlib
import subprocess
import sys

NEEDED = not sys.platform.startswith("linux")
WAIT = 'read told || kill -s KILL -- "-$1"'        # read fails when the pipe closes without a line


def watch(group: int) -> subprocess.Popen:
    """Starts the watcher of a process group. In a session of its own, so that what ends GGFAT's group does not end it too."""
    return subprocess.Popen(["/bin/sh", "-c", WAIT, "sh", str(group)], cwd="/", env={}, stdin=subprocess.PIPE,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def over(watcher: subprocess.Popen) -> None:
    """Tells the watcher that the command has ended: its number may belong to another program soon."""
    with contextlib.suppress(BrokenPipeError):          # somebody ended the watcher
        watcher.communicate(b"over\n")
