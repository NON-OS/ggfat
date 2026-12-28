"""The agent's text search. It says what it did not show, and tells a missing file from one without a match."""
from __future__ import annotations

import difflib
import os
import subprocess
from collections import Counter
from pathlib import Path

KEY_FILES = ["--exclude=*.[kK][eE][yY]", "--exclude=*.[pP][eE][mM]", "--exclude=*.[sS][eE][eE][dD]"]
SKIP_DIRS = {".git", "Library", "target", "node_modules", "__pycache__", ".venv", "venv", "build", "dist", ".cache"}
IN_ONE_FILE = 80            # lines shown when one file is searched
IN_EACH_FILE = 8            # and of each file when a folder is searched
COUNTED = 400               # no file is read past this many matches
LINE = 300                  # characters of a line, so one minified file does not fill the answer
ANSWER = 20_000


def missing(base: Path, where: Path) -> str:
    """Says that a path does not exist, with the real names that come closest."""
    folder = where.parent
    while not folder.is_dir() and folder != base:
        folder = folder.parent
    names = {p.name: p for p in sorted(folder.iterdir()) if p.name not in SKIP_DIRS} if folder.is_dir() else {}
    near = difflib.get_close_matches(where.name, names, n=8, cutoff=0.5) or list(names)[:12]
    there = ", ".join(str(names[n].relative_to(base)) for n in near) or "nothing"
    return (f"there is no {where.relative_to(base)}. Do not guess file names. In {folder.relative_to(base)}/ there is: {there}. "
            "Leave path empty to search the whole project")


def search(base: Path, where: Path, pattern: str) -> str:
    """`base` and `where` are real paths. ValueError when the path is missing or the pattern is not valid."""
    if not where.exists():
        raise ValueError(missing(base, where))
    # -r without -R/-S: BSD grep does not follow symlinks below the start path
    p = subprocess.run(["grep", "-rnIH", "-E", f"--max-count={COUNTED if where.is_file() else IN_EACH_FILE * 5}",
                        *[f"--exclude-dir={d}" for d in SKIP_DIRS], *KEY_FILES, "-e", pattern, str(where)],
                       cwd=base, capture_output=True, text=True, errors="replace", timeout=30)
    if p.returncode > 1 and not p.stdout:
        raise ValueError(f"the search did not run: {p.stderr.strip()[:300]}")
    lines = [line[:LINE] for line in p.stdout.replace(str(base) + os.sep, "").splitlines()]
    if not lines:
        return "(no matches)"
    if where.is_file():
        if len(lines) <= IN_ONE_FILE:
            return "\n".join(lines)[:ANSWER]
        hidden = [int(line.split(":", 2)[1]) for line in lines[IN_ONE_FILE:]]
        return ("\n".join(lines[:IN_ONE_FILE])[:ANSWER] + f"\n[{len(hidden)}{' or more' if len(lines) >= COUNTED else ''} further "
                f"matches not shown, from line {hidden[0]} on. Use a narrower pattern]")
    shown, seen = {}, Counter()
    for line in lines:
        name = line.split(":", 1)[0]
        seen[name] += 1
        if seen[name] <= IN_EACH_FILE:
            shown.setdefault(name, []).append(line)
    more = [f"{name} ({n - IN_EACH_FILE} {'or ' if n >= IN_EACH_FILE * 5 else ''}more)" for name, n in seen.most_common(6) if n > IN_EACH_FILE]
    note = f"\n[not all matches are shown. To see the rest, search one file alone: {', '.join(more)}]" if more else ""
    best_first = [line for name, _ in seen.most_common() for line in shown[name]]
    return "\n".join(best_first)[:ANSWER] + note
