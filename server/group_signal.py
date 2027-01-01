"""Signals for a program and its children that may have ended a moment ago."""
from __future__ import annotations

import os


def send(group: int, *signals: int) -> bool:
    """Sends each signal to a process group that GGFAT started. False when nobody is left in it to hear one.

    A group whose last process has ended, and was not asked about yet, still has its number. Linux takes the signal, macOS answers
    that it is not permitted. Every process in the group belongs to this user, so that answer can only mean the dead."""
    for number in signals:
        try:
            os.killpg(group, number)
        except (ProcessLookupError, PermissionError):
            return False
    return True
