"""Keeps the agent's work from naming a program that the user's own git runs later, outside the sandbox.

git runs what a repository's settings and hooks name, also on `git status`, and it knows a repository by what lies in it. The
kernel holds these files of a repository that was there before. It cannot do that for one the agent makes, so after every tool
that writes each repository in the work folder is looked at, and what could start a program is taken back. When that look
cannot finish, the task stops. On a Mac a program can outlive its command, so what changed after a check is looked at before the
next tool and at the end of the task."""
from __future__ import annotations

import contextlib
import os
import re
import sys
from collections.abc import Iterator
from pathlib import Path

import git_turns
from config import log
from git_files import ASIDE, NOT_PLAIN, put_back
from git_names import harmless, inside, settings
from git_state import Look
from linux_sandbox import GIT_PROGRAMS
from sandbox import _LOCAL

OWN_FOLDER = b".\n"              # a commondir that says what git does without one
OUTLIVES = not sys.platform.startswith("linux")     # whether a program can go on after its command. The Linux jail ends them all
ROUNDS = 5                       # one file taken back can leave another that led to it. A program still running could go on for ever
STEPS = re.compile(rb"\s*(#.*|(pick|reword|edit|squash|fixup|drop|label|reset|merge|noop|break|update-ref|revert|[presdfltmbu])(\s.*)?)?")
TAKEN_BACK = ("\n[GGFAT took back what this did to {files}: git would run programs named there outside the sandbox. "
              "Your version lies beside it with {aside} in its name. "
              "Work without git hooks, git settings that name a program, and links to another git folder.]")
STOPPED = ("GGFAT could not finish its check of the git files in this folder, so the task stops here. Do not use git in the folder "
           "before you have looked at: {what}")

KILLED = ("GGFAT was ended in the middle of a command in this folder. Since then these files are new or changed, and git runs what "
          "they name: {what}. Look at them before you use git here, and remove what is not yours. Then start the task again.")


class NotChecked(BaseException):
    """The work folder may hold something that git would run. Not an Exception, so that no step on the way carries on after it."""


def _allowed(look: Look, file: Path, known: set[bytes]) -> bool:
    """Whether a file that is new or changed may stay. `known`: what files in the folder said before."""
    text, role = look.files[file][0], look.role[file]
    if text.startswith(NOT_PLAIN):
        return False
    if role == "settings":              # a repository that moved keeps its settings; a program they name in the project is held by itself
        try:
            return text in known or harmless(settings(text, look.work), file.parent, look.work)
        except OSError:
            return False
    if role == "link":
        return Path(look.leads[file]) in look.places
    if role == "commondir":
        return file.parent.parent.name == "worktrees" and text in (b"../..", b"../..\n") and file.parent.parent.parent in look.places
    if role == "gitdir":
        return b"\0" not in text and inside(file.parent / os.fsdecode(text.rstrip(b"\n")), look.work)
    return role == "steps" and all(STEPS.fullmatch(line) for line in text.split(b"\n"))


def _changed(look: Look, before: Look) -> list[Path]:
    """What may not stay."""
    known = {text for text, _ in before.files.values()}
    return [file for file in look.files if look.sign(file) != before.sign(file) and not _allowed(look, file, known)]


def after_a_kill(work: Path, look: Look | None = None) -> str:
    """What to tell the user when GGFAT ended in the middle of a command, so that nothing was checked, else "". What changed
    since may be their own work by now, so it is named and not touched."""
    if (kept := git_turns.never_ended(work)) is None or not work.is_dir():
        return ""
    clear_stand_ins(work)
    marks, look = kept["marks"], look or Look(work)
    now = git_turns.marks(look)
    found = [str(file) for file in look.files if marks.get(key := ascii(str(file))) != now[key] and not _allowed(look, file, set())]
    return KILLED.format(what=_readable(found + look.unchecked)) if found or look.unchecked else ""


def _stand_ins(work: Path) -> list[Path]:
    """Files that are missing from the project's own repository, put there so that the Linux jail can hold them."""
    git, made = work / ".git", []
    if not sys.platform.startswith("linux") or git.is_symlink() or not git.is_dir():
        return made
    for name in GIT_PROGRAMS:
        path = git / name
        with contextlib.suppress(OSError):
            if not os.path.lexists(path):
                path.mkdir() if name == "hooks" else path.write_bytes(_stand_in(name))
                made.append(path)
    return made


