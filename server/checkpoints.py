"""Undo for the agent: a private git history of each work folder, kept outside it."""
from __future__ import annotations

import hashlib
import os
import subprocess
from pathlib import Path

from config import HOME
from sandbox import jailed
from tools import SKIP_DIRS

GIT_TIMEOUT_SECONDS = 120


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
        p = subprocess.run(jailed(command, "off", self.folder, history=self.git_dir), env=env, cwd=self.folder,
                           capture_output=True, text=True, timeout=GIT_TIMEOUT_SECONDS)
        if p.returncode != 0 and a[0] not in ("diff",):
            raise RuntimeError(p.stderr.strip()[:300])
        return p.stdout

    def snap(self, label: str) -> str:
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", label)
        return self.git("rev-parse", "HEAD").strip()

    def restore(self, commit: str) -> None:
        self.snap("before undo")
        self.git("reset", "-q", "--hard", commit)

    def diff(self, a: str, b: str = "HEAD") -> str:
        return self.git("diff", "--stat", a, b)
