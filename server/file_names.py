"""One spelling for every name that opens the same file."""
from __future__ import annotations

import unicodedata

UNSEEN = dict.fromkeys([*range(0x200C, 0x2010), *range(0x202A, 0x202F), *range(0x206A, 0x2070), 0xFEFF])   # a Mac disk skips these


def fold(name: str) -> str:
    """One spelling for all the names that a Mac opens as the same file."""
    if name.isascii():
        return name.lower()
    return unicodedata.normalize("NFD", unicodedata.normalize("NFD", name).casefold()).translate(UNSEEN)
