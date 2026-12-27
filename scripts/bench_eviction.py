#!/usr/bin/env python3
"""Measures the NØNOS eviction rule against llama.cpp's on the 180B, with everything else equal.

    ~/local-ai/venv/bin/python scripts/bench_eviction.py

Four runs in the order stock, nonos, nonos, stock, so a Mac that slowly warms up favours neither. The
runs must write the same text: the rule only decides what stays in memory. Quit other apps first."""
from __future__ import annotations

import hashlib
import json
import re
import statistics
import time
from pathlib import Path

from bench_engine import WAL, chat, close, engine_command, launch, power, result_path

ORDER = ("stock", "nonos", "nonos", "stock")
SWITCH = {"stock": "0", "nonos": "1"}            # LLAMA_MOE_FOLLOW
ANSWER_TOKENS = 384
WARM_UP_TOKENS = 96
MAX_COOLING_SECONDS = 240
CODE = ("Write a Python class for an LRU cache with a time to live per entry, thread safe, with type hints and unittest "
        "tests for expiry, eviction order and concurrent access. Code only.")


def cool_down() -> str:
    """Waits for a cool Mac, for a limited time. Returns the thermal state the run starts in."""
    end = time.time() + MAX_COOLING_SECONDS
    while (power.thermal_level() or 0) > 0 and time.time() < end:
        time.sleep(5)
    return power.THERMAL_NAMES[power.thermal_level() or 0]


def one_run(command: list[str], rule: str, log: Path, tokens: int) -> dict:
    """Speeds, cache hits and a hash of the text, with the engine freshly started under `rule`."""
    thermal = cool_down()
    server = launch(command, log, LLAMA_MOE_FOLLOW=SWITCH[rule])
    try:
        chat("Explain how a lighthouse keeper prepares for a storm.", min(WARM_UP_TOKENS, tokens))
        prose, code = (chat(prompt, tokens, **{"speculative.n_max": 3, "cache_prompt": False}) for prompt in (WAL, CODE))
    finally:
        close(server)                            # the engine prints its cache statistics when it stops
    hits = re.findall(r"ubatch <= 8: .*hit rate = ([\d.]+)%", log.read_text(errors="replace"))
    text = "".join(answer["choices"][0]["message"]["content"] for answer in (prose, code))
    return {"rule": rule, "prose_tok_s": round(prose["timings"]["predicted_per_second"], 2),
            "code_tok_s": round(code["timings"]["predicted_per_second"], 2), "thermal": thermal,
            "hit_percent": float(hits[-1]) if hits else None, "text_sha256": hashlib.sha256(text.encode()).hexdigest()}


def compare(command: list[str], out: Path, tokens: int = ANSWER_TOKENS) -> list[dict]:
    runs = []
    for number, rule in enumerate(ORDER, 1):
        runs.append(one_run(command, rule, out.with_name(f"{out.name}-{number}-{rule}.log"), tokens))
        print(runs[-1], flush=True)
    return runs


def report(runs: list[dict]) -> str:
    """The runs as a table, and the overall difference. Says so when the texts differ."""
    lines = ["| rule | prose tok/s | code tok/s | experts found in the cache, % |", "|---|---|---|---|"]
    mean = {}
    for rule in SWITCH:
        mine = [run for run in runs if run["rule"] == rule]
        mean[rule] = statistics.mean(run[key] for run in mine for key in ("prose_tok_s", "code_tok_s"))
        cells = (" and ".join(str(run[key]) for run in mine) for key in ("prose_tok_s", "code_tok_s", "hit_percent"))
        lines.append(f"| {rule} | " + " | ".join(cells) + " |")
    same = len({run["text_sha256"] for run in runs}) == 1
    return "\n".join([*lines, "", f"nonos against stock: {100 * (mean['nonos'] / mean['stock'] - 1):+.1f}%",
                      "Every run wrote the same text." if same else
                      "WARNING: the runs wrote different text, so this comparison does not count."])


def main() -> None:
    command, res = engine_command()
    out = result_path("eviction", res)
    res["runs"] = compare(command, out)
    out.with_suffix(".json").write_text(json.dumps(res, indent=1) + "\n")
    print(f"\n{report(res['runs'])}\n\nsaved {out.with_suffix('.json')}")


if __name__ == "__main__":
    main()
