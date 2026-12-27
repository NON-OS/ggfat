"""The NØNOS engine (engine/build.sh): which binary runs a model, and how big its expert cache is."""

from __future__ import annotations

import contextlib
import json
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from config import HOME
from loopback import open_local


def engine_binary(m: dict) -> str:
    """Stock llama.cpp, or the NØNOS engine (engine/build.sh) for models bigger than memory."""
    if m.get("engine") != "nonos":
        return "llama-server"
    b = HOME / "engine" / "bin" / "llama-server"
    if not b.exists():
        raise FileNotFoundError("this model needs the NØNOS engine: run engine/build.sh once")
    return str(b)


def moe_cache_mib(spec: dict) -> int:
    """How much of the GPU's memory the expert cache gets, from this machine's memory.
    Metal lets the GPU use about three quarters of RAM; the rest of the model, the context
    and macOS need `reserve_gb` of that. Measured on 24 GB: 9 to 10 GB is fastest, 12 GB
    starts to squeeze RAM and 14 GB swaps. Never more than all the experts."""
    if sys.platform == "darwin":
        ram_gb = int(subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True).stdout) / 2**30
        gb = ram_gb * 0.75 - spec.get("reserve_gb", 12)
    else:
        gb = gpu_free_gb(HOME / "engine" / "bin" / "llama-server") - spec.get("reserve_gb", 12)
    return int(max(1, min(gb, spec.get("experts_gb", gb))) * 1024)


def gpu_free_gb(binary: Path) -> float:
    """Free memory of the largest GPU the engine itself sees, in GiB; the cache has to fit there. 0 without a GPU."""
    try:
        out = subprocess.run([str(binary), "--list-devices"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return 0.0
    return max((int(m) / 1024 for m in re.findall(r"\(\d+ MiB, (\d+) MiB free\)", out.stdout + out.stderr)), default=0.0)


WARM_PROMPT = ("Explain in a few sentences how a lighthouse keeper would prepare for a storm, "
               "then list three tools they would use.")


def warm_up(port: int, key: str, tokens: int = 96) -> float:
    """One short answer right after loading. It reads the weights every token needs and fills the expert
    cache, so the user's first question does not pay for them. Returns the seconds it took."""
    body = json.dumps({"model": key, "messages": [{"role": "user", "content": WARM_PROMPT}],
                       "max_tokens": tokens, "temperature": 0,
                       "chat_template_kwargs": {"enable_thinking": False}}).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions", data=body,
                                 headers={"content-type": "application/json"})
    t0 = time.time()
    with contextlib.suppress(Exception):   # a failed warm-up only means a slower first answer
        open_local(req, timeout=300).read()
    return time.time() - t0
