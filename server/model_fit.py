"""Works out from a model's header whether it runs on a machine, and the speed it cannot exceed there.

    dense    used by every token, must stay in RAM
    experts  mixture-of-experts weights: each token uses a few per layer, the rest can wait on the SSD
    tables   lookup tables: each token reads a few rows from the SSD

The speeds are bandwidth divided by bytes per token. A real engine lands below them."""
from __future__ import annotations

import re

from gguf_header import Reader, read_header

GB = 1e9
GIB = 1 << 30
RUNTIME_GB = 1.5             # context, compute buffers and the server, at 8K to 32K context
SYSTEM_GB = 6.0              # left for the system and other apps
METAL_SHARE = 0.75           # the part of RAM macOS lets the GPU use
DISK_HEADROOM_GB = 10
CACHE_HIT_RATES = (0.0, 0.5, 0.8, 0.9)
TABLE_NAMES = re.compile(r"^per_layer_token_embd|engram_embd|ngram|^ple_|engram_table|^engram\.")


def _setting(settings: dict, name: str) -> int:
    value = settings.get(f"{settings.get('general.architecture')}.{name}", 0)
    if isinstance(value, list):                      # one number per layer
        value = max((v for v in value if isinstance(v, int)), default=0)
    if not isinstance(value, int) or value < 0:
        raise ValueError(f"the GGUF header has no usable {name}")
    return value


def anatomy(sources: list[tuple[Reader, int]]) -> dict:
    """The sizes of a model's parts, summed over its shards. ValueError when a header is broken."""
    settings, tensors = {}, []
    for read, size in sources:
        shard_settings, shard_tensors = read_header(read, size)
        settings = {**shard_settings, **settings}
        tensors += shard_tensors
    dense = tables = experts = 0
    layers = set()
    for tensor in tensors:
        layer = re.match(r"blk\.(\d+)\.", tensor["name"])
        if layer and "_exps" in tensor["name"]:
            layers.add(layer[1])
            experts += tensor["bytes"]
        elif TABLE_NAMES.search(tensor["name"]):
            tables += tensor["bytes"]
        else:
            dense += tensor["bytes"]
    count, used = _setting(settings, "expert_count"), _setting(settings, "expert_used_count")
    if experts and not 0 < used <= count:
        raise ValueError("the GGUF header has experts but not how many a token uses")
    # A token needs one row of the table of words, unless the same table also picks the next word.
    words = {t["name"]: t["bytes"] for t in tensors}
    rows = words.get("token_embd.weight", 0) if "output.weight" in words else 0
    return {"name": str(settings.get("general.name", "")), "expert_layers": len(layers), "expert_count": count,
            "total_gb": (dense + tables + experts) / GB, "dense_gb": dense / GB, "rows_gb": rows / GB, "tables_gb": tables / GB,
            "experts_gb": experts / GB, "active_gb": experts / count * used / GB if experts else 0.0}


def predict(model: dict, machine: dict) -> dict:
    """Where the parts go and the speeds that follow. machine: ram_gib, vram_gib, disk_gb, ssd_gbs, memory_gbs."""
    ram = machine["ram_gib"] * GIB / GB
    # A card with its own memory holds the dense part and the cache; a Mac's GPU shares the RAM.
    room = machine["vram_gib"] * GIB / GB or min(ram * METAL_SHARE, ram - SYSTEM_GB)
    budget = max(0.0, room - RUNTIME_GB)
    dense, experts, active = model["dense_gb"], model["experts_gb"], model["active_gb"]
    cache = max(0.0, min(budget - dense, experts))
    if dense + experts <= budget:
        mode = "ram"
    elif experts and cache >= active:                # the engine needs one token's experts in the cache at once
        mode = "stream"
    else:
        mode = "no"
    per_token = dense - model.get("rows_gb", 0.0) + active
    return {"mode": mode, "budget_gb": budget, "cache_gb": cache,
            "fits_disk": model["total_gb"] + DISK_HEADROOM_GB <= machine["disk_gb"],
            "memory_tok_s": machine["memory_gbs"] / per_token if per_token else 0.0,
            "ssd_tok_s": {hit: machine["ssd_gbs"] / (active * (1 - hit)) for hit in CACHE_HIT_RATES}
            if mode == "stream" else {}}


def report(title: str, model: dict, fit: dict) -> str:
    """The answer as printed by `ggfat fit`."""
    lines = [f"{title}: {model['total_gb']:.1f} GB on disk", f"  always in RAM   {model['dense_gb']:.1f} GB"]
    if model["tables_gb"]:
        lines.append(f"  lookup tables   {model['tables_gb']:.1f} GB, stay on the SSD")
    if model["experts_gb"]:
        lines.append(f"  experts         {model['experts_gb']:.1f} GB in {model['expert_layers']} layers of "
                     f"{model['expert_count']}; one token uses {model['active_gb']:.2f} GB")
    if fit["mode"] == "no":
        need = model["dense_gb"] + model["active_gb"]
        return "\n".join([*lines, f"Does not run here: it needs {need:.1f} GB of GPU memory at the very least, "
                                  f"this machine can give it {fit['budget_gb']:.1f} GB."])
    lines.append("Runs from RAM." if fit["mode"] == "ram" else "Runs by streaming experts from the SSD.")
    if not fit["fits_disk"]:
        lines.append(f"The disk is too small: it needs {model['total_gb'] + DISK_HEADROOM_GB:.0f} GB free.")
    if fit["ssd_tok_s"]:
        lines.append(f"  expert cache    {fit['cache_gb']:.1f} GB, what {fit['cache_gb'] / model['active_gb']:.1f} tokens use")
        lines.append("  SSD limit       " + ", ".join(f"{speed:.1f} tok/s at {hit:.0%} cache hits"
                                                       for hit, speed in fit["ssd_tok_s"].items()))
    if fit["memory_tok_s"]:
        lines.append(f"  memory limit    {fit['memory_tok_s']:.0f} tok/s")
    lines.append("These limits are arithmetic, without drafting. Real speed is lower.")
    return "\n".join(lines)
