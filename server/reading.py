"""Gets a model to read files together. Each file read alone is one more step, and each step a whole request to the model:
on 2 January 2027 the 35B took 40 steps and six minutes to read a repository that way."""
from __future__ import annotations

import re
from pathlib import Path

import review_check

ALONE = 3                     # files read one by one before it is told, and again after as many
MOST_NAMED = 8
_PLAIN = re.compile(r"[\w./+-]+")          # names come from a repository that somebody else wrote
TOGETHER = ("You read {n} files one by one. Read the next ones together, in one step: read_files with "
            "{{\"paths\": [\"a\", \"b\"]}}.{names} Leave out what the task does not need.")


def told(job: dict, root: Path) -> str:
    """What to tell a model that has just read one more file by itself. "" when there is nothing to say."""
    alone = 0
    for step in reversed(job["trace"]):
        if step["tool"] != "read_file":
            break
        alone += 1
    if not alone or alone % ALONE:
        return ""
    here = str(Path(str(job["trace"][-1]["args"].get("path", ""))).parent)
    left = [name for row in review_check.not_read(job, root) if (name := row.split(" (")[0]) and _PLAIN.fullmatch(name)]
    left.sort(key=lambda name: str(Path(name).parent) != here)          # the folder it is in comes first
    if len(left) < 2:
        return ""
    return TOGETHER.format(n=alone, names=f" Not read yet, among others: {', '.join(left[:MOST_NAMED])}.")
