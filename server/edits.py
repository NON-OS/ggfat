"""Making a local model's edits land: tolerate wrong indentation, and catch a broken file the moment it is written."""
from __future__ import annotations

import ast
import difflib
import json
import re
import textwrap
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:      # Python 3.10 cannot read TOML, so there a broken .toml goes unnoticed
    tomllib = None


MAX_LINES_COMPARED = 20_000
MAX_LINES_WANTED = 60
MIN_LIKENESS = 0.6            # below this the "closest" line is a different line


def _indent(line: str) -> str:
    return line[: len(line) - len(line.lstrip(" \t"))]


def indent_match(text: str, old: str, new: str) -> tuple[str, int] | None:
    """The edit applied where `old` fits exactly one place apart from a constant indentation and trailing spaces.
    Returns (new text, line number), or None when there is no such place, or more than one."""
    want = old.strip("\n").split("\n")
    if not any(w.strip() for w in want):
        return None
    have = text.split("\n")
    first = next(i for i, w in enumerate(want) if w.strip())
    base = _indent(want[first])
    hits = []
    for i in range(len(have) - len(want) + 1):
        there = _indent(have[i + first])
        for w, h in zip(want, have[i:i + len(want)], strict=True):
            if not w.strip():
                if h.strip():
                    break
            elif not w.startswith(base) or (there + w[len(base):]).rstrip() != h.rstrip():
                break
        else:
            hits.append((i, there))
    if len(hits) != 1:
        return None
    at, there = hits[0]
    out = []
    for line in new.strip("\n").split("\n") if new.strip("\n") else []:
        if not line.strip():
            out.append("")
        elif line.startswith(base):
            out.append(there + line[len(base):])
        else:
            return None                 # the new text leaves the block it replaces: do not guess
    return "\n".join([*have[:at], *out, *have[at + len(want):]]), at + 1


def already_added(text: str, old: str, new: str) -> bool:
    """Whether the lines `new` puts around `old` stand there already. Such an edit fits as often as it is sent, and adds them once more
    each time. Brackets alone do not count: one more of them can be what is missing."""
    extra = new.replace(old, "", 1)
    if not old.strip() or old not in new or "\n" not in extra or not re.search(r"\w", extra):
        return False
    if old in text:                 # it fits as it is, so only this place counts, not the same lines at another depth
        return new in text
    if not indent_match(text, old, old):        # no place for it, or more than one: then it is not this edit that was made before
        return False
    want = _flat(new.strip("\n").split("\n"))
    have = text.split("\n")
    return any(have[i].strip() == want[0].strip() and _flat(have[i:i + len(want)]) == want for i in range(len(have) - len(want) + 1))


def _flat(lines: list[str]) -> list[str]:
    """The lines without the indentation they share, and without trailing spaces."""
    return [line.rstrip() for line in textwrap.dedent("\n".join(lines)).split("\n")]


def closest(text: str, old: str) -> str:
    """The lines of the file most like `old`, exactly as they are, for the next try. "" when nothing comes close."""
    want, have = old.strip("\n").split("\n"), text.split("\n")
    if len(have) > MAX_LINES_COMPARED or len(want) > MAX_LINES_WANTED:
        return ""
    lead = max(want, key=lambda w: len(w.strip()))              # its longest line says most about where it belongs
    at = want.index(lead)
    near = difflib.SequenceMatcher(b=lead.strip(), autojunk=False)
    best, where = MIN_LIKENESS, -1
    for i, line in enumerate(have):
        near.set_seq1(line.strip())
        if near.real_quick_ratio() > best and near.quick_ratio() > best and (r := near.ratio()) > best:
            best, where = r, i
    if where < 0:
        return ""
    start = max(0, where - at)
    return "\n".join(have[start:start + len(want)])


def syntax_note(path: Path, text: str) -> str:
    """"" when the file parses or is of a kind not checked here, else a line telling the model what it just broke."""
    try:
        if path.suffix == ".py":
            ast.parse(text)
        elif path.suffix == ".json":
            json.loads(text)
        elif path.suffix == ".toml" and tomllib:
            tomllib.loads(text)
    except SyntaxError as e:
        return f"\nWARNING: the file no longer parses: {e.msg}, line {e.lineno}. Fix this before anything else."
    except (ValueError, RecursionError, MemoryError) as e:
        return f"\nWARNING: the file no longer parses: {e or type(e).__name__}. Fix this before anything else."
    return ""
