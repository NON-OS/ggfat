"""Opens files of the work folder one folder at a time, so a link put in place after the path was checked is refused."""
from __future__ import annotations

import contextlib
import os
import stat
from pathlib import Path

FOLDER = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def _folder(base: Path, path: Path, *, create: bool) -> int:
    """The folder that `path` is in, opened."""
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
    except OSError:
        os.close(at)
        raise
    return at


def _plain(name: str, flags: int, at: int) -> int:
    file = os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=at)
    if not stat.S_ISREG(os.fstat(file).st_mode):
        os.close(file)
        raise PermissionError(f"{name} is not an ordinary file")
    return file


def read_text(base: Path, path: Path) -> str:
    """The text of `path`, a real path below `base`. OSError when it is missing, a link or not an ordinary file."""
    at = _folder(base, path, create=False)
    try:
        with open(_plain(path.name, os.O_RDONLY, at), encoding="utf-8", errors="replace") as file:
            return file.read()
    finally:
        os.close(at)


def write_text(base: Path, path: Path, text: str) -> None:
    """Writes `path`, a real path below `base`, and the folders it needs. OSError as for read_text. The new text goes into a file
    of its own first: on a full disk the old one stays as it was."""
    data = text.encode("utf-8")
    at = _folder(base, path, create=True)
    part = f".ggfat-{os.urandom(8).hex()}.part"
    try:
        mode = None
        with contextlib.suppress(FileNotFoundError):
            old = _plain(path.name, os.O_WRONLY, at)           # also refuses a file that the user has locked against writing
            mode = stat.S_IMODE(os.fstat(old).st_mode)
            os.close(old)
        try:
            with open(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o666, dir_fd=at), "wb") as file:
                if mode is not None:
                    os.fchmod(file.fileno(), mode)
                file.write(data)
                file.flush()
                os.fsync(file.fileno())                        # else a power cut right after can leave an empty file under the old name
            os.replace(part, path.name, src_dir_fd=at, dst_dir_fd=at)
        except OSError:
            with contextlib.suppress(OSError):
                os.unlink(part, dir_fd=at)
            raise
    finally:
        os.close(at)
