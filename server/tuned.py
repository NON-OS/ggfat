"""The way of drafting that was fastest on this computer, measured by `ggfat speed` and switched on with `--use`.

It replaces only the drafting part of a model's settings, and only while the helper model it needs is still there."""
from __future__ import annotations

import json
from pathlib import Path

from config import HOME, log

FILE = HOME / "tuned.json"


def without_drafting(command: list[str]) -> list[str]:
    out, skip = [], False
    for part in command:
        if skip:
            skip = False
        elif part in ("-md", "--model-draft") or part.startswith("--spec-"):
            skip = True
        else:
            out.append(part)
    return out


def _all() -> dict:
    try:
        return json.loads(FILE.read_text())
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        log(f"tuned.json is not readable, so the normal settings are used: {type(e).__name__}")
        return {}


def drafting(key: str) -> list[str] | None:
    """The measured drafting arguments for a model, or None to use its normal ones."""
    args = (_all().get(key) or {}).get("args")
    if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
        return None
    if "-md" in args[:-1] and not Path(args[args.index("-md") + 1]).is_file():
        return None
    return args


def keep(key: str, args: list[str], tok_s: float, was: float) -> None:
    FILE.write_text(json.dumps({**_all(), key: {"args": args, "tok_s": round(tok_s, 1), "was": round(was, 1)}}, indent=1))


def reset() -> None:
    FILE.unlink(missing_ok=True)
