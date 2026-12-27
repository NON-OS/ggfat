"""Opens files of the work folder one folder at a time, so a link put in place after the path was checked is refused."""
from __future__ import annotations

import contextlib
import os
import stat
from pathlib import Path

FOLDER = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def _open(base: Path, path: Path, flags: int, *, create: bool) -> int:
    parts = path.relative_to(base).parts
    if not parts:
        raise IsADirectoryError(f"{path} is a folder")
    at = os.open(base, FOLDER)
    try:
        for name in parts[:-1]:
            if create:
                with contextlib.suppress(FileExistsError):
                    os.mkdir(name, dir_fd=at)
            inner = os.open(name, FOLDER, dir_fd=at)
            os.close(at)
            at = inner
        file = os.open(parts[-1], flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o666, dir_fd=at)
    finally:
        os.close(at)
    if not stat.S_ISREG(os.fstat(file).st_mode):
        os.close(file)
        raise PermissionError(f"{parts[-1]} is not an ordinary file")
    return file


def read_text(base: Path, path: Path) -> str:
    """The text of `path`, a real path below `base`. OSError when it is missing, a link or not an ordinary file."""
    with open(_open(base, path, os.O_RDONLY, create=False), encoding="utf-8", errors="replace") as file:
        return file.read()


def write_text(base: Path, path: Path, text: str) -> None:
    """Writes `path`, a real path below `base`, and the folders it needs. OSError as for read_text."""
    descriptor = _open(base, path, os.O_WRONLY | os.O_CREAT, create=True)
    with open(descriptor, "w", encoding="utf-8") as file:
        file.truncate()
        file.write(text)
