"""`ggfat speed --long`: one prompt of about 125,000 tokens, as the 180B reads it now and in bigger chunks whose attention works in groups.

Three lines of it hold a number each, near its start, its middle and its end, and the question asks for them: a way that reads fast and
loses the prompt shows. About 20 minutes a run on a MacBook Air M5, by what 12,000 tokens took there."""
from __future__ import annotations

import json
import re
import urllib.request
from pathlib import Path

import engine
import swap
import tuned

CONTEXT, TOKENS, WRITES, LONGEST_READ = 131072, 125_000, 120, 4 * 3600
GROUP, SAYS = "LLAMA_QSA_GROUP", "nonos_qsa:"     # the switch, and what an engine that has it says
SET, CHANGED = "long prompts are read in chunks of {} tokens", "nonos_read: a long prompt"      # said when the engine has loaded, and when it does so
BUILD = "Build the new one with engine/build.sh, then run this again."
WAYS = {"as it is now": None, "chunks of 8192 in groups": 8192}
NUMBERS = {"north": 4183, "middle": 7526, "south": 2967}
ASK = "Three lines of this text say how many boats lie in a harbour: the north, the middle and the south harbour. Write the three numbers, then say in two sentences what the code does."
ROOT = Path(__file__).resolve().parent.parent


def tokens_in(text: str, port: int) -> int:
    request = urllib.request.Request(f"http://127.0.0.1:{port}/tokenize", json.dumps({"content": text}).encode(), {"content-type": "application/json"})
    with urllib.request.urlopen(request, timeout=300) as reply:
        return len(json.load(reply)["tokens"])


def text_of(tokens: int, count) -> str:
    """GGFAT's own code, as many tokens of it, with the three numbers in it."""
    code = "\n\n".join(p.read_text() for folder in ("server", "scripts") for p in sorted((ROOT / folder).glob("*.py")))
    length = int(len(code) * tokens / count(code))
    if length > len(code):
        raise SystemExit(f"There is not enough text here for {tokens} tokens.")
    places = {"north": 0.03, "middle": 0.5, "south": 0.97}
    for name, place in sorted(places.items(), key=lambda p: -p[1]):
        at = code.index("\n", int(length * place))
        code = f"{code[:at]}\n# In the {name} harbour lie {NUMBERS[name]} boats.{code[at:]}"
    return code[:length]


def must_say(log: Path, words: str, else_: str) -> None:
    if words not in log.read_text(errors="replace"):
        raise SystemExit(else_)


def measure(bench, key: str, folder: Path, runs: int = 1) -> list[dict]:
    """A new engine for every run. `bench` is speed.py."""
    now = bench.BACKEND.command(key)
    now[now.index("--port") + 1] = str(bench.PORT)
    if int(now[now.index("-c") + 1]) < CONTEXT:
        raise SystemExit(f"This needs the long context: NONOS_LOCAL_CONTEXT={CONTEXT} ggfat speed --long")
    rows, text = [], ""
    for n, way in enumerate(bench.in_turn(list(WAYS), runs), 1):
        chunk, switches = WAYS[way], tuned.switches(key)
        command = engine.in_big_chunks(now, chunk) if chunk else now
        if chunk:
            switches = {**switches, **engine.big_reads(bench.usual_chunk(key)), GROUP: str(bench.IN_GROUPS)}
        size = int(command[command.index("-ub") + 1])
        log, start_c, before = folder / f"{key}-long-{n}.log", bench.cool_down(), swap.used_gb()
        with bench.started(key, command, log, switches):
            must_say(log, SET.format(size), f"This engine is not set to read a long prompt in chunks of {size}. {BUILD}")       # before the long wait, not after it
            if chunk:
                must_say(log, SAYS, f"This engine cannot read in groups yet. {BUILD}")
            text = text or text_of(TOKENS, lambda t: tokens_in(t, bench.PORT))
            ask, heat = bench.as_chat(key, f"{text}\n\n{ASK}", WRITES), bench.power.thermal_level()
            answer = swap.unless_it_grows(lambda ask=ask: bench.post(ask, LONGEST_READ))
        t, said = answer["timings"], answer["choices"][0]["message"]["content"]
        rows.append({"way": way, "read": t["prompt_n"], "read_s": t["prompt_ms"] / 1000, "wrote_tok_s": t["predicted_per_second"],
                     "chunk": size, "found": sum(bool(re.search(rf"\b{n}\b", said.replace(",", ""))) for n in NUMBERS.values()),
                     "heat": [heat, bench.power.thermal_level()], "start_C": start_c, "charger": bool((bench.power.read() or {}).get("on_ac")),
                     "swap_grew_gb": round(swap.used_gb() - before, 2), "time": bench.where_time_goes(log.read_text(errors="replace")), "answer": said})
        (folder / "long.json").write_text(json.dumps(rows, indent=1))
        must_say(log, CHANGED, f"The engine had no memory for chunks of {size}, so this run does not count. What it said is in {log}")
        print(f"  {n}: {way}, {rows[-1]['read']} tokens in {rows[-1]['read_s']:.0f} s", flush=True)
    return rows


def table(rows: list[dict]) -> str:
    lines = [f"{'':26}{'chunk':>6}{'tokens':>8}{'seconds':>9}{'tok/s':>8}{'then writes':>13}{'numbers found':>15}{'swap GB':>9}"]
    for r in rows:
        lines.append(f"{r['way']:26}{r['chunk']:6}{r['read']:8}{r['read_s']:9.0f}{r['read'] / r['read_s']:8.1f}{r['wrote_tok_s']:13.1f}{r['found']:>10} of {len(NUMBERS)}{r['swap_grew_gb']:+9.2f}")
    return "\n".join(lines)
