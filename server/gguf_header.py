"""Reads the header of a GGUF model file: its settings, and the name, shape and size of every tensor.

The file is untrusted. Every length is checked before it is used, and a bad header ends in ValueError."""
from __future__ import annotations

import struct
from collections.abc import Callable

Reader = Callable[[int, int], bytes]      # (offset, length in bytes) -> bytes, fewer at the end of the file

FIRST_READ_BYTES = 1 << 20
MAX_HEADER_BYTES = 256 << 20
MAX_ARRAY_ITEMS = 50_000_000
MAX_ENTRIES = 1_000_000                   # settings, and tensors
MAX_DIMENSIONS = 8
MAX_ARRAY_DEPTH = 4
KEEP_ARRAY_ITEMS = 4096                   # longer arrays are vocabularies: skipped, not returned
MAX_ALIGNMENT_BYTES = 1 << 20
DEFAULT_ALIGNMENT_BYTES = 32

# GGUF value type -> struct format
SCALARS = {0: "B", 1: "b", 2: "H", 3: "h", 4: "I", 5: "i", 6: "f", 7: "?", 10: "Q", 11: "q", 12: "d"}
STRING, ARRAY = 8, 9


class NeedMore(Exception):
    """The header is longer than the bytes read so far."""


class _Cursor:
    def __init__(self, data: bytes) -> None:
        self.data, self.position = data, 0

    def take(self, count: int) -> bytes:
        end = self.position + count
        if end > MAX_HEADER_BYTES:
            raise ValueError("the GGUF header claims an impossible size")
        if end > len(self.data):
            raise NeedMore
        piece = self.data[self.position:end]
        self.position = end
        return piece

    def number(self, code: str):
        return struct.unpack("<" + code, self.take(struct.calcsize("<" + code)))[0]

    def string(self) -> str:
        return self.take(self.number("Q")).decode("utf-8", "replace")

    def value(self, kind: int, depth: int = 0):
        if kind in SCALARS:
            return self.number(SCALARS[kind])
        if kind == STRING:
            return self.string()
        if kind == ARRAY and depth < MAX_ARRAY_DEPTH:
            return self.array(depth)
        raise ValueError(f"unknown GGUF value type {kind}")

    def array(self, depth: int) -> list | None:
        kind, count = self.number("I"), self.number("Q")
        if count > MAX_ARRAY_ITEMS:
            raise ValueError("the GGUF header claims an impossible array")
        if kind in SCALARS:
            raw = self.take(count * struct.calcsize(SCALARS[kind]))
            return list(struct.unpack(f"<{count}{SCALARS[kind]}", raw)) if count <= KEEP_ARRAY_ITEMS else None
        items = [self.value(kind, depth + 1) for _ in range(count)]
        return items if count <= KEEP_ARRAY_ITEMS else None


def _tensor(cursor: _Cursor) -> dict:
    name, dimensions = cursor.string(), cursor.number("I")
    if dimensions > MAX_DIMENSIONS:
        raise ValueError("the GGUF header claims an impossible tensor")
    shape = [cursor.number("Q") for _ in range(dimensions)]
    return {"name": name, "shape": shape, "type": cursor.number("I"), "offset": cursor.number("Q")}


def parse_header(data: bytes, file_size: int) -> tuple[dict, list[dict]]:
    """(settings, tensors with name, shape, type, offset, bytes). NeedMore when data stops inside the header."""
    cursor = _Cursor(data)
    if cursor.take(4) != b"GGUF":
        raise ValueError("not a GGUF file")
    if cursor.number("I") not in (2, 3):
        raise ValueError("unsupported GGUF version")
    tensor_count, setting_count = cursor.number("Q"), cursor.number("Q")
    if max(tensor_count, setting_count) > MAX_ENTRIES:
        raise ValueError("the GGUF header claims an impossible number of entries")
    settings = {}
    for _ in range(setting_count):
        key = cursor.string()
        settings[key] = cursor.value(cursor.number("I"))
    tensors = [_tensor(cursor) for _ in range(tensor_count)]
    align = settings.get("general.alignment", DEFAULT_ALIGNMENT_BYTES)
    if not isinstance(align, int) or not 0 < align <= MAX_ALIGNMENT_BYTES:
        raise ValueError("the GGUF header claims an impossible alignment")
    # Sizes come from the distance to the next tensor, so a quantisation unknown to this code still counts.
    end = max(0, file_size - (cursor.position + align - 1) // align * align)
    for tensor in sorted(tensors, key=lambda t: t["offset"], reverse=True):
        tensor["bytes"] = max(0, end - tensor["offset"])
        end = min(end, tensor["offset"])
    return settings, tensors


def read_header(read: Reader, file_size: int) -> tuple[dict, list[dict]]:
    """parse_header on a file, reading no more of it than the header needs."""
    count = FIRST_READ_BYTES
    while True:
        try:
            return parse_header(read(0, min(count, file_size)), file_size)
        except NeedMore:
            if count >= min(file_size, MAX_HEADER_BYTES):
                raise ValueError("the GGUF header is cut off") from None
            count *= 4
