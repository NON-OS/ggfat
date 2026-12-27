"""Measures how fast this machine's SSD delivers random reads, the way the engine asks for experts."""
from __future__ import annotations

import mmap
import os
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

READ_BYTES = 1 << 20
READERS = 8
MIN_BLOCKS = 256              # a smaller file says nothing about the SSD
DEFAULT_SECONDS = 3.0


def _open_uncached(path: Path) -> int:
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECT", 0))
    if sys.platform == "darwin":
        import fcntl
        try:
            fcntl.fcntl(fd, fcntl.F_NOCACHE, 1)
        except OSError:
            os.close(fd)
            raise
    return fd


def measure(path: Path, seconds: float = DEFAULT_SECONDS) -> float | None:
    """GB/s read from `path` past the page cache. None when the file is too small; OSError when it cannot be read."""
    fd = _open_uncached(path)
    try:
        blocks = os.fstat(fd).st_size // READ_BYTES
        if blocks < MIN_BLOCKS:
            return None
        start = time.perf_counter()

        def read_until_done(seed: int) -> int:
            pick, page_aligned, total = random.Random(seed), mmap.mmap(-1, READ_BYTES), 0
            while time.perf_counter() < start + seconds:
                total += os.preadv(fd, [page_aligned], pick.randrange(blocks) * READ_BYTES)
            return total
        with ThreadPoolExecutor(READERS) as pool:
            total = sum(pool.map(read_until_done, range(READERS)))
        return total / (time.perf_counter() - start) / 1e9
    finally:
        os.close(fd)
