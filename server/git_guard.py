"""Keeps the agent's commands from naming a program that the user's own git runs later, outside the sandbox.

git runs what a repository's settings and hooks name, also on `git status`, and it goes into repositories inside the one it
was started in. The kernel holds these files of a repository that was there before. It cannot do that for one a command makes,
so after each command every repository in the work folder is looked at, and what could start a program is taken back."""
from __future__ import annotations

import contextlib
import os
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

from config import log
from git_state import NOT_PLAIN, State, git_folders, put_back, state
from linux_sandbox import GIT_PROGRAMS
from sandbox import jailed

SETTINGS = ("config", "config.worktree")
OWN_FOLDER = b".\n"              # a commondir that says what git does without one
GIT_SECONDS = 20
HARMLESS = re.compile(
    r"core\.(repositoryformatversion|filemode|bare|logallrefupdates|ignorecase|precomposeunicode|symlinks|autocrlf|eol|quotepath)"
    r"|extensions\.(objectformat|refstorage|worktreeconfig)|user\.(name|email)|init\.defaultbranch|pull\.rebase|commit\.gpgsign"
    r"|branch\..*\.(remote|merge|rebase)|remote\..*\.(url|fetch)|submodule\..*\.(url|active)", re.S)
TAKEN_BACK = ("\n[GGFAT took back what this command did to {files}: git would run programs named there outside the sandbox. "
              "Work without git hooks, git settings that name a program, and links to another git folder.]")


def _only_harmless(work: Path, file: Path) -> bool:
    """Whether git itself reads only settings in this file that cannot name a program."""
    ask = ["git", "config", "--file", str(file), "--no-includes", "--list", "--name-only", "-z"]
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"}
    try:
        said = subprocess.run(jailed(ask, "off", work), cwd=work, env=env, capture_output=True, text=True, timeout=GIT_SECONDS, check=True)
    except (OSError, ValueError, subprocess.SubprocessError):
        return False
    return all(HARMLESS.fullmatch(name) for name in said.stdout.split("\0") if name)


def _allowed(work: Path, file: Path, said: bytes, before: State, places: set[Path]) -> bool:
    """Whether a file that is new or changed may stay."""
    if said.startswith(NOT_PLAIN):
        return False
    if file.name.lower() in SETTINGS:
        return said in before.values() or _only_harmless(work, file)      # a repository that moved keeps its settings
    if file.name.lower() == ".git":
        target = said.removeprefix(b"gitdir:").strip().decode("utf-8", "replace")
        return Path(os.path.realpath(file.parent / target)) in places
    return file.name.lower() == "commondir" and file.parent.parent.name == "worktrees" and said.strip() == b"../.."


def _stand_ins(work: Path) -> list[Path]:
    """Files that are missing from the project's own repository, put there so that the Linux jail can hold them."""
    git, made = work / ".git", []
    if not sys.platform.startswith("linux") or git.is_symlink() or not git.is_dir():
        return made
    for name in GIT_PROGRAMS:
        path = git / name
        with contextlib.suppress(OSError):
            if name == "commondir" and path.is_file() and path.read_bytes() == OWN_FOLDER:
                made.append(path)                # left by a GGFAT that was killed
            elif not os.path.lexists(path):
                path.mkdir() if name == "hooks" else path.write_bytes(OWN_FOLDER if name == "commondir" else b"")
                made.append(path)
    return made


@contextlib.contextmanager
def guarded(work: Path) -> Iterator[list[str]]:
    """Runs a command's block. The list then holds the files that were put back or taken out."""
    before, undone, made = state(work), [], _stand_ins(work)
    for path in made:
        before.pop(path, None)
    try:
        yield undone
    finally:
        for path in made:
            with contextlib.suppress(OSError):
                path.rmdir() if path.is_dir() else path.unlink()
        places = {Path(os.path.realpath(p)) for p in git_folders(work) if p.is_dir() and not p.is_symlink()}
        for file, said in state(work).items():
            if before.get(file) != said and not _allowed(work, file, said, before, places):
                undone.append(str(file.relative_to(work)))
                try:
                    put_back(file, before.get(file))
                except OSError as e:             # the others are still put back
                    log(f"{file} names a program git would run, and it cannot be taken back: {e.strerror}")


def told(undone: list[str]) -> str:
    return TAKEN_BACK.format(files=", ".join(undone[:5])) if undone else ""
