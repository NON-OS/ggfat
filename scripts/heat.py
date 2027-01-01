#!/usr/bin/env python3
"""What keeping a Mac cool costs: one model writes the same text three times, paced in another way each time.

    ggfat heat                  the 35B, 10 minutes a part: the pace GGFAT keeps now, 60% of the time, and full speed
    ggfat heat --minutes 3      a shorter look

About 50 minutes in all, because every part waits until the GPU is as cool as before the first one. Every 2 seconds it
notes the GPU, the heat macOS reports, the share of the time the model may run, its speed and the power. J/token is the
whole Mac, screen included, and needs one on its battery. The chip's own numbers need macmon (`brew install macmon`).
It changes no settings, and ends by itself when swap grows by 1 GB or you use GGFAT."""
from __future__ import annotations

import argparse
import contextlib
import json
import re
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent / "server")]
from speed import HOME, dashboard  # first: it finds the folder the dashboard uses
import chip
import cool_start
import governor
import heat_table
import power
from backend import BACKEND
from config import BACKEND_PORT, HOST, MODELS
from loopback import open_local
from sysinfo import other_model_servers

EVERY = 2.0
FIXED = 0.6
MOST_SWAP_GB = 1.0
ASK = "Write a complete text adventure game in Python, in one file, with many rooms, things to take and a way to win. Explain each part after it."


class Fixed(governor.Governor):
    """Lets the model run the same part of the time, however warm it gets."""

    def _next(self) -> float:
        return FIXED


PARTS = {"kept cool, as now": lambda: governor.Governor(most=lambda: governor.COOL), f"{FIXED:.0%} of the time": lambda: Fixed(read_every=0),
         "full speed": lambda: governor.Governor(most=lambda: None)}


def swap_gb() -> float:
    if sys.platform != "darwin":
        kb = dict(re.findall(r"^(Swap\w+):\s+(\d+) kB", Path("/proc/meminfo").read_text(), re.M))
        return (int(kb["SwapTotal"]) - int(kb["SwapFree"])) / 2**20
    said = subprocess.run(["sysctl", "-n", "vm.swapusage"], capture_output=True, text=True).stdout
    return float((re.search(r"used = ([\d.]+)M", said) or [0, 0])[1]) / 1024


def in_use() -> str:
    """What the dashboard does now, "" when nothing: it reports an error when somebody asks it something while this runs."""
    if (dashboard("/api/agent/current") or {}).get("running"):
        return "an agent task"
    now = dashboard("/api/status") or {}
    return f"{now.get('state')} {now.get('error') or ''}".strip() if now.get("state") not in (None, "idle") else ""


class Writer(threading.Thread):
    """Lets the model write one long answer after another. `tokens` is how many it has written."""

    def __init__(self, key: str) -> None:
        super().__init__(daemon=True)
        self.key, self.stop, self.before, self.now, self.failed = key, threading.Event(), 0, 0, ""

    @property
    def tokens(self) -> int:
        return self.before + self.now

    def run(self) -> None:
        body = {"messages": [{"role": "user", "content": ASK}], "max_tokens": 16000, "temperature": 0, "stream": True, "timings_per_token": True,
                "chat_template_kwargs": {"enable_thinking": False}}
        request = urllib.request.Request(f"http://{HOST}:{BACKEND_PORT}/v1/chat/completions", json.dumps(body).encode(), {"content-type": "application/json"})
        try:
            while not self.stop.is_set():
                with open_local(request, timeout=600, stop=self.stop) as answer:
                    for line in answer:
                        if line.startswith(b"data: {"):
                            self.now = json.loads(line[6:]).get("timings", {}).get("predicted_n", self.now)
                self.before, self.now = self.tokens, 0
        except Exception as e:                                # ends the part, which says why
            if not self.stop.is_set():
                self.failed = f"the model stopped answering: {type(e).__name__}"


def part(key: str, pacer: governor.Governor, seconds: float, used: str, swap: float) -> tuple[list[dict], str]:
    """The samples of one part, and why it ended early."""
    rows, why, began = [], "", time.monotonic()
    writer, watch = Writer(key), chip.Watch()
    pacer.start(BACKEND.proc)
    writer.start()
    last, wrote = began, 0
    try:
        while not why and last - began < seconds:
            time.sleep(EVERY)
            now, tokens, did, battery = time.monotonic(), writer.tokens, watch.take(), power.read() or {}
            rows.append({"s": round(now - began, 1), "seconds": now - last, "tokens": tokens - wrote, "share": round(pacer.share, 2), "level": power.thermal_level(),
                         "gpu_C": did.get("gpu C"), "gpu_MHz": did.get("gpu MHz"), "chip_W": did.get("chip W"),
                         "watts": None if battery.get("on_ac") else battery.get("watts"), "battery": battery.get("percent")})
            last, wrote = now, tokens
            why = writer.failed or (f"swap grew by more than {MOST_SWAP_GB:.0f} GB" if swap_gb() - swap > MOST_SWAP_GB else
                                    "you used GGFAT" if in_use() != used else "")
    finally:
        writer.stop.set()
        pacer.stop()
        watch.close()
        writer.join(10)
    return rows, why


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("model", nargs="?", default="qwen4u", choices=[k for k, m in MODELS.items() if m["kind"] == "llama"])
    parser.add_argument("--minutes", type=float, default=10)
    args = parser.parse_args()
    status = dashboard("/api/status") or {}
    if (used := in_use()).startswith("an agent") or status.get("model") or other_model_servers(BACKEND_PORT):
        raise SystemExit("A model is loaded or a task is running. Unload it or wait for the end, then run this again.")
    swap, results, why, cool = swap_gb(), {}, "", cool_start.CoolStart()
    file = HOME / "bench" / time.strftime("heat-%Y%m%d-%H%M.json")
    file.parent.mkdir(parents=True, exist_ok=True)
    try:
        BACKEND.ensure(args.model)
        governor.GOVERNOR.stop()                              # each part brings its own
        for way, pacer in PARTS.items():
            began_at = cool.wait()
            print(f"  {way}, {args.minutes:g} minutes", flush=True)
            rows, why = part(args.model, pacer(), args.minutes * 60, used, swap)
            results[way] = {"start C": began_at, **heat_table.summary(rows), "ended_early": why, "samples": rows}
            file.write_text(json.dumps({"model": Path(MODELS[args.model]["path"]).name, "date": time.strftime("%Y-%m-%d"), "minutes": args.minutes, "parts": results}, indent=1))
            if why:
                break
    except KeyboardInterrupt:
        why = "you stopped it"
    except RuntimeError as e:                                 # the model did not load: the reason is written for the user
        why = str(e)
    finally:
        with contextlib.suppress(OSError):
            BACKEND.stop()
    if results:
        print("\n" + heat_table.table(results))
        print(f"\nKept in {file}")
    if why:
        print(f"Ended early: {why}.")


if __name__ == "__main__":
    main()
