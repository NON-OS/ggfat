"""One file that git follows: what it says, and giving it back its old text."""
from __future__ import annotations

import contextlib
import errno
import os
import stat
from pathlib import Path

NOT_PLAIN = b"\0"                          # a config or hook holds no zero byte in front, so this cannot be one's text
LINK, SHARED, OTHER = (NOT_PLAIN + kind for kind in (b"link ", b"shared ", b"other "))
ASIDE = ".taken-back-"
MOST_BYTES = 32 << 20
MOST_LINK = 1 << 20                        # git refuses a longer one


def read(path: Path) -> tuple[bytes, int]:
    """What the file says and its rights. One that is a link, or has a second name to change it by, never reads like a plain one."""
    found = path.lstat()
    if stat.S_ISLNK(found.st_mode):
        return LINK + os.fsencode(os.readlink(path)), 0
    if not stat.S_ISREG(found.st_mode):
        return OTHER, 0
    if found.st_size > MOST_BYTES:
        raise OSError(errno.EFBIG, os.strerror(errno.EFBIG))
    try:
        return (SHARED if found.st_nlink > 1 else b"") + path.read_bytes(), stat.S_IMODE(found.st_mode)
    except OSError:                         # it may be made readable again later
        return OTHER, 0


def target(text: bytes) -> str | None:
    """The path in a .git file, exactly as git takes it. None for everything git might read in another way."""
    line = text.removesuffix(b"\n")
    path = line.removeprefix(b"gitdir: ")
    if path == line or not path or len(text) > MOST_LINK or any(byte in path for byte in b"\0\r\n") or path != path.strip():
        return None
    return os.fsdecode(path)


def put_back(file: Path, old: tuple[bytes, int] | None) -> None:
    """Moves the file aside, so that nothing is lost, and gives it its old text and rights as a new file: the one there may
    have a second name to change it by."""
    for path in (file.parent, file):
        with contextlib.suppress(OSError):
            if hasattr(os, "lchflags"):
                os.lchflags(path, 0)        # a Mac can lock a file against its own owner
    with contextlib.suppress(OSError):
        file.parent.chmod(stat.S_IMODE(file.parent.stat().st_mode) | stat.S_IRWXU)
    file.rename(file.with_name(f"{file.name}{ASIDE}{os.urandom(4).hex()}"))
    if old is None or old[0] == OTHER:
        return
    if old[0].startswith(LINK):
        file.symlink_to(os.fsdecode(old[0].removeprefix(LINK)))
    else:
        file.write_bytes(old[0].removeprefix(SHARED))
        file.chmod(old[1])
