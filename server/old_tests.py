"""Finds lines of tests that stood there before a job and are gone or changed after it.

Such a test says what must stay as it is. On 2 January the 35B broke one with its fix, wrote the new, wrong result into the test, and
all tests passed."""
from __future__ import annotations

import re

A_TEST = re.compile(r"(?:^|/)(?:tests?|__tests__|specs?)/|(?:^|/)test_[^/]*$|[._-](?:test|spec)s?\.\w+$|(?:^|/)[^/]*Tests?\.\w+$")
TELLS_NOTHING = re.compile(r"\W*$|\s*(?:import|from|use|using|#include|package)\b|\s*(?:#|//)")
SWITCHED_OFF = re.compile(r"@(?:\w+\.)*(?:skip\w*|xfail|expectedFailure|Ignore|Disabled)\b|\b(?:pytest\.(?:skip|xfail)|skipTest|SkipTest)\b|"
                          r"\b(?:it|test|describe)\.(?:skip|only|todo|fixme)\b|\bx(?:it|test|describe)\(|#\[ignore|\bt\.Skip(?:Now|f)?\(|"
                          r"^\s*(?:if|while)\s*\(?\s*(?:False|false|0|None|not True)\s*\)?\s*(?::|\{)")
LEAVES = re.compile(r"(\s*)return\b[^(]*$")
MOST_CHARS = 2000


def changed(diff: str) -> dict[str, list[str]]:
    """For each test file in a unified diff that was there before: its old lines that it no longer has anywhere, and the new ones that
    keep a test from running. A line that only moved is still there, and imports, comments and brackets do not say what a test expects."""
    found: dict[str, list[str]] = {}
    for part in re.split(r"^diff --git .*\n", diff, flags=re.M)[1:]:
        head, _, body = part.partition("\n@@")
        named = re.search(r"^--- a/(.+?)\t?$", head, re.M)
        if not named or not A_TEST.search(named[1]):
            continue
        rows = body.split("\n")
        new = {row[1:].strip() for row in rows if row.startswith("+")}
        gone = [row[1:] for row in rows if row.startswith("-") and row[1:].strip() not in new and not TELLS_NOTHING.match(row[1:])]
        gone += [f"(new) {row[1:]}" for row, after in zip(rows, [*rows[1:], ""], strict=True) if row.startswith("+") and _stops(row[1:], after)]
        if gone:
            found[named[1]] = gone
    return found


def _stops(line: str, after: str) -> bool:
    """Whether a new line switches a test off: it says so, or it returns right above an old line of the same block."""
    leaves = LEAVES.match(line)
    return bool(SWITCHED_OFF.search(line) or (leaves and re.match(" " + leaves[1] + r"[^\s})\]]", after)))


def shown(found: dict[str, list[str]]) -> str:
    text = "\n".join("\n".join([f"{name}:", *lines]) for name, lines in found.items())
    return text if len(text) <= MOST_CHARS else text[:MOST_CHARS] + "\n(more were changed)"
