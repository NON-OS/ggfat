"""What a speed was measured with: GGFAT's commit, the engine, the model files and their hashes, and the state of the machine.

A number without these cannot be repeated or compared. Nothing in them names the user, a folder or the machine itself: of every
path only the file's own name is kept."""
from __future__ import annotations

import functools
import hashlib
import json
import platform
import re
import subprocess
import sys
import time
from pathlib import Path

import power
from sysinfo import memory

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ROOT / "server" / "catalog.json"
QUANT = re.compile(r"(?<![A-Za-z0-9])(I?Q\d(?:_[A-Z0-9]+)*|BF16|F16)(?![A-Za-z0-9])")


def said(*command: str) -> str:
    """What a program prints, or nothing when it is not there or fails."""
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return "" if done.returncode else (done.stdout + done.stderr).strip()


def bare(text: str) -> str:
    """A path without its folders."""
    return Path(text).name if "/" in text else text


@functools.cache
def sha256(path: Path, size: int, changed: float) -> str:
    """`size` and `changed` are only there so that a file that was replaced is read again."""
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while part := f.read(1 << 20):
            digest.update(part)
    return digest.hexdigest()


def known(name: str, size: int) -> str | None:
    """The hash the catalogue gives a file of this name and size. Reading 68 GB for it would also push the model out of memory."""
    files = (f for m in json.loads(CATALOG.read_text())["models"] for f in m.get("files", []))
    return next((f["sha256"] for f in files if f.get("sha256") and f["bytes"] == size and Path(f["name"]).name == name), None)


def model_file(path: Path) -> dict:
    size = path.stat().st_size
    listed = known(path.name, size)
    quant = QUANT.findall(path.stem)
    return {"name": path.name, "bytes": size, "quantization": quant[-1] if quant else None,
            "sha256": listed or sha256(path, size, path.stat().st_mtime),
            "sha256_from": "the catalogue, for this name and size" if listed else "the file"}


def parts(first: Path) -> list[Path]:
    """Every part of a model that is split over several files. The engine is only told the first."""
    split = re.fullmatch(r"(.*)-00001-of-(\d{5})\.gguf", first.name)
    return [first.with_name(f"{split[1]}-{n:05d}-of-{split[2]}.gguf") for n in range(1, int(split[2]) + 1)] if split else [first]


def engine(program: Path) -> dict:
    version = re.search(r"version: .*", said(str(program), "--version"))
    return {"version": version[0].removeprefix("version: ") if version else None,
            "sha256": sha256(program, program.stat().st_size, program.stat().st_mtime) if program.is_file() else None}


def machine() -> dict:
    """The chip and what may slow it down right now."""
    now = power.read() or {}
    swap = re.search(r"used = ([\d.,]+)M", said("sysctl", "-n", "vm.swapusage"))
    mac = sys.platform == "darwin"
    return {"chip": said("sysctl", "-n", "machdep.cpu.brand_string") if mac else platform.machine(),
            "memory_gb": memory()["total_gb"], "system": f"macOS {platform.mac_ver()[0]}" if mac else platform.system(),
            "power": {True: "charger", False: "battery"}.get(now.get("on_ac")), "battery_percent": now.get("percent"),
            "low_power_mode": power.low_power_mode(), "heat": power.thermal_level(), "swap_used_mb": float(swap[1].replace(",", ".")) if swap else None}


def facts(command: list[str], switches: dict[str, str]) -> dict:
    """Everything about one start of the engine. `switches` is its whole environment, of which only its own switches are kept."""
    files = [p for arg in command[1:] if arg.endswith(".gguf") and Path(arg).is_file() for p in parts(Path(arg)) if p.is_file()]
    commit = said("git", "-C", str(ROOT), "rev-parse", "HEAD")
    context = command[command.index("-c") + 1] if "-c" in command[:-1] else None
    return {"date": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "commit": commit or None,
            "changed_since_commit": bool(said("git", "-C", str(ROOT), "status", "--porcelain")) if commit else None,
            "engine": engine(Path(command[0])), "files": [model_file(p) for p in files],
            "context": int(context) if context else None, "arguments": [bare(a) for a in command[1:]],
            "switches": {k: bare(v) for k, v in sorted(switches.items()) if k.startswith(("LLAMA_", "GGML_"))}, "machine": machine()}
