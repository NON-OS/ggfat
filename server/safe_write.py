"""Writes a file whole or not at all: on a full disk the old file is still there."""
from __future__ import annotations

import contextlib
import os
import threading
from pathlib import Path

_lock = threading.Lock()           # two threads that save the same file would write into one half-made copy


def write(path: Path, data: str | bytes, *, new: bool = False) -> None:
    """Puts `data` in `path`, for this user only. With `new` the file must not be there yet. OSError when the disk refuses."""
    part = path.with_suffix(".tmp")
    with _lock:
        try:
            with open(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as file:
                os.fchmod(file.fileno(), 0o600)            # one that was left by an older version may be open to others
                file.write(data.encode() if isinstance(data, str) else data)
                file.flush()
                os.fsync(file.fileno())
            if new:
                os.link(part, path)
            else:
                os.replace(part, path)
        finally:
            with contextlib.suppress(OSError):
                part.unlink(missing_ok=True)
