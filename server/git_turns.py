"""Who may change a work folder now, and which check of its git files never ended because GGFAT was killed.

Two tasks can share a folder. Were their checks to overlap, one would take what the other just did for something of the user's."""
from __future__ import annotations

import contextlib
import hashlib
import json
import threading
from collections.abc import Iterator
from pathlib import Path

import safe_write
from config import HOME
from git_state import Look
from sandbox import _LOCAL

DIR = HOME / "git-checks"
_busy: list[Path] = []
_free = threading.Condition()


@contextlib.contextmanager
def turn(work: Path) -> Iterator[None]:
    """Waits until no other task changes this folder, one in it or one around it. InterruptedError when the user stops the wait."""
    stop = getattr(_LOCAL, "stop", None)
    with _free:
        while any(work.is_relative_to(other) or other.is_relative_to(work) for other in _busy):
            if stop is not None and stop.is_set():
                raise InterruptedError("stopped by the user")
            _free.wait(0.5)
        _busy.append(work)
    try:
        yield
    finally:
        with _free:
            _busy.remove(work)
            _free.notify_all()


def _record(work: Path) -> Path:
    return DIR / f"{hashlib.sha256(bytes(work)).hexdigest()[:16]}.json"


def marks(look: Look) -> dict[str, str]:
    """For every file git follows a sign of what it says, without the text: settings can hold a password."""
    return {ascii(str(file)): hashlib.sha256(repr(look.sign(file)).encode()).hexdigest() for file in look.files}


def begin(look: Look, made: list[Path]) -> None:
    """`made`: files GGFAT itself has put in the project's .git for the time of the command."""
    DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    safe_write.write(_record(look.work), json.dumps({"marks": marks(look), "made": [path.name for path in made]}))


def end(work: Path) -> None:
    _record(work).unlink(missing_ok=True)


def never_ended(work: Path) -> dict | None:
    """What was written down before a command whose check never came. None when every check ended."""
    try:
        found = json.loads(_record(work).read_text())
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        found = None                            # nothing in it can be trusted, so every file counts as new
    sound = isinstance(found, dict) and isinstance(found.get("marks"), dict) and isinstance(found.get("made"), list)
    return found if sound else {"marks": {}, "made": []}
