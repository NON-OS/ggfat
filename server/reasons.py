"""What went wrong, in words that say what to do."""
from __future__ import annotations

import re
import signal

FULL = ("No space left on device", "Disk quota exceeded", "Disc quota exceeded")      # the last is how a Mac spells it
DISK_FULL = "the disk is full, so this could not be saved. Make some room and try again. What was saved before is still there"


def why(error: BaseException) -> str:
    """The text of an error for the user. A full disk shows in many ways, also in what git says."""
    text = str(error)
    return DISK_FULL if any(sign in text for sign in FULL) else text


def start_failed(key: str, code: int, said: str) -> str:
    """Why a model ended before it was ready, from what the engine wrote in its log on the way."""
    if "error loading model" in said:
        return (f"the file of {key} cannot be read: it is damaged, or its download never finished. Run scripts/setup.sh again. "
                "It checks the file and gets what is missing")
    if re.search(r"error: (?:invalid|unknown) argument", said):
        return f"the engine on this computer is older than GGFAT and does not know a setting of {key}. Run scripts/install.sh again"
    if code == -signal.SIGKILL or re.search(r"out of memory|failed to allocate|unable to allocate", said, re.I):
        return f"there was not enough free memory for {key}. Close other heavy apps, then ask again"
    return f"{key} ended with code {code} before it was ready. The reason is at the end of backend.log"
