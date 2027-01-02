"""Undo for the agent: a private git history of each work folder, kept outside it."""
from __future__ import annotations

import contextlib
import hashlib
import os
import subprocess
import threading
from pathlib import Path

from config import HOME
from sandbox import jailed
from tools import SKIP_DIRS

GIT_TIMEOUT_SECONDS = 600          # the first copy of a big folder takes a while, the later ones do not
_LOCKS: dict[Path, threading.Lock] = {}


def history_of(folder: Path) -> Path:
    """Where the undo history of a work folder is kept."""
    return HOME / "checkpoints" / (hashlib.sha256(str(folder).encode()).hexdigest()[:16] + ".git")


def _repositories(folder: Path) -> list[str]:
    """The folders in `folder` that are a git repository or a worktree of their own, outer ones first."""
    found = []
    for at, folders, files in os.walk(folder):
        if at != str(folder) and (".git" in folders or ".git" in files):
            found.append(at)
        folders[:] = [name for name in folders if name not in SKIP_DIRS]
    return found


class Checkpoints:
    """A private git history of the work folder, kept outside it (the user's own .git is never touched).
    One snapshot before every change, so any step can be undone. Git runs in the agent's sandbox, without a network and
    without the user's git settings: a folder can hold repositories whose own settings name programs to run."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.git_dir = history_of(folder)
        if not (self.git_dir / "HEAD").exists():
            self.git_dir.mkdir(parents=True, exist_ok=True)
            os.chmod(self.git_dir.parent, 0o700)   # copies of the user's files: this user only
            self.git("init", "-q")
            (self.git_dir / "info").mkdir(exist_ok=True)
            (self.git_dir / "info" / "exclude").write_text("\n".join(["/.git/", *[f"{d}/" for d in SKIP_DIRS]]) + "\n")

    def git(self, *a: str) -> str:
        command = ["git", f"--git-dir={self.git_dir}", f"--work-tree={self.folder}", "-c", "user.name=nonos-local",
                   "-c", "user.email=agent@localhost", "-c", "commit.gpgsign=false", "-c", "core.fsmonitor=false", "-c", "core.quotePath=false", *a]
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(self.git_dir),
               "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0"}
        with _LOCKS.setdefault(self.git_dir, threading.Lock()):
            # only this program writes here and one at a time: a lock file is left from a git that was killed
            (self.git_dir / "index.lock").unlink(missing_ok=True)
            try:
                p = subprocess.run(jailed(command, "off", self.folder, history=self.git_dir), env=env, cwd=self.folder,
                                   capture_output=True, text=True, errors="replace", timeout=GIT_TIMEOUT_SECONDS)
            except subprocess.TimeoutExpired:
                raise RuntimeError(f"this folder is too big to keep an undo copy of: it took over {GIT_TIMEOUT_SECONDS // 60} "
                                   "minutes. Pick a smaller folder inside it") from None
        # add ends with 1 when it left out something it cannot read, and has added everything else
        if p.returncode != 0 and a[0] != "diff" and not (a[0] == "add" and p.returncode == 1):
            raise RuntimeError(p.stderr.strip()[:300])
        return p.stdout

    def snap(self, label: str, file: Path | None = None) -> str:
        """Copies the folder. `file` is about to be changed: it is copied even when the project's .gitignore names it."""
        self._open_repositories()
        self.git("add", "-A", "--ignore-errors")
        if file is not None and file.is_file():
            with contextlib.suppress(RuntimeError):
                self.git("add", "-f", "--", str(file))
        self.git("commit", "-q", "--allow-empty", "-m", label)
        return self.git("rev-parse", "HEAD").strip()

    def _open_repositories(self) -> None:
        """Lets git copy the files of repositories in the folder. It would only note that one is there, and undo would leave all
        that was done in it. When its index already names a file in such a folder, git goes through it as through any other."""
        found = [os.path.relpath(at, self.folder) for at in _repositories(self.folder)]
        if not found:
            return
        entered = {str(folder) for name in self.git("ls-files", "-z").split("\0") for folder in Path(name).parents}
        new = [at for at in found if at not in entered]
        if not new:
            return
        empty = self.git("hash-object", "-w", "/dev/null").strip()
        for at in new:
            self.git("update-index", "--add", "--replace", "--cacheinfo", f"100644,{empty},{at}/.ggfat-opens")      # never on the disk: add takes it out

    def _links(self, *listing: str) -> set[str]:
        """The folders that git only noted as repositories."""
        return {row.partition("\t")[2] for row in self.git(*listing).split("\0") if row.startswith("160000 ")}

    def restore(self, commit: str) -> None:
        with contextlib.suppress(RuntimeError):         # going back must work also when the present state cannot be kept
            self.snap("before undo")
        for at in self._links("ls-tree", "-r", "-z", commit):       # no copy of its files then: without this, git would delete them
            self.git("rm", "-r", "-q", "--cached", "--ignore-unmatch", "--", f":(literal){at}")
        self.git("reset", "-q", "--hard", commit)

    def lines(self, a: str) -> str:
        """Every changed line since `a`, as a unified diff of the files as they are now."""
        self.snap("before the review")
        return self.git("diff", "--no-color", "--no-ext-diff", "--unified=4", a, "HEAD")

    def left(self, a: str) -> list[str]:
        """The files that are new or changed since `a`, by whatever program, and are still there."""
        self.snap("before the review")
        return [name for name in self.git("diff", "--name-only", "--no-renames", "--diff-filter=d", "-z", a, "HEAD").split("\0") if name]

    def diff(self, a: str, b: str = "HEAD") -> str:
        return self.git("diff", "--stat", a, b)
