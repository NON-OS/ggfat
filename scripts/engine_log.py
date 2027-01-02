"""What the engine read and wrote, from its own log."""
from __future__ import annotations

import re
from pathlib import Path

_READ = re.compile(r"id\s+(\d+) \| task \d+ \| prompt eval time =\s+[\d.]+ ms /\s+(\d+)")
_WROTE = re.compile(r" eval time =\s+[\d.]+ ms /\s+(\d+)")
_HELD = re.compile(r"stop processing: n_tokens = (\d+)")


def tokens(log: str) -> dict[str, int]:
    """Tokens read, read again and written in all answers of a log. Read again is what an answer read beyond the text that had
    come to its conversation since the last one: the engine had held it, or the conversation was changed before its end."""
    read = again = written = now_read = now_wrote = 0
    slot, held = "", {}
    for line in log.splitlines():
        if m := _READ.search(line):
            slot, now_read, now_wrote = m[1], int(m[2]), 0
        elif slot and (m := _WROTE.search(line)):
            now_wrote = int(m[1])
        elif slot and (m := _HELD.search(line)):
            new = int(m[1]) - now_wrote - held.get(slot, 0)
            again += max(0, now_read - max(0, new)) if slot in held else 0
            read, written, held[slot], slot = read + now_read, written + now_wrote, int(m[1]), ""
    return {"read": read, "read_again": again, "written": written}


def size(file: Path) -> int:
    return file.stat().st_size if file.exists() else 0


def since(file: Path, place: int) -> dict[str, int]:
    """The same for what was written to the log after `place`. Nothing when no engine ever started."""
    if not file.exists():
        return tokens("")
    with open(file, "rb") as log:
        log.seek(place)
        return tokens(log.read().decode("utf-8", "replace"))
