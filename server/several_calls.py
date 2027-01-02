"""What becomes of several tool calls in one reply. GGFAT carries out one call a step, so that each is checked, shown and undone alone."""
from __future__ import annotations

import json


def as_one(calls: list[dict]) -> tuple[dict, list[str]]:
    """The call to carry out, and the names of the ones left out. Several files to read are one call of read_files."""
    first = calls[0]
    paths = [_only_path(call) for call in calls]
    if len(calls) > 1 and all(paths):
        return {**first, "name": "read_files", "arguments": json.dumps({"paths": list(dict.fromkeys(paths))}, ensure_ascii=False)}, []
    return first, [call["name"] for call in calls[1:] if (call["name"], call["arguments"]) != (first["name"], first["arguments"])]


def _only_path(call: dict) -> str:
    """The file of a read_file call that asks for nothing else, such as some of its lines."""
    try:
        args = json.loads(call["arguments"] or "{}")
    except ValueError:
        return ""
    return args["path"] if call["name"] == "read_file" and isinstance(args, dict) and list(args) == ["path"] and isinstance(args["path"], str) else ""