def _stand_in(name: str) -> bytes:
    return OWN_FOLDER if name == "commondir" else b""


def _clear(made: list[Path]) -> None:
    for path in made:
        with contextlib.suppress(OSError):
            if path.is_dir():
                path.rmdir()
            elif path.read_bytes() == _stand_in(path.name):
                path.unlink()


def clear_stand_ins(work: Path) -> None:
    """Removes the stand-ins of a GGFAT that was killed."""
    if kept := git_turns.never_ended(work):
        _clear([work / ".git" / name for name in kept["made"] if name in GIT_PROGRAMS])


def _take_back(work: Path, before: Look, undone: list[str], users: frozenset[Path] = frozenset()) -> Look:
    """The folder as it is afterwards. `users`: git folders in which a change is the user's own, and stays."""
    left: list[str] = []
    for _ in range(ROUNDS):
        look = Look(work, frozenset(before.closed))
        if not (changed := [file for file in _changed(look, before) if users.isdisjoint(file.parents)]):
            break
        for file in changed:
            undone.append(str(file.relative_to(work)))
            old = before.files.get(file)
            try:
                put_back(file, None if old and old[0] == look.files[file][0] and file in look.leads else old)     # only its way changed
            except OSError as e:                 # the others are still put back
                left.append(f"{file} ({e.strerror})")
    else:
        left += map(str, changed)
    if left := [what for what in [*left, *look.unchecked] if what not in before.unchecked]:
        raise NotChecked(STOPPED.format(what=_readable(left)))
    return look


def _since_the_last(work: Path, undone: list[str]) -> Look:
    """The folder now, without what came after the last check of this task. The sandbox holds the repositories that were there
    when the task began, so what is new in those is the user's own."""
    last, users = getattr(_LOCAL, "git", (None, frozenset()))
    if last is None or last.work != work:
        last = Look(work)
        users = frozenset(last.places)
    elif OUTLIVES:
        last = _take_back(work, last, undone, users)
    else:
        last = Look(work)
    _LOCAL.git = last, users
    return last


def last_look(work: Path) -> str:
    """At the end of a task: takes back what came after the last check, and says what that was."""
    undone: list[str] = []
    if OUTLIVES and getattr(_LOCAL, "git", None):
        with git_turns.turn(work):
            _since_the_last(work, undone)
    return told(undone).strip()


def _hold(before: Look) -> None:
    """Names the repositories that the macOS sandbox holds during the command: all but those this task made, which are only looked
    at afterwards so that it can go on working in them. The project's own is always held, as on Linux."""
    there, made = before.repositories(), getattr(_LOCAL, "made", set())
    _LOCAL.held = None if there is None else {path for path in there if path not in made or path == before.work / ".git"}


@contextlib.contextmanager
def guarded(work: Path, command: bool = True) -> Iterator[list[str]]:
    """Runs a tool's block. The list then holds the files that were put back or moved aside."""
    undone: list[str] = []
    with git_turns.turn(work):
        clear_stand_ins(work)
        yield from _checked(work, command, undone)


def _checked(work: Path, command: bool, undone: list[str]) -> Iterator[list[str]]:
    before, made = _since_the_last(work, undone), []
    try:
        if told_once := after_a_kill(work, before):
            raise NotChecked(told_once)          # the next task starts from what is there then
        made = _stand_ins(work) if command else []
        git_turns.begin(before, made)
        _hold(before)
        yield undone
    finally:
        _clear(made)
        try:
            after = _take_back(work, before, undone)
            _LOCAL.made = getattr(_LOCAL, "made", set()) | ((after.repositories() or set()) - (before.repositories() or set()))
            _LOCAL.git = after, _LOCAL.git[1]
            if undone:
                log(f"git files taken back in {work}: {_readable(undone)}")     # a tool that failed says nothing of it
        except Exception as e:
            log(f"the check of the git files failed: {type(e).__name__}: {e}")
            raise NotChecked(STOPPED.format(what=_readable([str(work)]))) from e
        finally:
            git_turns.end(work)                  # also when it could not finish: the user reads it now


def _readable(files: list[str]) -> str:
    return ", ".join(f.encode("utf-8", "backslashreplace").decode()[-300:] for f in files[:5])


def told(undone: list[str]) -> str:
    return TAKEN_BACK.format(files=_readable(undone), aside=ASIDE) if undone else ""
