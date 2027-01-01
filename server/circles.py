"""Tells the same result from a new one. Times, temp names, addresses and process numbers differ in every run, also when nothing
changed: on 1 January the 35B ran one failing script eleven times, and each time the temp folder in the error had a new name."""
from __future__ import annotations

import re

_VARIES = re.compile(
    r"\b\d+(?:\.\d+)? ?(?:m|µ|u|n)?s\b"                                   # how long it took
    r"|\b\d{4}-\d\d-\d\d[T ]\d\d:\d\d(?::\d\d(?:[.,]\d+)?)?Z?|\b\d\d:\d\d:\d\d(?:[.,]\d+)?\b"
    r"|\b0x[0-9a-fA-F]{4,}\b"
    r"|(?<=/tmp[._-])\w+|(?<=/tmp)[a-z0-9_]{6,}|(?<=/tmp\.)\w+|(?<=/T/)\w+"  # what mktemp and tempfile add
    r"|\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
    r"|(?i:\b(?:pid|process|thread|port)[ =:]+\d+)")
_EXIT = re.compile(r"^exit -?[1-9]")


def lasting(result: str) -> str:
    """A result without the parts that are new in every run."""
    return _VARIES.sub("", result)


def last_error(result: str) -> str:
    """The last line of a command that failed, "" when it did not."""
    if not _EXIT.match(result):
        return ""
    lines = [line.strip() for line in result.splitlines() if line.strip()]
    return lines[-1][:300] if len(lines) > 1 else ""
