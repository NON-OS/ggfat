"""Keeps what a model has already read of the agent's conversation while another model has the memory.

A job that calls the big model for a hard step swaps two models that do not fit together. Without this, each would read
the whole conversation again every time it comes back. The engine writes its state to a file before it leaves and loads
it when it returns. The files hold the conversation, so they live in a folder only this user can open, the agent cannot
read them, and they are deleted when the job ends."""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path

from config import HOME, HOST, log
from loopback import open_local

FOLDER = HOME / "parked"
SLOT = 0                      # agent requests always use this one of the server's conversations
TIMEOUT_SECONDS = 60


def folder() -> Path:
    """The folder, made for this user only."""
    FOLDER.mkdir(parents=True, exist_ok=True)
    FOLDER.chmod(0o700)
    return FOLDER


def ask(port: int, action: str, key: str) -> int:
    """How many tokens were saved or restored, 0 when the engine could not."""
    request = urllib.request.Request(f"http://{HOST}:{port}/slots/{SLOT}?action={action}",
                                     data=json.dumps({"filename": key}).encode(), headers={"content-type": "application/json"})
    try:
        with open_local(request, TIMEOUT_SECONDS) as answer:
            told = json.load(answer)
        return int(told.get("n_saved") or told.get("n_restored") or 0)
    except (OSError, ValueError, AttributeError) as e:      # the model then reads the conversation again, as without this
        log(f"{key}: the conversation could not be {action}d ({type(e).__name__})")
        return 0


def save(port: int, key: str) -> None:
    """Saves the agent's conversation in model `key`, which is about to stop."""
    if not ask(port, "save", key):
        (FOLDER / key).unlink(missing_ok=True)


def restore(port: int, key: str) -> None:
    """Gives the conversation back to model `key` when it was saved. The file is used once."""
    file = FOLDER / key
    if file.exists():
        if tokens := ask(port, "restore", key):
            log(f"{key} remembers {tokens} tokens of the conversation")
        file.unlink(missing_ok=True)


def clear(before: float = float("inf")) -> int:
    """Deletes every saved conversation, or those from before a moment, and returns how many. OSError when a file cannot be deleted."""
    old = [file for file in FOLDER.iterdir() if file.lstat().st_mtime < before] if FOLDER.is_dir() else []
    for file in old:
        file.unlink(missing_ok=True)
    return len(old)
