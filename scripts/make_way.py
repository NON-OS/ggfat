#!/usr/bin/env python3
"""Runs a long command and ends it when you need the computer: when you use GGFAT, when another program loads a model, or
when swap has grown by 1 GB.

  python3 scripts/make_way.py python3 scripts/bench_agent.py --model qwen4u --task review_vault --runs 5

The command is asked to end, as with Ctrl-C in its window, and unloads its model itself. It does not begin while a model is loaded."""
from __future__ import annotations

import json
import signal
import subprocess
import sys
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import swap
from config import BACKEND_PORT, HOST, PORT
from loopback import open_local
from sysinfo import other_model_servers

EVERY_SECONDS = 5


def _asked(path: str) -> dict:
    """What the running dashboard answers, empty when there is none."""
    try:
        with open_local(f"http://{HOST}:{PORT}{path}", timeout=5) as answer:
            said = json.load(answer)
    except (OSError, ValueError, urllib.error.URLError):
        return {}
    return said if isinstance(said, dict) else {}


def dashboard_does() -> str:
    """What the dashboard does now, "" when nothing. It cannot load a model while a run holds one, and then says so as an error."""
    if _asked("/api/agent/current").get("running"):
        return "an agent task"
    now = _asked("/api/status")
    return "" if now.get("state") in (None, "idle") else f"{now['state']} {now.get('error') or ''}".strip()


class Watch:
    """`why()` is "" until the run has to end. What the dashboard already showed when it began does not count."""

    def __init__(self) -> None:
        self.swap, self.did = swap.used_gb(), dashboard_does()

    def why(self) -> str:
        if (grown := swap.used_gb() - self.swap) > swap.MOST_GB:
            return f"swap grew by {grown:.1f} GB"
        if (now := dashboard_does()) and now != self.did:
            return "you use GGFAT"
        self.did = now
        return "another program loaded a model" if other_model_servers(BACKEND_PORT) else ""


def before() -> str:
    """Why a run may not begin: a model is loaded already, or a task is running."""
    if _asked("/api/agent/current").get("running") or _asked("/api/status").get("model") or other_model_servers(BACKEND_PORT):
        return "A model is loaded or a task is running. Unload it or wait for the end, then run this again."
    return ""


def run(command: list[str], every: float = EVERY_SECONDS) -> tuple[int, str]:
    """The command's exit code, and why it was ended early, "" when it ended by itself."""
    watch, work, why = Watch(), subprocess.Popen(command), ""
    while True:
        try:
            return work.wait(every if not why else None), why
        except subprocess.TimeoutExpired:
            if why := watch.why():
                print(f"Ending early: {why}.", flush=True)
                work.send_signal(signal.SIGTERM)
        except KeyboardInterrupt:                   # the command got it too, and has to unload its model
            why = why or "you stopped it"


def main() -> None:
    if not sys.argv[1:]:
        raise SystemExit(__doc__)
    if why := before():
        raise SystemExit(why)
    code, why = run(sys.argv[1:])
    raise SystemExit(code or bool(why))


if __name__ == "__main__":
    main()
