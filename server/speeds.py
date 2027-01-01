"""How fast each model really ran on this computer. The numbers in models.json are from a 24 GB M5 and mean little on another machine."""
from __future__ import annotations

import json
import sys
import threading

import safe_write
from config import HOME, log

FILE = HOME / "speeds.json"
WAIT_SECONDS = 90          # a page is cut to what the model reads in about this long
CHARS_PER_TOKEN = 4
MOST_CHARS, FEWEST_CHARS = 12_000, 2_500
GUESS = 500.0 if sys.platform == "darwin" else 15.0        # tok/s of reading until a first answer has measured it
_lock = threading.Lock()


def seen() -> dict[str, dict]:
    """{model: {"write": tok/s, "read": tok/s}}, only what was measured."""
    try:
        found = json.loads(FILE.read_text())
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def note(key: str, timings: dict) -> None:
    """Keeps the speeds of an answer. Very short ones say nothing."""
    new = {}
    if (timings.get("predicted_n") or 0) >= 20 and timings.get("predicted_per_second"):
        new["write"] = round(timings["predicted_per_second"], 1)
    if (timings.get("prompt_n") or 0) >= 30 and timings.get("prompt_per_second"):
        new["read"] = round(timings["prompt_per_second"], 1)
    if not new:
        return
    with _lock:
        now = seen()
        try:
            safe_write.write(FILE, json.dumps({**now, key: {**now.get(key, {}), **new}}, indent=1))
        except OSError as e:
            log(f"the speed of {key} could not be kept: {type(e).__name__}")


def onto(made: dict) -> dict:
    """What setup planned, with the speeds measured here in place of the estimates. Not done in the setup itself: that runs on the
    Python of the system, before there is anything to measure."""
    ran = seen()
    for row in made["chosen"] + made["also_fits"]:
        if write := ran.get(row["id"], {}).get("write"):
            row["tok_s"], row["tok_s_measured"] = write, True
    return made


def page_chars(key: str, pages: int = 1) -> int:
    """How much of each web page to read, so that a slow computer answers in minutes."""
    read = seen().get(key, {}).get("read") or GUESS
    return max(FEWEST_CHARS, min(MOST_CHARS, int(read * WAIT_SECONDS * CHARS_PER_TOKEN / max(1, pages))))
