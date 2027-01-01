"""Undo for the agent: a private git history of each work folder, kept outside it."""
from __future__ import annotations

import hashlib
import os
import contextlib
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
                   "-c", "user.email=agent@localhost", "-c", "commit.gpgsign=false", "-c", "core.fsmonitor=false", *a]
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
        self.git("add", "-A", "--ignore-errors")
        if file is not None and file.is_file():
            with contextlib.suppress(RuntimeError):
                self.git("add", "-f", "--", str(file))
        self.git("commit", "-q", "--allow-empty", "-m", label)
        return self.git("rev-parse", "HEAD").strip()

    def restore(self, commit: str) -> None:
        with contextlib.suppress(RuntimeError):         # going back must work also when the present state cannot be kept
            self.snap("before undo")
        self.git("reset", "-q", "--hard", commit)

    def lines(self, a: str) -> str:
        """Every changed line since `a`, as a unified diff of the files as they are now."""
        self.snap("before the review")
        return self.git("diff", "--no-color", "--no-ext-diff", "--unified=4", a, "HEAD")

    def diff(self, a: str, b: str = "HEAD") -> str:
        return self.git("diff", "--stat", a, b)
