"""Keeps the finished lines of a file the model was still writing when its reply reached the length limit. Writing 4,000 tokens
takes minutes on a small computer, and throwing them away only made the model write the same long file again."""
from __future__ import annotations

import json
import re

FEWEST_LINES = 10
_HALF = re.compile(r'^\s*\{\s*"path"\s*:\s*("(?:[^"\\]|\\.)*")\s*,\s*"content"\s*:\s*"((?:[^"\\]|\\.)*)', re.S)


def finished_lines(arguments: str) -> dict:
    """write_file arguments with every whole line that arrived, {} when there are too few to keep."""
    if not (half := _HALF.match(arguments)):
        return {}
    body = re.sub(r"\\u[0-9a-fA-F]{0,3}$", "", half[2])
    try:
        path, text = json.loads(half[1]), json.loads(f'"{body}"', strict=False)
    except ValueError:
        return {}
    text = text[:text.rfind("\n") + 1]
    if text.count("\n") < FEWEST_LINES or any("\ud800" <= c <= "\udfff" for c in text):
        return {}
    return {"path": path, "content": text}


def told(args: dict) -> str:
    """What the model has to know to go on from there."""
    lines = args["content"].splitlines()
    last = "\n".join(lines[-3:])
    return (f"Your reply reached the length limit in the middle of this file. GGFAT kept its {len(lines)} finished lines in {args['path']}. They end with:\n"
            f"{last}\nGo on right after that line: write_file with the same path, \"append\": true and only the lines that follow. Do not write "
            "the first part again.")
