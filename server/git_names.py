"""How git reads names and settings: which settings can start nothing, and which files of the project the others name."""
from __future__ import annotations

import functools
import os
import re
import subprocess
from collections.abc import Iterator
from pathlib import Path

from file_names import fold
from git_files import target
from sandbox import jailed

GIT_SECONDS = 20
MOST_INCLUDES = 20
HARMLESS = re.compile(
    r"core\.(repositoryformatversion|filemode|bare|logallrefupdates|ignorecase|precomposeunicode|symlinks|autocrlf|eol|quotepath)"
    r"|extensions\.(objectformat|refstorage|worktreeconfig)|user\.(name|email)|init\.defaultbranch|pull\.rebase|commit\.gpgsign"
    r"|branch\..*\.(remote|merge|rebase)|remote\..*\.(url|fetch)|submodule\..*\.(url|active)", re.S)
ONLY_READ = re.compile(r"alias\..*|core\.(worktree|attributesfile|excludesfile)|blame\.ignorerevsfile|commit\.template|mailmap\.file", re.S)
RUNS = re.compile(r"[a-z0-9][a-z0-9+.-]*::", re.I)        # an address like ext::<command>. A branch may hold one in place of a remote's name
HOOKS = re.compile(r"(pre|post|p4|prepare|commit|applypatch|update|push|proc|reference|sendemail|fsmonitor)[a-z-]*")

Settings = tuple[tuple[str, str], ...]


@functools.lru_cache(maxsize=256)
def settings(text: bytes, work: Path) -> Settings | None:
    """What git itself reads in this text. None when git does not understand it."""
    ask = ["git", "config", "--file", "-", "--no-includes", "--list", "-z"]
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"}
    try:
        said = subprocess.run(jailed(ask, "off", work), cwd=work, env=env, input=text, capture_output=True, timeout=GIT_SECONDS, check=True)
    except subprocess.CalledProcessError:
        return None
    except subprocess.TimeoutExpired as e:
        raise OSError("git took too long to read its settings") from e
    return _pairs(said.stdout)


def _pairs(said: bytes) -> Settings:
    lines = (os.fsdecode(line).partition("\n") for line in said.split(b"\0") if line)
    return tuple((key, value) for key, _, value in lines)


def everywhere() -> Settings:
    """The settings the user has for all repositories. Read at the top of the disk, so that no project adds its own."""
    try:
        said = subprocess.run(["git", "config", "--includes", "--list", "-z"], cwd="/", capture_output=True, timeout=GIT_SECONDS, check=True)
    except subprocess.CalledProcessError:
        return ()                               # a git that cannot read them runs nothing either
    except subprocess.TimeoutExpired as e:
        raise OSError("git took too long to read its settings") from e
    return _pairs(said.stdout)


def harmless(found: Settings | None, git: Path, work: Path) -> bool:
    """Whether none of the settings can name a program. Files of a repository may lie elsewhere only inside the work folder."""
    def one(key: str, value: str) -> bool:
        return (bool(HARMLESS.fullmatch(key)) and not RUNS.match(value)) or (key == "core.worktree" and inside(git / value, work))
    return found is not None and all(one(*pair) for pair in found)


def inside(path: Path, work: Path) -> bool:
    return Path(os.path.realpath(path)).is_relative_to(work)


def named(found: Settings, tops: set[Path]) -> Iterator[Path]:
    """Files and folders that git would run or hand to a program, looked for from each of `tops` as git does."""
    for key, value in found:
        if key.startswith("include") or HARMLESS.fullmatch(key) or ONLY_READ.fullmatch(key):
            continue
        if key == "core.hookspath":
            places = [Path(os.path.expanduser(value))]
            places += [p.parent for p in places if p.name == "_"]       # husky: what lies in _ starts what lies beside it
            yield from (Path(entry) for p in places for top in tops for entry in _hooks_in(top / p))
            continue
        words = re.split(r"[\s'\"`;&|()<>=$!]+", value)
        for word in words if "/" in words[0] else words[1:]:             # a first word without / is looked for among the programs
            yield from (top / word for top in tops if word and (top / word).is_file())


def _hooks_in(folder: Path) -> list[str]:
    try:
        return [entry.path for entry in os.scandir(folder) if HOOKS.fullmatch(fold(entry.name))]
    except (FileNotFoundError, NotADirectoryError):
        return []


def included(found: Settings, beside: Path) -> Iterator[Path]:
    for key, value in found:
        if key.startswith("include") and key.endswith(".path"):
            yield beside / os.path.expanduser(value)


def around(work: Path) -> tuple[list[Path], Path | None]:
    """The settings of the user's repository that the work folder is a part or a worktree of, and its top."""
    for top in (work, *work.parents):
        git = top / ".git"
        if not git.exists():
            continue
        if git.is_file():
            git = top / (target(git.read_bytes()) or ".git")
        shared = git / "commondir"
        common = git / shared.read_text().strip() if shared.is_file() else git
        return [f for f in (common / "config", git / "config.worktree") if f.is_file() and not inside(f, work)], top
    return [], None
