"""The lines of the macOS sandbox that keep an agent's command from changing what git runs."""
from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path

NAMES = ("hooks", "config", "commondir", "info/attributes", "objects/info/alternates")
ANY_CASE = "|".join("".join(f"[{c}{c.upper()}]" for c in name) for name in NAMES)      # a Mac opens .git/Hooks as hooks
MOST_HELD = 100                  # the kernel reads the rules again for every command


def quoted(path: Path | str) -> str:
    return '"' + str(path).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _pattern(path: Path) -> str:
    """The path for a rule's regex. What could mean something there stands for any text without a /: it then holds more, never less."""
    return re.sub(r"[^A-Za-z0-9_/-]+", "[^/]*", str(path))


def rules(work: Path, held: Iterable[Path] | None) -> str:
    """`held`: the git folders, and the .git files that lead to one, that were there before the command. None when nobody has
    looked: then no .git may get hooks or settings, which also means that no repository can be made."""
    held = None if held is None else sorted(held)
    if held is None or len(held) > MOST_HELD:
        return (f"(deny file-write* (require-all (subpath {quoted(work)}) (regex #\"/\\.[gG][iI][tT]/(.*/)?({ANY_CASE})\")))\n"
                f"(deny file-write-unlink (require-all (subpath {quoted(work)}) (regex #\"/\\.[gG][iI][tT]$\")))\n")
    lines = [f"(deny file-write* (regex #\"^{_pattern(git)}/({ANY_CASE})\"))\n" for git in held]
    lines += [f"(deny file-write* (literal {quoted(git)}))\n" for git in held if git.is_file()]       # it says where the repository is
    # a rule knows a file by its path. Were a folder above it renamed, the files in it would have a path no rule names
    fixed = {folder for git in held for folder in (git, *git.parents) if folder != work and folder.is_relative_to(work)}
    return "".join(lines + [f"(deny file-write-unlink (literal {quoted(folder)}))\n" for folder in sorted(fixed)])
