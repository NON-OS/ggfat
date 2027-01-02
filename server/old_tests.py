"""Finds lines of tests that stood there before a job and are gone or changed after it.

Such a test says what must stay as it is. On 2 January the 35B broke one with its fix, wrote the new, wrong result into the test, and
all tests passed."""
from __future__ import annotations

import re

A_TEST = re.compile(r"(?:^|/)(?:tests?|__tests__|specs?)/|(?:^|/)test_[^/]*$|[._-](?:test|spec)s?\.\w+$|(?:^|/)[^/]*Tests?\.\w+$")
TELLS_NOTHING = re.compile(r"\W*$|\s*(?:import|from|use|using|#include|package)\b|\s*(?:#|//)")
MOST_CHARS = 2000


def changed(diff: str) -> dict[str, list[str]]:
    """For each test file in a unified diff: its old lines that it no longer has anywhere. A line that only moved is still there, and
    imports, comments and brackets alone do not say what a test expects."""
    found: dict[str, list[str]] = {}
    for part in re.split(r"^diff --git .*\n", diff, flags=re.M)[1:]:
        head, _, body = part.partition("\n@@")
        named = re.search(r"^--- a/(.+?)\t?$", head, re.M)
        if not named or not A_TEST.search(named[1]):
            continue
        rows = body.split("\n")
        new = {row[1:].strip() for row in rows if row.startswith("+")}
        gone = [row[1:] for row in rows if row.startswith("-") and row[1:].strip() not in new and not TELLS_NOTHING.match(row[1:])]
        if gone:
            found[named[1]] = gone
    return found


def shown(found: dict[str, list[str]]) -> str:
    text = "\n".join("\n".join([f"{name}:", *lines]) for name, lines in found.items())
    return text if len(text) <= MOST_CHARS else text[:MOST_CHARS] + "\n(more were changed)"
