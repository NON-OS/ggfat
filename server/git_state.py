"""What git follows in a work folder: for every repository in it, the files that name programs or another git folder."""
from __future__ import annotations

import contextlib
import os
import stat
from collections.abc import Iterator
from pathlib import Path

from linux_sandbox import GIT_PROGRAMS

NOT_PLAIN = b"\0"                          # a config or hook holds no zero byte in front, so this cannot be one's text
LINK, SHARED, OTHER = (NOT_PLAIN + kind for kind in (b"link ", b"shared ", b"other "))

State = dict[Path, bytes]


def git_folders(work: Path) -> Iterator[Path]:
    """Every entry named .git below `work`, and inside each the git folders of its submodules and worktrees."""
    for at, folders, files in os.walk(work):
        for folder in folders:
            _listable(Path(at, folder))
        for name in [n for n in [*folders, *files] if n.lower() == ".git"]:
            yield Path(at, name)
            if name in folders:
                folders.remove(name)
                for kind in ("modules", "worktrees"):
                    yield from (Path(deep) for deep, _, names in os.walk(Path(at, name, kind)) if "HEAD" in names)


def _listable(folder: Path) -> None:
    """git opens a file by its name also in a folder that may not be listed, so such a folder is made one that can be."""
    mode = folder.lstat().st_mode
    if stat.S_ISDIR(mode) and mode & stat.S_IXUSR and not mode & stat.S_IRUSR:
        with contextlib.suppress(OSError):
            folder.chmod(stat.S_IMODE(mode) | stat.S_IRUSR)


def read(path: Path) -> bytes:
    """What the file says. One that is a link, or has a second name to change it by, never reads like a plain one."""
    found = path.lstat()
    if stat.S_ISLNK(found.st_mode):
        return LINK + os.readlink(path).encode()
    if not stat.S_ISREG(found.st_mode):
        return OTHER
    try:
        return (SHARED if found.st_nlink > 1 else b"") + path.read_bytes()
    except OSError:                         # it may be made readable again later
        return OTHER


def state(work: Path) -> State:
    seen: State = {}
    for place in git_folders(work):
        if place.is_symlink() or not place.is_dir():
            seen[place] = read(place)
            continue
        for entry in place.iterdir():
            if entry.name.lower() == "hooks" and entry.is_dir() and not entry.is_symlink():
                seen |= {hook: read(hook) for hook in entry.iterdir() if not hook.name.endswith(".sample")}
            elif entry.name.lower() in GIT_PROGRAMS:
                seen[entry] = read(entry)
    return seen


def put_back(file: Path, old: bytes | None) -> None:
    """Gives the file its old text, or removes it. Always as a new file: the one there may have a second name."""
    with contextlib.suppress(OSError):
        file.parent.chmod(stat.S_IMODE(file.parent.stat().st_mode) | stat.S_IRWXU)
        if hasattr(os, "lchflags"):
            os.lchflags(file, 0)            # a Mac can lock a file against its own owner
    if file.is_dir() and not file.is_symlink():
        file.rename(file.with_name(f"{file.name}.taken-back-{os.urandom(4).hex()}"))
    else:
        file.unlink(missing_ok=True)
    if old is None or old == OTHER:
        return
    if old.startswith(LINK):
        file.symlink_to(os.fsdecode(old.removeprefix(LINK)))
    else:
        file.write_bytes(old.removeprefix(SHARED))
