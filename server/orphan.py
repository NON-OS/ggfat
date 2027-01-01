"""Ends a model process whose GGFAT is gone. One that was killed, or ran out of memory, cannot stop its model itself. The model then
kept its gigabytes and its port, and every later question was told to close a program that the user never started."""
from __future__ import annotations

import contextlib
import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import safe_write
from config import HOME, log

FILE = HOME / "engine-process.json"
PATIENCE = 20              # seconds to end by itself
_lock = threading.Lock()


def _birth(pid: int) -> str:
    """When this process began, or "" when there is none: after a restart the same number can belong to any program."""
    if sys.platform.startswith("linux"):
        try:
            state = Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()
            # Z has ended and only waits for its parent to ask about it, which in a container may be never
            return "" if state[0] == "Z" else state[19] + Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        except OSError:
            return ""
    asked = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True, timeout=5, env={**os.environ, "TZ": "UTC", "LC_ALL": "C"})
    return asked.stdout.strip()


def _lives(who: list) -> bool:
    return bool(who[1]) and _birth(int(who[0])) == who[1]


def me() -> list:
    """This GGFAT, so that a later one can tell whether it is still there."""
    return [os.getpid(), _birth(os.getpid())]


def lives(who: object) -> bool:
    """Whether the process written down with me() is there. One that nobody can say anything about counts as there."""
    try:
        return _lives(who)
    except (TypeError, ValueError, IndexError, subprocess.SubprocessError):
        return True


def another() -> bool:
    """Whether the GGFAT that started a model last is a different one and still there."""
    try:
        ggfat = json.loads(FILE.read_text())["ggfat"]
        return ggfat[0] != os.getpid() and lives(ggfat)
    except FileNotFoundError:
        return False
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return True


def note(engine: int) -> None:
    """Remembers the model process that this GGFAT has just started, in a process group of its own."""
    try:
        safe_write.write(FILE, json.dumps({"engine": [engine, _birth(engine)], "ggfat": me()}))
    except (OSError, subprocess.SubprocessError) as e:
        log(f"the model process could not be written down: {type(e).__name__}")


def end() -> bool:
    """Ends the model of a GGFAT that is gone, and returns whether there was one. Never one that a running GGFAT uses."""
    with _lock:
        try:
            kept = json.loads(FILE.read_text())
            engine = kept["engine"]
            if _lives(kept["ggfat"]) or not _lives(engine):
                return False
        except (OSError, ValueError, KeyError, TypeError, IndexError, subprocess.SubprocessError):
            return False
        log(f"ending the model process {engine[0]}: the GGFAT that started it is gone")
        with contextlib.suppress(ProcessLookupError):
            os.killpg(engine[0], signal.SIGTERM)
            os.killpg(engine[0], signal.SIGCONT)        # one that was paused to keep the computer cool never sees the first
            until = time.monotonic() + PATIENCE
            while _lives(engine):
                if time.monotonic() > until:
                    os.killpg(engine[0], signal.SIGKILL)
                    break
                time.sleep(0.1)
        return True
