"""`nonos-local fit`: can this machine run a model, and how fast at best. Asked before the download."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import setup_detect
import setup_fit
import ssd_speed
from config import tor_only
from engine import gpu_free_gb
from gguf_source import list_builds, open_local, open_repo
from model_fit import GB, GIB, anatomy, predict, report

ASSUMED_SSD_GBS = 3.0


def this_machine() -> dict:
    """What predict() needs to know, without the SSD speed. memory_gbs is 0 for a chip with no published figure."""
    found = setup_detect.detect()
    family = setup_fit.chip_family(found["chip"]) or ""
    engine = setup_detect.home() / "engine" / "bin" / "llama-server"
    return {"chip": found["chip"] or "this machine", "ram_gib": (found["mem_bytes"] or 0) / GIB,
            "disk_gb": (found["disk_free_bytes"] or 0) / GB, "memory_gbs": setup_detect.BANDWIDTH.get(family) or 0,
            "vram_gib": 0 if found["os"] == "Darwin" else gpu_free_gb(engine)}


def ssd_gbs(given: float | None, local: Path) -> tuple[float, str]:
    """The SSD speed and where the number is from."""
    if given:
        return given, "as given"
    models = setup_detect.home() / "models"
    files = [local] if local.is_file() else [p for p in models.rglob("*.gguf") if p.is_file()]
    if files and (speed := ssd_speed.measure(max(files, key=lambda p: p.stat().st_size))):
        return speed, "measured now"
    return ASSUMED_SSD_GBS, "assumed, pass --ssd to change it"


def _positive(text: str) -> float:
    number = float(text)
    if not 0 < number < float("inf"):
        raise argparse.ArgumentTypeError("must be more than 0")
    return number


def _arguments(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="nonos-local fit", description="Can this machine run a model, and how fast "
                                     "at best? Reads only the file headers.")
    parser.add_argument("model", help="a Hugging Face repo (owner/name), or a .gguf file on this machine")
    parser.add_argument("file", nargs="?", help="which build in the repo; without it, the builds are listed")
    parser.add_argument("--ram", type=_positive, help="plan for another machine with this many GB of RAM")
    parser.add_argument("--vram", type=_positive, help="a graphics card with this many GB")
    parser.add_argument("--disk", type=_positive, help="this many GB of free disk")
    parser.add_argument("--ssd", type=_positive, help="SSD speed in GB/s")
    return parser.parse_args(argv)


def _answer(asked: argparse.Namespace) -> str:
    local = Path(asked.model).expanduser()
    if local.is_file():
        title, sources = local.name, open_local(local)
    elif tor_only():
        raise ValueError("Tor only is on, and this check would connect directly. Download the first file and check that.")
    elif not asked.file:
        builds = sorted(list_builds(asked.model).items(), key=lambda build: build[1])
        if not builds:
            raise ValueError("it has no GGUF files")
        return "\n".join([f"Builds in {asked.model}. Check one with: nonos-local fit {asked.model} FILE",
                          *(f"  {size / GB:7.1f} GB  {file}" for file, size in builds)])
    else:
        title, sources = asked.file.rpartition("/")[2], open_repo(asked.model, asked.file)
    model, machine = anatomy(sources), this_machine()
    if asked.ram:
        machine.update(chip="another machine", ram_gib=asked.ram, vram_gib=0, memory_gbs=0)
    machine["vram_gib"] = asked.vram or machine["vram_gib"]
    machine["disk_gb"] = asked.disk or machine["disk_gb"]
    machine["ssd_gbs"], origin = ssd_gbs(asked.ssd, local)
    card = f", {machine['vram_gib']:.0f} GB GPU memory" if machine["vram_gib"] else ""
    return (f"{machine['chip']}, {machine['ram_gib']:.0f} GB RAM{card}, SSD {machine['ssd_gbs']:.1f} GB/s ({origin})\n\n"
            + report(title, model, predict(model, machine)))


def main(argv: list[str]) -> int:
    """0 with the answer on stdout, 1 with the reason on stderr."""
    asked = _arguments(argv)
    try:
        print(_answer(asked))
    except (OSError, ValueError) as e:
        print(f"cannot check {asked.model}: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
