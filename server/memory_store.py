"""What the agent learned about a project, kept for the next session: one small file per folder, outside the folder.

Only sessions that never touched untrusted content are remembered. Otherwise a poisoned file read once could leave
instructions for every later session."""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

from config import HOME, log

DIR = Path(os.environ.get("NONOS_LOCAL_MEMORY", HOME / "agent-memory"))
KEEP_SESSIONS = 8
MAX_TASK_CHARS, MAX_REPORT_CHARS, MAX_NOTE_CHARS = 300, 900, 300
MAX_NOTES = 12


def _file(folder: Path) -> Path:
    return DIR / (hashlib.sha256(str(folder).encode()).hexdigest()[:16] + ".json")


def recall(folder: Path) -> list[dict]:
    """The remembered sessions of a folder, oldest first. Empty when there are none or the file is damaged."""
    try:
        return json.loads(_file(folder).read_text())["sessions"][-KEEP_SESSIONS:]
    except FileNotFoundError:
        return []
    except (OSError, ValueError, KeyError, TypeError) as e:
        log(f"project memory not readable: {type(e).__name__}")
        return []


def remember(folder: Path, task: str, report: str, notes: list[str], verified: str) -> None:
    """Adds one session. A failure to save is logged and does not stop the job."""
    try:
        DIR.mkdir(parents=True, exist_ok=True)
        os.chmod(DIR, 0o700)
        rec = {"when": time.strftime("%Y-%m-%d"), "task": task[:MAX_TASK_CHARS], "report": report[:MAX_REPORT_CHARS],
               "notes": [n[:MAX_NOTE_CHARS] for n in notes[-MAX_NOTES:]], "tests": verified}
        f = _file(folder)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps({"folder": str(folder), "sessions": [*recall(folder), rec][-KEEP_SESSIONS:]}))
        os.chmod(tmp, 0o600)
        tmp.replace(f)
    except OSError as e:
        log(f"project memory not saved: {e}")


def forget(folder: Path, task: str) -> None:
    """Removes what was remembered of one task."""
    file, kept = _file(folder), [s for s in recall(folder) if s.get("task") != task[:MAX_TASK_CHARS]]
    try:
        if kept:
            file.write_text(json.dumps({"folder": str(folder), "sessions": kept}))
        else:
            file.unlink(missing_ok=True)
    except OSError as e:
        log(f"project memory not changed: {e}")


def as_text(folder: Path, room: int) -> str:
    """The newest sessions that fit in `room` characters, oldest first."""
    out: list[str] = []
    for s in reversed(recall(folder)):
        block = "\n".join([f"{s['when']}  task: {s['task']}  (tests: {s['tests']})", f"  report: {s['report']}",
                           *(f"  note: {n}" for n in s["notes"])])
        if len(block) > room:
            break
        out.insert(0, block)
        room -= len(block)
    return "\n".join(out)
