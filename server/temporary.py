"""Folders that GGFAT needs for a moment, and what a killed one leaves behind of them.

Each is written down before it is used: where, its number on the disk, and which GGFAT made it. The next start deletes those
whose GGFAT is gone, and nothing that is not written down."""
from __future__ import annotations

import contextlib
import json
import os
import shutil
import tempfile
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import orphan
import parking
import safe_write
from config import HOME, log

FILE = HOME / "temporary-folders.json"
STARTED = time.time()
_lock = threading.Lock()


def _known() -> dict[str, dict]:
    try:
        known = json.loads(FILE.read_text())
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        log(f"{FILE.name} is not readable, so no folder in it is deleted: {type(e).__name__}")
        return {}
    return {path: entry for path, entry in known.items() if isinstance(entry, dict)} if isinstance(known, dict) else {}


def _change(add: dict[str, dict], remove: set[str]) -> None:
    now = {path: entry for path, entry in _known().items() if path not in remove}
    safe_write.write(FILE, json.dumps({**now, **add}))


def make(prefix: str, place: Path | str | None) -> Path:
    """A new folder that only this user can open. OSError when it cannot be made or written down."""
    folder = Path(tempfile.mkdtemp(prefix=prefix, dir=place)).resolve()
    try:
        with _lock:
            _change({str(folder): {"number": folder.stat().st_ino, "ggfat": orphan.me()}}, set())
    except OSError:
        folder.rmdir()
        raise
    return folder


def drop(folder: Path) -> None:
    shutil.rmtree(folder, ignore_errors=True)
    if not folder.exists():                      # one that could not be deleted whole is tried again at the next start
        with _lock, contextlib.suppress(OSError):
            _change({}, {str(folder)})


@contextlib.contextmanager
def lent(prefix: str, place: Path | str | None) -> Iterator[Path]:
    folder = make(prefix, place)
    try:
        yield folder
    finally:
        drop(folder)


def _is_left(path: str, entry: dict) -> bool:
    folder = Path(path)
    try:
        return not folder.is_symlink() and folder.is_dir() and folder.stat().st_ino == entry["number"]
    except (OSError, KeyError):
        return False


def clear() -> int:
    """Deletes what a GGFAT that is gone has left, and returns how many things that were."""
    with _lock:
        known = {path: entry for path, entry in _known().items() if not orphan.lives(entry.get("ggfat"))}
    left = [Path(path) for path, entry in known.items() if _is_left(path, entry)]
    for folder in left:
        shutil.rmtree(folder, ignore_errors=True)
    if gone := {path for path in known if Path(path) not in left or not os.path.lexists(path)}:
        with _lock, contextlib.suppress(OSError):
            _change({}, gone)
    count = len(left) + (0 if orphan.another() else parking.clear(before=STARTED))
    if count:
        log(f"deleted {count} temporary things that an earlier GGFAT left when it was killed")
    return count
