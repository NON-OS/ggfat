"""Keeps a sparse copy of a model on disk: only the parts in use right now are really there.

The weights every token needs are fetched once. The experts of a layer come just before that layer runs and leave
right after it. Rows of a lookup table come when the text asks for them. Linux only: it frees disk by punching holes."""
from __future__ import annotations

import ctypes
import os
import re
import sys
import threading
import time
import urllib.parse
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from urllib.request import Request

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "server"))
from gguf_header import read_header
from gguf_source import HUGGING_FACE, _beside, fetch, open_repo

LAYERS_AHEAD = 2                       # fetched while an earlier layer runs
PIECE_BYTES = 32 << 20                 # of one request for weights
WEIGHT_REQUESTS, ROW_REQUESTS = 32, 128
ATTEMPTS = 6
ADDRESS_LASTS_SECONDS = 900          # Hugging Face forwards to a signed address that expires after an hour
PAGE_BYTES = 4096
LOOKUP_TABLE = "per_layer_token_embd.weight"
PUNCH_HOLE_KEEP_SIZE = 3               # FALLOC_FL_PUNCH_HOLE | FALLOC_FL_KEEP_SIZE
Part = tuple[int, int, int]            # shard, offset, length in bytes


def split(tensors: list[dict], shard: int, size: int) -> tuple[list[Part], dict[int, list[Part]]]:
    """What a shard holds: the parts every token needs, and the experts of each layer. The table is in neither."""
    start = size - max((t["offset"] + t["bytes"] for t in tensors), default=0)
    always, experts = [(shard, 0, start)], {}
    for t in tensors:
        part = (shard, start + t["offset"], t["bytes"])
        layer = re.match(r"blk\.(\d+)\.ffn_(gate|down|up)_exps\.", t["name"])
        if layer:
            experts.setdefault(int(layer[1]), []).append(part)
        elif t["name"] != LOOKUP_TABLE:
            always.append(part)
    return always, experts


class Feed:
    def __init__(self, repo: str, file: str, folder: Path) -> None:
        """Opens the model's header and makes its empty copy. OSError or ValueError when the repo lacks it."""
        self.weights, self.rows = ThreadPoolExecutor(WEIGHT_REQUESTS), ThreadPoolExecutor(ROW_REQUESTS)
        self.urls = [f"{HUGGING_FACE}/{repo}/resolve/main/{urllib.parse.quote(name)}" for name in _beside(file)]
        self.always: list[Part] = []
        self.experts: dict[int, list[Part]] = {}
        self.copies: list[int] = []
        self.coming: dict[int, list[Future]] = {}
        self.have: set[Part] = set()
        self.addresses: dict[int, tuple[str, float]] = {}
        self.lock = threading.Lock()
        self.paths = [folder / Path(name).name for name in _beside(file)]
        folder.mkdir(parents=True, exist_ok=True)
        self.expert_count = 0
        for shard, (read, size) in enumerate(open_repo(repo, file)):
            settings, tensors = read_header(read, size)
            always, experts = split(tensors, shard, size)
            self.expert_count = self.expert_count or settings.get(f"{settings.get('general.architecture')}.expert_count", 0)
            self.always += always
            for layer, parts in experts.items():
                self.experts.setdefault(layer, []).extend(parts)
            self.copies.append(os.open(self.paths[shard], os.O_RDWR | os.O_CREAT | os.O_TRUNC, 0o600))
            os.ftruncate(self.copies[-1], size)

    def _address(self, shard: int) -> str:
        """Where the shard really is. Asked once in a while, not per request: Hugging Face limits those."""
        with self.lock:
            address, asked = self.addresses.get(shard, ("", 0.0))
            if not address or time.monotonic() - asked > ADDRESS_LASTS_SECONDS:
                with fetch(Request(self.urls[shard], headers={"Range": "bytes=0-0"})) as response:
                    address = response.geturl()
                self.addresses[shard] = address, time.monotonic()
            return address

    def _get(self, part: Part) -> None:
        shard, offset, length = part
        for attempt in range(1, ATTEMPTS + 1):
            try:
                asked = Request(self._address(shard), headers={"Range": f"bytes={offset}-{offset + length - 1}"})
                with fetch(asked) as response:
                    data = response.read(length)
                if response.status != 206 or len(data) != length:
                    raise OSError(f"asked for {length} bytes, got status {response.status} and {len(data)}")
                os.pwrite(self.copies[shard], data, offset)
                return
            except OSError:
                if attempt == ATTEMPTS:
                    raise
                time.sleep(attempt)

    def _start(self, parts: list[Part]) -> list[Future]:
        return [self.weights.submit(self._get, (shard, at, min(PIECE_BYTES, offset + length - at)))
                for shard, offset, length in parts for at in range(offset, offset + length, PIECE_BYTES)]

    def get_always(self) -> int:
        """Fetches the weights every token needs. Returns their size in bytes."""
        for piece in self._start(self.always):
            piece.result()
        return sum(length for _, _, length in self.always)

    def get_layer(self, layer: int) -> None:
        """Returns once the layer's experts are here. Drops the layers before it, starts on the next ones."""
        for old in [other for other in self.coming if other < layer]:
            self._drop(old)
        for near in range(layer, layer + LAYERS_AHEAD + 1):
            if near in self.experts and near not in self.coming:
                self.coming[near] = self._start(self.experts[near])
        for piece in self.coming.get(layer, []):
            piece.result()

    def get_pages(self, pages: list[Part]) -> None:
        """Returns once these parts of the lookup table are here."""
        wanted = set(pages) - self.have
        list(self.rows.map(self._get, wanted))
        self.have |= wanted

    def _drop(self, layer: int) -> None:
        for piece in self.coming.pop(layer):
            piece.result()
        libc = ctypes.CDLL(None, use_errno=True)
        for shard, offset, length in self.experts[layer]:
            first, last = -(-offset // PAGE_BYTES) * PAGE_BYTES, (offset + length) // PAGE_BYTES * PAGE_BYTES
            if libc.fallocate(self.copies[shard], PUNCH_HOLE_KEEP_SIZE, ctypes.c_long(first), ctypes.c_long(last - first)):
                raise OSError(ctypes.get_errno(), "this disk cannot free part of a file")
