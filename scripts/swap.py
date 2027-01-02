"""How much swap the computer uses, and ending a measurement when it grows: from there on the SSD is measured and not the model."""
from __future__ import annotations

import concurrent.futures
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

MOST_GB = 1.0       # of growth
EVERY = 5.0         # seconds


def used_gb() -> float:
    if sys.platform != "darwin":
        kb = dict(re.findall(r"^(Swap\w+):\s+(\d+) kB", Path("/proc/meminfo").read_text(), re.M))
        return (int(kb["SwapTotal"]) - int(kb["SwapFree"])) / 2**20
    said = subprocess.run(["sysctl", "-n", "vm.swapusage"], capture_output=True, text=True).stdout
    used = re.search(r"used = ([\d.,]+)M", said)       # with a comma where the user's language writes one
    return float(used[1].replace(",", ".")) / 1024 if used else 0.0


def unless_it_grows(work: Callable[[], dict], used: Callable[[], float] = used_gb) -> dict:
    """What `work` returns. SystemExit as soon as swap has grown too much, without waiting for it: whoever started the engine ends it."""
    before, pool = used(), concurrent.futures.ThreadPoolExecutor(1)
    job = pool.submit(work)
    pool.shutdown(wait=False)
    while not job.done():
        concurrent.futures.wait([job], timeout=EVERY)
        if (grown := used() - before) > MOST_GB:
            raise SystemExit(f"Stopped: swap grew by {grown:.1f} GB.")
    return job.result()
