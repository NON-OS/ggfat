"""The NØNOS engine (engine/build.sh): which binary runs a model, and how big its expert cache is."""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from config import HOME
from loopback import open_local
from tuned import without_drafting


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


# llama-server keeps finished chats in memory, up to 8 GB, and 32 points to go back to in the open one, 131 MiB each for the 180B.
# A model bigger than the memory needs that room for its experts: on 24 GB it was 1.3 GB of swap after one long prompt
KEEPS_LITTLE = {"--cache-ram": "0", "--ctx-checkpoints": "3"}
READ = "LLAMA_MOE_READ"            # set by the user, it switches the big chunks off and leaves everything to them
READ_CHUNK, READ_CACHE = 8192, 3072      # tokens, and MiB of expert cache while the model reads
LONG_READ_CHUNK = 4096                   # with a longer context: the table of who sees whom has a row per token of the chunk
NEEDS_CACHE = 9 * 1024                   # MiB the cache must have to lend that room. On a 24 GB Mac it has 10 GB
LONG_NEEDS_CACHE = 8 * 1024              # what those smaller chunks take
LONGEST = 32768                          # the longest context read in the bigger chunks
DRAFT_HEADS = "draft-mtp"
_no_gpu: dict[str, bool] = {}
_can: dict[tuple[str, float], bool] = {}


def reads_big(spec: dict) -> bool:
    """Whether long prompts are read in chunks of 4,096 or 8,192 tokens. Only where that was measured, and only with an engine that takes
    the room from the expert cache and gives it back. An older one would keep both and run out of memory."""
    args = spec.get("args", [])
    if sys.platform != "darwin" or not spec.get("moe_cache") or not {"-ub", "-b", "-c"} <= set(args) or os.environ.get(READ) is not None:
        return False
    if moe_cache_mib(spec["moe_cache"]) < (NEEDS_CACHE if read_chunk(args) == READ_CHUNK else LONG_NEEDS_CACHE):
        return False
    try:
        binary = engine_binary(spec)
        built = (binary, os.stat(binary).st_mtime)
        if built not in _can:
            _can[built] = b"nonos_read" in Path(binary).read_bytes()
        return _can[built]
    except OSError:
        return False


def read_chunk(args: list[str]) -> int:
    return LONG_READ_CHUNK if int(args[args.index("-c") + 1]) > LONGEST else READ_CHUNK


def in_big_chunks(args: list[str], chunk: int = READ_CHUNK) -> list[str]:
    """The arguments with chunks of that size. The small helper model keeps its own: it would take gigabytes and never give them back."""
    args = list(args)
    if "--spec-draft-n-ubatch" not in args:
        args += ["--spec-draft-n-ubatch", args[args.index("-ub") + 1]]
    for flag in ("-ub", "-b"):
        args[args.index(flag) + 1] = str(chunk)
    return args


def big_reads(usual: int, cache: int = READ_CACHE) -> dict[str, str]:
    """The switches that go with in_big_chunks. `usual` is the chunk everything else is read in."""
    return {READ: f"{usual},{cache}", "LLAMA_MOE_PROMPT_AHEAD": "3"}


def on_processor(binary: str) -> bool:
    """Whether this engine has no GPU to run on. A Mac always has one."""
    if not sys.platform.startswith("linux"):
        return False
    path = shutil.which(binary)
    if path and path not in _no_gpu:
        _no_gpu[path] = gpu_free_gb(Path(path)) == 0
    return _no_gpu.get(path or "", False)


def without_draft_heads(args: list[str]) -> list[str]:
    """The arguments without a model's own draft heads. On the processor the engine ends at the first prompt with them: on 1 January 2027
    its set_rows got a row that does not exist. The other ways to draft stay."""
    kinds = args[args.index("--spec-type") + 1].split(",") if "--spec-type" in args else []
    if DRAFT_HEADS not in kinds:
        return args
    others = ",".join(kind for kind in kinds if kind != DRAFT_HEADS)
    return [*without_drafting(args), *(["--spec-type", others] if others else [])]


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
