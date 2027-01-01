"""What git follows in a work folder: for every repository in it, the files that name programs or another git folder."""
from __future__ import annotations

import os
import stat
from pathlib import Path

from file_names import fold
from git_files import ASIDE, LINK, OTHER, SHARED, read, target
from git_names import MOST_INCLUDES, Settings, around, everywhere, included, inside, named, settings

BELOW = {"info": ("attributes",), "objects": ("alternates",), "rebase-merge": ("git-rebase-todo",), "sequencer": ("todo",)}


class Look:
    """One look at the work folder. What cannot be looked at is kept in `unchecked`, and everything else is still looked at."""

    def __init__(self, work: Path, closed: frozenset[str] | None = None):
        """`closed`: the folders without rights at the look before. One that is new since then is opened and looked into."""
        self.work, self.known, self.closed = work, closed, set()
        self.files: dict[Path, tuple[bytes, int]] = {}
        self.role: dict[Path, str] = {}
        self.leads: dict[Path, str] = {}        # where a .git file really ends up, so that a link on the way cannot change it
        self.places: set[Path] = set()          # the git folders
        self.tops: set[Path] = set()            # where their programs start
        self.unchecked: list[str] = []
        self._walk()
        try:
            self._named_by_settings()
        except OSError as e:
            self.unchecked.append(f"{work} ({e})")

    def sign(self, file: Path) -> tuple[bytes | None, int, str | None]:
        """What must stay the same about a file. A right to be run counts, a right to read does not."""
        text, mode = self.files.get(file, (None, 0))
        return text, mode & 0o111, self.leads.get(file)

    def repositories(self) -> set[Path] | None:
        """Every .git folder, what git keeps in one for submodules and worktrees, and every .git file that leads to one. None when
        a part of the folder could not be looked at."""
        if self.unchecked or self.closed:
            return None
        found = {place for place in self.places if ".git" in map(fold, place.parts)}
        return {path for path in found | self.leads.keys() if path.is_relative_to(self.work)}

    def _entries(self, folder: str | Path) -> list[os.DirEntry]:
        try:
            try:
                return list(os.scandir(folder))
            except PermissionError:
                return list(os.scandir(folder)) if self._open(folder) else []
        except (FileNotFoundError, NotADirectoryError):
            return []
        except OSError as e:
            self.unchecked.append(f"{folder} ({e.strerror})")
            return []

    def _open(self, folder: str | Path) -> bool:
        """Whether a folder that could not be listed is open now. git opens a file by its name also in one that cannot be listed."""
        found = os.stat(folder)
        if found.st_uid != os.geteuid():        # made by another user, so not by a command of ours
            return False
        if not found.st_mode & stat.S_IXUSR and (self.known is None or str(folder) in self.known):
            self.closed.add(str(folder))        # the user's own, and git cannot enter it either
            return False
        os.chmod(folder, stat.S_IMODE(found.st_mode) | stat.S_IRUSR | stat.S_IXUSR)
        return True

    def _walk(self) -> None:
        left = [str(self.work)]
        while left:
            at = left.pop()
            entries = self._entries(at)
            names = {fold(entry.name) for entry in entries}
            # git knows a repository by what lies in it, under any name; the shared one of a worktree needs no HEAD
            if fold(os.path.basename(at)) == ".git" or {"objects", "refs"} <= names or {"head", "commondir"} <= names:
                self._git_folder(Path(at), entries, "commondir" in names)
            for entry in entries:
                try:
                    folder = entry.is_dir(follow_symlinks=False)
                except OSError as e:
                    self.unchecked.append(f"{entry.path} ({e.strerror})")
                    continue
                if folder:
                    left.append(entry.path)
                elif fold(entry.name) == ".git":
                    self._link(Path(entry.path))

    def _link(self, file: Path) -> None:
        self._see(file, "link")
        self.tops.add(file.parent)
        path = target(self.files[file][0].removeprefix(SHARED)) if file in self.files else None
        self.leads[file] = os.path.realpath(file.parent / path) if path else ""

    def _git_folder(self, git: Path, entries: list[os.DirEntry], worktree: bool) -> None:
        self.places.add(Path(os.path.realpath(git)))
        self.tops |= {git, git.parent}
        for entry in entries:
            name, path = fold(entry.name), Path(entry.path)
            if name in ("config", "config.worktree"):
                self._see(path, "settings")
            elif name == "commondir" or (name == "gitdir" and worktree):
                self._see(path, name)
            elif name == "hooks":
                self._hooks(path)
            for deep in BELOW.get(name, ()):
                inner = self._entries(path / "info") if name == "objects" else self._entries(path)
                for found in inner:
                    if fold(found.name) == deep:
                        self._see(Path(found.path), "steps" if "todo" in deep else "program")

    def _hooks(self, folder: Path) -> None:
        if folder.is_symlink() or not folder.is_dir():
            self._see(folder, "program")
        if folder.is_dir() and inside(folder, self.work):
            for entry in self._entries(os.path.realpath(folder)):
                if entry.is_dir(follow_symlinks=False):
                    self._hooks(Path(entry.path))
                elif not entry.name.endswith(".sample") and ASIDE not in entry.name:
                    self._see(Path(entry.path), "program")

    def _see(self, file: Path, role: str) -> None:
        """Keeps what the file says, and when it is a link what the file behind it says."""
        if file in self.files:
            return
        try:
            self.files[file], self.role[file] = read(file), role
        except FileNotFoundError:
            return
        except OSError as e:
            self.unchecked.append(f"{file} ({e.strerror})")
            return
        behind = Path(os.path.realpath(file))
        if role in ("program", "settings") and file.is_symlink() and behind.is_file() and inside(behind, self.work):
            self._see(behind, role)

    def _named_by_settings(self) -> None:
        """The user's own settings may name hooks, programs and more settings that lie in the project."""
        all_found: list[Settings] = [everywhere()]
        for file in included(all_found[0], Path.home()):
            if inside(file, self.work):
                self._see(Path(os.path.realpath(file)), "settings")
        outer, top = around(self.work)
        tops = self.tops | ({top} if top else set())
        left = [(file, said[0]) for file, said in self.files.items() if self.role[file] == "settings"]
        left += [(file, file.read_bytes()) for file in outer]
        seen: set[Path] = set()
        while left:
            file, text = left.pop()
            if file in seen or text.startswith((LINK, OTHER)):
                continue
            seen.add(file)
            found = settings(text.removeprefix(SHARED), self.work) or ()
            tops |= {file.parent / value for key, value in found if key == "core.worktree"}
            all_found.append(found)
            for more in included(found, file.parent):
                real = Path(os.path.realpath(more))
                if real.is_file() and len(seen) < MOST_INCLUDES:
                    if inside(real, self.work):
                        self._see(real, "settings")
                    left.append((real, real.read_bytes()))
        for found in all_found:
            for file in named(found, tops):
                if inside(file, self.work):
                    self._see(Path(os.path.realpath(file)), "program")
