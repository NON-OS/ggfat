"""`ggfat speed --short`: prompts of 20 to 300 tokens, each about something else, with and without their experts staying in the cache.

A prompt of more than 32 tokens reads its experts into memory of its own, so its answer reads them from the SSD once more."""
from __future__ import annotations

import json
import re
import statistics
import time
from pathlib import Path

import tuned

KEEP = "LLAMA_MOE_KEEP_PROMPT"      # a prompt of up to this many tokens leaves its experts in the cache
KNOWS = "nonos_keep_prompt"         # what an engine that has the switch says
WAYS = {"as it is now": {}, "experts kept": {KEEP: "256"}}
WRITES = 80
SERVER = Path(__file__).resolve().parent.parent / "server"
# name, a file of this repository to quote from, and how many characters of it
QUESTIONS = (("a line", "power.py", 0), ("a paragraph", "chip.py", 130), ("half a page", "engine.py", 450), ("a page", "tuned.py", 900))


def question(file: str, chars: int) -> str:
    if not chars:
        return "Name three rivers in Peru and where each of them ends."
    return f"What is this about, and what would you change?\n\n{(SERVER / file).read_text()[:chars]}"


def measure(bench, key: str, folder: Path, runs: int = 3) -> list[dict]:
    """A new engine for every run, so each starts with what its warm-up left in the cache. `bench` is speed.py."""
    command = bench.BACKEND.command(key)
    command[command.index("--port") + 1] = str(bench.PORT)
    rows = []
    for n, way in enumerate(bench.in_turn(list(WAYS), runs), 1):
        if n > 1:
            time.sleep(bench.RECORD_REST)
        bench.cool_down()
        log = folder / f"{key}-short-{n:02d}.log"
        # leaning makes an answer depend on what is in the cache, and that is what differs here
        switches = {**tuned.switches(key), tuned.LEAN: "0", tuned.NEED: "0", **WAYS[way]}
        with bench.started(key, command, log, switches):
            for name, file, chars in QUESTIONS:
                heat = bench.power.thermal_level()
                answer = bench.post(bench.as_chat(key, question(file, chars), WRITES))
                t = answer["timings"]
                rows.append({"run": n, "way": way, "prompt": name, "read": t["prompt_n"], "read_ms": t["prompt_ms"], "wrote": t["predicted_n"], "wrote_ms": t["predicted_ms"],
                             "heat": [heat, bench.power.thermal_level()], "answer": answer["choices"][0]["message"]["content"]})
        said = log.read_text(errors="replace")
        if KEEP in WAYS[way] and KNOWS not in said:
            raise SystemExit("This engine cannot keep the experts of a prompt yet. Build the new one with engine/build.sh, then run this again.")
        rows[-1]["time"] = bench.where_time_goes(said)
        rows[-1]["cache"] = re.findall(r"llama_moe_cache: (ubatch .*|large batches: .*)", said)       # with how many MiB came from the SSD
        (folder / "short.json").write_text(json.dumps(rows, indent=1))
        print(f"  {n}: {way}, " + ", ".join(f"{r['read']} tokens in {r['read_ms'] / 1000:.1f} s" for r in rows if r["run"] == n) + f"\n      {rows[-1]['time']}", flush=True)
    return rows


def table(rows: list[dict]) -> str:
    """The middle run of each, and every run beside it."""
    lines = [f"{'':14}{'':14}{'tokens':>7}{'reading s':>11}{'writing s':>11}{'both s':>8}   every run"]
    for name, _, _ in QUESTIONS:
        said = {}
        for way in WAYS:
            these = [r for r in rows if r["prompt"] == name and r["way"] == way]
            if not these:
                continue
            said[way] = {r["answer"] for r in these}
            both = [(r["read_ms"] + r["wrote_ms"]) / 1000 for r in these]
            read, wrote = (statistics.median(r[k] for r in these) / 1000 for k in ("read_ms", "wrote_ms"))
            lines.append(f"{name:14}{way:14}{these[0]['read']:7}{read:11.2f}{wrote:11.2f}{statistics.median(both):8.2f}   {', '.join(f'{b:.2f}' for b in both)}")
        if len(set().union(*said.values())) > 1:
            lines.append(f"{name}: the answers were not all the same, so these times are not about the same work")
    return "\n".join(lines)
