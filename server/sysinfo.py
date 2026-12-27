"""What else runs on this Mac: memory in use and model programs the dashboard did not start."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path


def _model_servers() -> list[tuple[int, str]]:
    try:
        out = subprocess.run(["ps", "-Ao", "pid=,command="], capture_output=True, text=True, timeout=5).stdout
    except Exception:
        return []
    found = []
    for line in out.splitlines():
        pid, _, cmd = line.strip().partition(" ")
        prog = os.path.basename(cmd.split(" ", 1)[0])
        if prog in ("llama-server", "ollama", "mlx_lm.server", "lms") or "ollama runner" in cmd:
            found.append((int(pid), cmd))
    return found


def model_server_on(port: int) -> bool:
    """Whether a model server holds this port: on GGFAT's own port, that is another GGFAT run."""
    return any(re.search(rf"--port {port}\b", cmd) for _, cmd in _model_servers())


def other_model_servers(our_port: int) -> list[int]:
    """Model servers this dashboard did not start (a benchmark, LM Studio, Ollama...).
    Loading a second big model next to one of them runs the GPU out of memory, and
    the model then fails mid-answer. Better to say so before loading."""
    return [pid for pid, cmd in _model_servers() if not re.search(rf"--port {our_port}\b", cmd)]


def _linux_memory() -> dict:
    kb = dict(re.findall(r"^(\w+):\s+(\d+) kB", Path("/proc/meminfo").read_text(), re.M))
    total, free = int(kb["MemTotal"]), int(kb["MemAvailable"])
    return {"total_gb": round(total / 2**20, 1), "used_gb": round((total - free) / 2**20, 1)}


def memory() -> dict:
    if sys.platform.startswith("linux"):
        return _linux_memory()
    total = int(subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True).stdout)
    vm = subprocess.run(["vm_stat"], capture_output=True, text=True).stdout
    page = int(re.search(r"page size of (\d+)", vm).group(1))

    def pages(name: str) -> int:
        m = re.search(rf"{name}:\s+(\d+)", vm)
        return int(m.group(1)) if m else 0

    used = (pages("Pages active") + pages("Pages wired down")
            + pages("Pages occupied by compressor")) * page
    return {"total_gb": round(total / 2**30, 1), "used_gb": round(used / 2**30, 1)}


_UNITS = {"B": 1 / 2**30, "KB": 1 / 2**20, "MB": 1 / 2**10, "GB": 1.0, "TB": 2**10}


def footprint_gb(pid: int) -> float:
    """What the process really holds in RAM: its footprint (GPU buffers included; ps rss misses Metal memory)
    plus the resident pages of the files it maps. llama.cpp maps the weights and the GPU reads them in place,
    so a 12 GB model shows up as clean mapped file, not as footprint."""
    try:
        out = subprocess.run(["/usr/bin/footprint", str(pid)], capture_output=True, text=True, timeout=5).stdout
    except Exception:
        return 0.0
    m = re.search(r"phys_footprint:\s*([\d.]+)\s*([KMGT]?B)", out)
    gb = float(m.group(1)) * _UNITS[m.group(2)] if m else 0.0
    f = re.search(r"^\s*[\d.]+\s*[KMGT]?B\s+([\d.]+)\s*([KMGT]?B)\s+[\d.]+\s*[KMGT]?B\s+\d+\s+mapped file\s*$", out, re.M)
    return gb + (float(f.group(1)) * _UNITS[f.group(2)] if f else 0.0)
