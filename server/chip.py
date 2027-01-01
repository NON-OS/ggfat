"""What the chip does while a model writes: clocks, temperature, watts and memory squeezed or swapped.

The clocks come from macmon (`brew install macmon`, MIT, no sudo). Without it only the memory columns are filled."""
from __future__ import annotations

import contextlib
import json
import re
import shutil
import statistics
import subprocess
import sys
import threading
import time

COLUMNS = {"gpu MHz": "gpu_freq_mhz", "gpu busy": "gpu_active_ratio", "cpu MHz": "pcpu_freq_mhz", "chip W": "chip_power", "cpu W": "cpu_power", "gpu W": "gpu_power", "SSD MB/s": "disk_read"}
SCALE = {"gpu busy": 100, "SSD MB/s": 1e-6}


def squeezed() -> dict[str, float]:
    """MiB that macOS unpacked from compressed memory and read back from swap since the Mac started."""
    if sys.platform != "darwin":
        return {}
    said = subprocess.run(["vm_stat"], capture_output=True, text=True).stdout
    page = int((re.search(r"page size of (\d+)", said) or [0, 16384])[1])
    found = {name: re.search(rf"{key}:\s+(\d+)", said) for name, key in (("unpacked MiB", "Decompressions"), ("swapped in MiB", "Swapins"))}
    return {name: int(m[1]) * page / 2**20 for name, m in found.items() if m}


def average(samples: list[dict]) -> dict[str, float]:
    """The mean of every column that macmon filled. Clocks count only while the part was at work, or a pause would look like a slow chip."""
    row = {}
    for name, key in COLUMNS.items():
        at_work = [s for s in samples if key != "gpu_freq_mhz" or (s.get("gpu_active_ratio") or 0) > 0.1]
        values = [s[key] for s in at_work if isinstance(s.get(key), (int, float))]
        if values:
            row[name] = statistics.mean(values) * SCALE.get(name, 1)
    heat = [t for s in samples if (t := (s.get("temp") or {}).get("gpu_temp_avg"))]
    return {**row, **({"gpu C": max(heat)} if heat else {})}


class Watch:
    """Reads the chip twice a second until it is closed. `take()` gives what happened since the last `take()`."""

    def __init__(self) -> None:
        self.samples: list[dict] = []
        self.lock = threading.Lock()
        self.before = squeezed()
        program = shutil.which("macmon")
        self.process = subprocess.Popen([program, "pipe", "-i", "500"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True) if program else None
        if self.process:
            threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        for line in self.process.stdout:
            with contextlib.suppress(ValueError):
                sample = json.loads(line)
                with self.lock:
                    self.samples.append(sample)

    def take(self) -> dict[str, float]:
        with self.lock:
            samples, self.samples = self.samples, []
        now, before = squeezed(), self.before
        self.before = now
        return {**average(samples), **{name: now[name] - before.get(name, now[name]) for name in now}}

    def close(self) -> None:
        if self.process:
            self.process.terminate()
            self.process.wait(5)
            self.process.stdout.close()


def gpu_celsius() -> float | None:
    """How warm the GPU is now. None without macmon."""
    watch = Watch()
    try:
        until = time.monotonic() + 5
        while watch.process and watch.process.poll() is None and not watch.samples and time.monotonic() < until:
            time.sleep(0.1)
        return watch.take().get("gpu C")
    finally:
        watch.close()


def table(rows: list[dict]) -> str:
    """One line per answer, with only the columns that were measured."""
    names = [n for n in ("tok/s", *COLUMNS, "gpu C", "unpacked MiB", "swapped in MiB", "heat") if any(isinstance(r.get(n), (int, float)) for r in rows)]
    width = {n: max(len(n), 6) + 2 for n in names}
    lines = ["  #" + "".join(f"{n:>{width[n]}}" for n in names)]
    for i, r in enumerate(rows, 1):
        cells = (f"{r[n]:.1f}" if n == "tok/s" else f"{r[n]:.0f}" if isinstance(r.get(n), (int, float)) else "--" for n in names)
        lines.append(f"{i:3}" + "".join(f"{c:>{width[n]}}" for c, n in zip(cells, names, strict=True)) + ("   after a minute's rest" if r.get("rested") else ""))
    return "\n".join(lines)
