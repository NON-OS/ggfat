"""Which folders in the workspace GGFAT made for a task. Only these may be deleted together with one: the workspace is an
ordinary folder, and a project the user put there is the user's."""
from __future__ import annotations

import json
import os
from pathlib import Path

from config import HOME, SANDBOX, log

FILE = HOME / "made-folders.json"
JUST_BEFORE = 60           # seconds between making a folder and starting the task in it


def _all() -> dict[str, int]:
    try:
        known = json.loads(FILE.read_text())
        return known if isinstance(known, dict) else {}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        log(f"{FILE.name} is not readable, so the folders in it count as yours and are kept: {type(e).__name__}")
        return {}


def record(folder: Path) -> None:
    """Keeps the folder with its number on the disk, so that another folder that later gets the same name does not count."""
    now = {path: number for path, number in _all().items() if Path(path).is_dir()}
    part = FILE.with_suffix(".tmp")
    try:
        part.write_text(json.dumps({**now, str(folder): folder.stat().st_ino}))
        os.chmod(part, 0o600)
        part.replace(FILE)
    except OSError as e:             # the task can run all the same: the folder then counts as the user's
        log(f"{FILE.name} cannot be written: {e.strerror}")


def made(folder: Path, first_task: float) -> bool:
    """Whether GGFAT made this folder. One from before they were recorded counts when the disk says that it was made right
    before the first task in it started, at `first_task`. Linux does not say, so there such a folder stays."""
    if folder.parent != SANDBOX or folder.is_symlink() or not folder.is_dir():
        return False
    found = folder.stat()
    if (number := _all().get(str(folder))) is not None:
        return number == found.st_ino
    born = getattr(found, "st_birthtime", None)
    return born is not None and 0 <= first_task - born <= JUST_BEFORE
