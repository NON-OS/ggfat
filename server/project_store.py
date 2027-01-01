"""Projects on disk, one JSON file each, so a project outlives a restart."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

import safe_write
from config import HOME, log

DIR = Path(os.environ.get("NONOS_LOCAL_PROJECTS", HOME / "agent-projects"))

FIELDS = {"id": str, "status": str, "milestones": list}      # what every project has


def save(project: dict) -> None:
    """Writes the project. OSError when the disk refuses it."""
    DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(DIR, 0o700)
    safe_write.write(DIR / f"{project['id']}.json", json.dumps(project))


def load(pid: str) -> dict | None:
    """A project by its id. None when there is none, or its file is damaged."""
    if not re.fullmatch(r"[0-9a-f]{12}", pid):       # it becomes a file name
        return None
    try:
        project = json.loads((DIR / f"{pid}.json").read_text())
        if not isinstance(project, dict) or not all(isinstance(project.get(key), kind) for key, kind in FIELDS.items()):
            raise ValueError("not a project")
        return project
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        log(f"project {pid} not readable: {type(e).__name__}")
        return None


def forget_job(jid: str) -> None:
    """Deletes every project whose last remaining session was this one, and drops the session from the others."""
    for file in DIR.glob("*.json"):
        project = load(file.stem)
        if not project:
            continue
        stones = [m for m in project.get("milestones", []) if m.get("job")]
        if jid not in [m["job"] for m in stones] + [project.get("job")]:
            continue
        for stone in stones:
            stone["job"] = "" if stone["job"] == jid else stone["job"]
        if any(m["job"] for m in stones):
            save(project)
        else:
            file.unlink(missing_ok=True)


def newest() -> dict | None:
    """The project saved last, or None."""
    files = sorted(DIR.glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True)
    return next((p for f in files if (p := load(f.stem))), None)
