#!/usr/bin/env python3
"""Compares ways to draft ahead for the models on this computer: how you run them now against a DFlash2 helper model.

    ggfat speed                 both models, with whatever helpers are on the disk
    ggfat speed qwen38fn        only the 180B
    ggfat speed --quick         three runs in all: how it is now, the most promising setup, and how it is now again
    ggfat speed --gpu           less than a minute, no model: the ways this GPU can unpack an expert, and whether they compute right
    ggfat speed --engine        the 180B only: reading experts from the SSD before a layer asks for them
    ggfat speed --context       the 35B only: what its 128k context costs, against 32k
    ggfat speed --record        the 180B with the helper that is fastest at code edits, experts read ahead, leaning toward experts in memory, and long copies
    ggfat speed --record --handover   only the fast mode of bench/2026-12-31, with and without sending a layer to the GPU before its experts are in
    ggfat speed --record --pauses     what shortens the GPU's waits for the processor, each with and without: about an hour with --runs 3
    ggfat speed --record qwen4u the 35B on the NØNOS engine, with its helper, and stopping guesses in time
    ggfat speed --record qwen4u --lighter FILE   the 35B with and without some tables in a lighter format, a file that engine/lighter.cpp writes
    ggfat speed --answers --lighter FILE   whether the 35B still solves 30 short coding tasks with those lighter tables
    ggfat speed --prompt        how fast the 180B reads a prompt of about 12,000 tokens, with the SSD reading ahead and in much bigger chunks
    ggfat speed --prompt --groups   the same in chunks that only fit a long context when its sparse attention works through them in groups
    ggfat speed --short         how long the 180B needs for short prompts and the answers to them, with and without their experts kept in memory
    NONOS_LOCAL_CONTEXT=131072 ggfat speed --long   how fast the 180B reads 125,000 tokens, now and in bigger chunks that work in groups
    ggfat speed --after         why the 180B writes slowly after a long prompt: the heat of reading it, the length, or wasted guesses
    ggfat speed --where         which operations of the 180B the GPU spends its time on
    ggfat speed --where qwen4u  the same for the 35B
    ggfat speed --where --prompt the same while the 180B reads the long prompt of --prompt in its biggest chunks
    ggfat speed --swings        the 180B answers one question ten times: how even its speed is, and what the chip did
    ggfat speed --hot           the 180B as a day of work finds it: a warm computer and a page of text to read first, with ways to spend less power
    ggfat speed --use           run with the fastest setup of the last measurement from now on
    ggfat speed --use --lean    the same, and also allow leaning toward experts in memory: as good on test text, but some words differ
    ggfat speed --reset         back to the normal settings

Measuring changes no settings and downloads nothing. It unloads the dashboard's model first, unless a task is running.
Every setup answers the same prompts at temperature 0, in order and then in reverse, and each run waits until the
GPU is as cool as it was before the first one, which needs macmon (`brew install macmon`). J/token is what the whole computer draws, screen included; it needs a Mac that runs on its battery. The table, the raw numbers and the engine's logs are kept in the bench folder next to your models."""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

DASHBOARD = f"http://127.0.0.1:{os.environ.get('NONOS_LOCAL_PORT', '7777')}"


def dashboard(path: str, body: dict | None = None) -> dict | None:
    """An answer of the running dashboard. None when there is none."""
    request = urllib.request.Request(DASHBOARD + path, None if body is None else json.dumps(body).encode(),
                                     {"content-type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=60) as reply:
            return json.load(reply)
    except (OSError, ValueError):
        return None


running = dashboard("/api/status")
if running and Path(running.get("sandbox", "")).name == "workspace":      # the models are where the dashboard has them
    os.environ["NONOS_LOCAL_HOME"] = str(Path(running["sandbox"]).parent)
# `ggfat speed` starts this with -I, which leaves the folder of this file out
sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent / "server")]
import chip
import cool_start
import engine
import power
import run_facts
import speed_answers
import speed_long
import speed_short
import swap
import tuned
from backend import BACKEND
from config import HOME, MODELS
from sysinfo import model_server_on, other_model_servers

PORT = 8899
NOW = "as it is now"
# What `--engine` compares: how many experts of the next layer the engine reads before that layer asks for them.
# A wrong guess costs a read; none may change an answer
SWITCHES = {f"early {n}": {"LLAMA_MOE_EARLY": str(n)} for n in (4, 8, 12)}
# what `--record` tries. Leaning toward experts already in memory changes the answers, so `--use` keeps it only with `--lean`
# the GPU starts on a layer while the rest of it is still being written out, and on the experts in memory before the CPU has seen the picks
SOON = {"LLAMA_METAL_CHUNK": "32", "LLAMA_MOE_QUEUE": "1"}
BEST = {tuned.LEAN: "6.4", tuned.PROTECT: "4", **SOON}         # the fastest one of 31 December, see bench/2026-12-31
RECORD = {"helper, lean 6.4, copies": BEST,
          "helper while 30% sure of all, lean 6.4, copies": {**BEST, tuned.JOINT: "0.3"},
          "helper while 30% sure of all, lean 6.4, steady copies": {**BEST, tuned.JOINT: "0.3", tuned.COPY: "1"}}
# `--record --handover`: the fast mode with and without the rest of a layer waiting on the GPU for its experts
HANDOVER = "LLAMA_MOE_HANDOVER"
GATE = {**BEST, tuned.JOINT: "0.3"}
GATED = {"helper while 30% sure of all, lean 6.4, copies": GATE,
         "helper while 30% sure of all, lean 6.4, sent ahead, copies": {**GATE, HANDOVER: "1"}}
# `--record --pauses`: each thing that shortens the time the GPU waits for the processor, with and without, in the setup that guesses
# while it is sure. A pass there has another size nearly every time, and the graph of another size has to be built first
KEPT = "LLAMA_GRAPH_KEEP"     # how many graphs of small passes stay built. 16 hold every size up to the 13 tokens of a copy
PAUSES = {"helper while 30% sure of all, lean 6.4, copies": GATE,
          "helper while 30% sure of all, lean 6.4, graphs kept, copies": {**GATE, KEPT: "16"},
          "helper while 30% sure of all, lean 6.4, sent ahead, copies": {**GATE, HANDOVER: "1"},
          "helper while 30% sure of all, lean 6.4, graphs kept, sent ahead, copies": {**GATE, KEPT: "16", HANDOVER: "1"}}
# `--record qwen4u --lighter FILE`: the 35B with some of its tables in a lighter format, see research/lighter-tables
OURS, LIGHTER = "our engine", "our engine, lighter tables"
# what an engine that knows a switch says in its log
SAYS = {"LLAMA_MOE_EARLY": ("read early:", "read ahead"), HANDOVER: ("hand-over:", "send a layer ahead of its experts"),
        KEPT: ("nonos_graphs:", "keep graphs")}
# the same for the 35B, which is whole in memory: there is nothing to lean toward, but the engine's other gains may serve it too.
# These run on the NØNOS engine and not on the llama.cpp it uses now
WHOLE = {"our engine": {"LLAMA_METAL_CHUNK": "32"},
         "our engine, guesses from 98,304 words": {"LLAMA_METAL_CHUNK": "32", tuned.WORDS: "98304"},
         "our engine, helper": {"LLAMA_METAL_CHUNK": "32"},
         "our engine, helper while 30% sure of all": {"LLAMA_METAL_CHUNK": "32", tuned.JOINT: "0.3"},
         "our engine, helper while 30% sure of all, steady copies": {"LLAMA_METAL_CHUNK": "32", tuned.JOINT: "0.3", tuned.COPY: "1"}}
# how the GPU unpacks the 1 and 2-bit formats most of the 180B's experts are in. The sums are rounded in another order, so a word can differ
IQ = {"0": "as it was", "1": "16 lanes a row, so that none idles", "2": "four weights at a time", "3": "both"}
RECORD_REST = 120             # seconds before each setup: a chip that got hot stays slow for a while after it has cooled
# text that repeats the prompt is taken over 12 tokens at a time: with the last one that makes 13 a pass, and the 130 experts they can
# need in one layer fit in the expert cache of a computer with 24 GB. A copy starts after 8 tokens that match
COPIES = ["--spec-ngram-simple-size-n", "8", "--spec-ngram-simple-size-m", "12"]
# a model that is whole in memory has no such limit, so it copies as much at a time as llama.cpp does by itself
LONG_COPIES = ["--spec-ngram-simple-size-n", "12", "--spec-ngram-simple-size-m", "48"]
PROMPT_CHARS = 48_000
# way, tokens per chunk, GB of expert cache while reading. A chunk reads every expert once however long it is, so a chunk
# eight times as long reads the SSD an eighth as often. It needs room to work in, which the expert cache can lend: it hardly helps a prompt
# The engine takes the room when a long prompt comes and gives it back before it writes, so writing keeps the whole cache
SMALL = 1024                  # tokens a chunk, to compare the big ones with
READING = (("chunks of 1024", 0, 0), ("chunks of 8192", 8192, 3))
# With 128k of context the biggest of these would need 3.5 GB more without groups, see research/chunk-memory
GROUP, IN_GROUPS = "LLAMA_QSA_GROUP", 1024
GROUPED = (("chunks of 4096", 4096, 3), ("chunks of 4096 in groups", 4096, 3), ("chunks of 8192 in groups", 8192, 3), ("chunks of 12288 in groups", 12288, 1))
SHORT = "32k context"
KIND = "draft-dflash"          # runs every helper of the DFlash family: the engine reads from the file which one it is
STREAMED = ("qwen38fn", "qwen38q2")      # the 180B in its two formats
BIG = r"(?:flash-?next|qwen-?3\.?8|qwen38fn)"
HELPERS = {**dict.fromkeys(STREAMED, re.compile(BIG + r".*dflash", re.I)), "qwen4u": re.compile(rf"^(?!.*{BIG}).*(?:35b|qwen-?4).*dflash", re.I)}
LOOK_IN = (HOME, Path.home() / "Code", Path.home() / "Downloads", Path.home() / "Desktop", Path.home() / "models",
           Path.home() / ".cache/huggingface", Path.home() / "Library/Caches/llama.cpp")
SKIP = {".git", "node_modules", "Library", ".Trash", "target", "workspace"}
AHEAD = (3, 7)              # a fixed number of tokens guessed ahead
SURE = (0.4, 0.6, 0.8)      # or up to 7, stopping at the first one the helper gives less than this chance
QUICK = (NOW, "early 8", "helper, 60% sure")      # what `--quick` keeps, or everything when there is nothing to compare with
# what `--hot` compares. A warm Mac without a fan gives the chip about 10 watts instead of 17, so there the way that needs
# the least energy a token is the fastest. The engine's threads spin while they wait for work, and what the processor draws the GPU
# does not get: the quiet ways let them sleep. The small cores gained nothing on 31 December and are not tried any more
SLEEP, FEWER = ["--poll", "0"], ["--poll", "0", "--threads", "1"]
WARM = {NOW: ([], {}), "threads sleep": (SLEEP, {}), "one thread": (FEWER, {}), "queued": ([], SOON)}
# the setup that wrote 38 tok/s on a cool Mac, only with the helper on the disk
# the first one picks the experts as the model does, so it can become the normal setup where it is faster
EXACT = {**SOON, tuned.JOINT: "0.3"}
FAST = {"helper, exact": ([], EXACT), "fast mode": ([], BEST)}
HEAT_SECONDS, HOT = 300, 2              # it writes until macOS calls the chip hot, or for this long
PAGE_CHARS, PAGE_TOKENS = 12_000, 300
ANSWERS, RESTS_BEFORE, REST_SECONDS = 10, 7, 60      # what `--swings` asks
LOAD_SECONDS = 900
GAIN = 1.05                   # a setup must be this much faster than the present one to be worth a change
STEADY = 1.12                 # rounds of the same setup may differ by this much
LOSS = 0.9                    # and may not make any kind of work slower than this
SOURCE = '''class Order:
    """The lines of one order, and what they cost."""

    def __init__(self, customer: str) -> None:
        self.customer = customer
        self.lines: list[dict] = []

    def add(self, name: str, price: float | None, count: int = 1) -> None:
        if count < 1:
            raise ValueError("count must be at least 1")
        self.lines.append({"name": name, "price": price, "count": count})

    def remove(self, name: str) -> None:
        self.lines = [line for line in self.lines if line["name"] != name]

    def total(self) -> float:
        return sum(line["price"] * line["count"] for line in self.lines)

    def summary(self) -> str:
        rows = [f"{line['count']} x {line['name']}" for line in self.lines]
        return f"{self.customer}: " + ", ".join(rows)
'''
PROMPTS = {
    "code": "Write a Python class LRUCache with get, put, delete, a size limit and a time to live per entry, with docstrings and type hints.",
    "tests": "Write unittest tests in Python for a function parse_duration(text) that turns '1h30m' into seconds. Cover bad input too.",
    "edit": "Give me this file back in full with one change: total() must skip lines whose price is None.\n\n```python\n" + SOURCE + "```",
    "prose": "Explain in plain words how a refrigerator moves heat, and why its back is warm.",
}


def find_helper(key: str) -> Path | None:
    """The smallest helper model for `key` on the disk: a smaller one leaves more memory for the model itself."""
    found = set()
    for base in LOOK_IN:
        for folder, folders, names in os.walk(base):
            folders[:] = [f for f in folders if f not in SKIP]
            found |= {Path(folder) / n for n in names if n.endswith(".gguf") and HELPERS[key].search(f"{Path(folder).name}/{n}")}
    return min(found, key=lambda p: p.stat().st_size, default=None)


def setups(key: str, helper: Path | None) -> dict[str, list[str]]:
    """Every way to compare. The helper takes the place of the present draft model; guessing from repeated text stays on."""
    now = BACKEND.command(key)
    now[now.index("--port") + 1] = str(PORT)
    plain = tuned.without_drafting(now)
    kinds = now[now.index("--spec-type") + 1].split(",") if "--spec-type" in now else []
    kind = ",".join([KIND, *(k for k in kinds if k.startswith("ngram"))])
    ways = {"no drafting": plain, NOW: now}
    for n in AHEAD if helper else ():
        ways[f"helper, {n} ahead"] = [*plain, "-md", str(helper), "--spec-type", kind, "--spec-draft-n-max", str(n)]
    for chance in SURE if helper else ():
        ways[f"helper, {chance:.0%} sure"] = [*ways[f"helper, {max(AHEAD)} ahead"], "--spec-draft-p-min", str(chance)]
    return ways


def with_copies(command: list[str], sizes: list[str] = COPIES) -> list[str]:
    out = [*command, *sizes]
    kind = out.index("--spec-type") + 1
    if "ngram-simple" not in out[kind]:
        out[kind] += ",ngram-simple"
    return out


def short_context(command: list[str]) -> list[str]:
    """The same command with a 32k context stored at full precision, as computers with less memory run it."""
    out = list(command)
    for flag in ("-ctk", "-ctv"):
        if flag in out:
            del out[out.index(flag):out.index(flag) + 2]
    out[out.index("-c") + 1] = "32768"
    return out


def other_answers(results: dict[str, list[dict]]) -> list[str]:
    """The setups that wrote something else than the present one did. For the engine's switches that is a bug."""
    said = {(r["prompt"], r.get("sha")) for r in results.get(NOW, [])}
    return [way for way, rows in results.items() if any((r["prompt"], r.get("sha")) not in said for r in rows)]


def speeds(rows: list[dict]) -> dict[str, float]:
    return {p: statistics.mean(v) for p in PROMPTS if (v := [r["tok_s"] for r in rows if r["prompt"] == p])}


def fastest(results: dict[str, list[dict]]) -> str:
    """The setup to use here: clearly faster than the present one over all, and slow at nothing."""
    now = speeds(results.get(NOW, []))
    if len(now) < len(PROMPTS):
        return NOW
    best, best_speed = NOW, statistics.mean(now.values()) * GAIN
    for way, rows in results.items():
        here = speeds(rows)
        if len(here) < len(PROMPTS) or any(here[p] < now[p] * LOSS for p in PROMPTS):
            continue
        if (speed := statistics.mean(here.values())) > best_speed:
            best, best_speed = way, speed
    return best


def usual_chunk(key: str) -> int:
    """The chunk the model reads everything but a long prompt in: a smaller one with a longer context, whose memory is tighter."""
    args = MODELS[key]["args"]
    return int(args[args.index("-ub") + 1])


def in_turn(ways: list[str], runs: int) -> list[str]:
    """Every setup `runs` times, each round in the other direction, so that a chip that gets hotter does not favour one of them."""
    return [way for n in range(runs) for way in (ways if n % 2 == 0 else reversed(ways))]


def slow_start(rows: list[dict]) -> bool:
    """Whether the first round of a setup was clearly slower than its second. Seen twice on one Mac, cause not known."""
    first, second = rows[:len(PROMPTS)], rows[len(PROMPTS):]
    return bool(first and second) and statistics.mean(r["tok_s"] for r in second) > STEADY * statistics.mean(r["tok_s"] for r in first)


def doubt(results: dict[str, list[dict]]) -> str:
    """Why these numbers cannot decide anything. A hot or busy machine halves the speed of whatever runs at that moment."""
    if why := cool_start.uneven([r for rows in results.values() for r in rows]):
        return why
    rows = results.get(NOW, [])
    rounds = [statistics.mean(r["tok_s"] for r in rows[i:i + len(PROMPTS)]) for i in range(0, len(rows), len(PROMPTS))]
    if len(rounds) < 2:
        return "the present setup ran only once, so a slow moment of the machine would look like a gain"
    if max(rounds) > STEADY * min(rounds):
        return f"the present setup itself went from {rounds[0]:.1f} to {rounds[-1]:.1f} tok/s: the machine was hot or busy during a run"
    return ""


def use(lean: bool = False) -> None:
    """Switches the fastest setup of the newest measurement on. `lean` also allows the ones that change some words of the answers."""
    kept = sorted((HOME / "bench").glob("draft-*/results.json"), reverse=True)
    if not kept:
        raise SystemExit("Nothing measured yet: run `ggfat speed` first.")
    for key, seen in json.loads(kept[0].read_text()).items():
        rows = {way: r for way, r in seen["rows"].items() if way != SHORT}      # how long the context is, is not a way to draft
        if "switches" in seen:
            rows = {way: r for way, r in rows.items() if way not in other_answers(rows)}
        # a setup with a switch that may not be kept was not measured without it. NEED never is: it misspelt a word on 31 December
        rows = {way: r for way, r in rows.items() if set((seen.get("env") or {}).get(way, {})) <= {*tuned.SWITCHES, *([tuned.LEAN, tuned.PROTECT] if lean else [])}}
        # only the drafting and the switches are kept, not another program to run the model with
        programs = {way: command[0] for way, command in (seen.get("commands") or {}).items()}
        rows = {way: r for way, r in rows.items() if programs.get(way) == programs.get(NOW)}
        if why := doubt(rows):
            print(f"{MODELS[key]['label']}: nothing changed, {why}. Measure again")
            continue
        best, now = fastest(rows), speeds(rows.get(NOW, []))
        if best == NOW:
            print(f"{MODELS[key]['label']}: nothing clearly faster was measured, so it stays as it is")
            continue
        speed, was = statistics.mean(speeds(rows[best]).values()), statistics.mean(now.values())
        if "switches" in seen:
            tuned.keep(key, speed, was, env=seen["switches"][best])
        else:
            command = seen["commands"][best]
            env = (seen.get("env") or {}).get(best)
            tuned.keep(key, speed, was, args=command[len(tuned.without_drafting(command)):], **({"env": env} if env else {}))  # setups() puts the drafting last
        print(f"{MODELS[key]['label']}: {best}, {was:.1f} -> {speed:.1f} tok/s from the next time it loads")


def gpu(say=print) -> str:
    """Times the ways the engine can unpack an expert, twice each and the last one first the second time. The fastest that computes right."""
    program = HOME / "engine" / "bin" / "skip_bench"
    if not program.exists():
        raise SystemExit("Build the engine first: engine/build.sh (on a Mac)")
    took = {}
    for way in (*IQ, *reversed(IQ)):
        done = subprocess.run([str(program)], env={**os.environ, tuned.UNPACK: way}, capture_output=True, text=True, timeout=300)
        ms = re.search(r"every expert, one pass +([\d.]+) ms", done.stdout)
        if done.returncode or not ms:
            raise SystemExit("The test did not run:\n" + "\n".join((done.stderr or done.stdout).splitlines()[-6:]))
        if "fine" not in done.stdout:
            say(f"{IQ[way]}: WRONG RESULTS, not used")
            took[way] = [float("inf")]
        else:
            took.setdefault(way, []).append(float(ms[1]))
    old = statistics.mean(took["0"])
    for way, ms in took.items():
        say(f"{IQ[way]}: {statistics.mean(ms):.1f} ms ({', '.join(f'{x:.1f}' for x in ms)}), {old / statistics.mean(ms):.2f}x")
    best = min(took, key=lambda way: statistics.mean(took[way]))
    if took[best] == [float("inf")]:
        raise SystemExit("No way computes right: do not use this engine. Go back with llama-server.previous.")
    say(f"fastest: {IQ[best]}")
    return best


def post(body: dict, timeout: int = 600) -> dict:
    request = urllib.request.Request(f"http://127.0.0.1:{PORT}/v1/chat/completions", json.dumps(body).encode(),
                                     {"content-type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as reply:
        return json.load(reply)


COOL = cool_start.CoolStart()


def cool_down() -> float | None:
    return COOL.wait()


@contextlib.contextmanager
def started(key: str, command: list[str], log: Path, switches: dict[str, str] | None = None):
    """The engine, loaded and warm, for as long as the block runs. RuntimeError with its last words when it does not start.
    What it ran with is kept next to its log."""
    environment = {**BACKEND.environment(key), "LLAMA_GPU_TIMING": "1", **(switches or {})}
    log.with_suffix(".facts.json").write_text(json.dumps(run_facts.facts(command, environment), indent=1))
    with log.open("w") as out:
        streams = "--moe-cache-mib" in command
        server = subprocess.Popen([*command, "-lv", "4"] if streams else command, stdout=out, stderr=out, env=environment)
        try:
            until = time.time() + LOAD_SECONDS
            while True:
                if server.poll() is not None or time.time() > until:
                    raise RuntimeError("the engine did not start:\n" + "\n".join(log.read_text(errors="replace").splitlines()[-6:]))
                try:
                    urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=2)
                    break
                except OSError:
                    time.sleep(1)
            engine.warm_up(PORT, key)            # what the dashboard does after loading: it fills the expert cache
            yield
        finally:
            server.terminate()
            try:
                server.wait(30)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()


def swings(key: str, folder: Path) -> list[dict]:
    """The same answer ten times on one loaded model, with a rest before the last three. Only the machine can make them differ."""
    command = BACKEND.command(key)
    command[command.index("--port") + 1] = str(PORT)
    chat = MODELS[key].get("draft", {}).get("chat")
    ask = {"temperature": 0, "cache_prompt": False, "chat_template_kwargs": {"enable_thinking": False}, "max_tokens": 200,
           "messages": [{"role": "user", "content": PROMPTS["code"]}], **({"speculative.n_max": chat} if chat and not tuned.drafting(key) else {})}
    rows = []
    if not shutil.which("macmon"):
        print("  no clocks and temperatures: they need macmon (`brew install macmon`)")
    cool_down()
    with started(key, command, folder / f"{key}-swings.log"):
        watch = chip.Watch()
        try:
            for n in range(ANSWERS):
                if rested := n == RESTS_BEFORE:
                    time.sleep(REST_SECONDS)
                watch.take()
                answer = post(ask)
                rows.append({"tok/s": answer["timings"]["predicted_per_second"], **watch.take(), "heat": power.thermal_level(), "rested": rested,
                             "at": time.strftime("%H:%M:%S"), "sha": hashlib.sha256(answer["choices"][0]["message"]["content"].encode()).hexdigest()[:16]})
                print(f"  {n + 1}/{ANSWERS}: {rows[-1]['tok/s']:.1f} tok/s", flush=True)
        except KeyboardInterrupt:
            print("\nStopped.")
        finally:
            watch.close()
            (folder / "swings.json").write_text(json.dumps(rows, indent=1))
    return rows


def as_chat(key: str, content: str, tokens: int, **more: object) -> dict:
    """A question as the chat page asks it, but always answered the same way."""
    ahead = MODELS[key].get("draft", {}).get("chat")
    return {"temperature": 0, "cache_prompt": False, "chat_template_kwargs": {"enable_thinking": False}, "max_tokens": tokens,
            "messages": [{"role": "user", "content": content}], **({"speculative.n_max": ahead} if ahead and not tuned.drafting(key) else {}), **more}


def long_question(ask: str = "Say in five sentences what this code does.") -> str:
    text = "\n\n".join(p.read_text() for p in sorted(Path(chip.__file__).parent.glob("*.py")))[:PROMPT_CHARS]
    return f"{text}\n\n{ask}"


def after(key: str, folder: Path) -> list[dict]:
    """Writing before and after one long prompt on one loaded engine, changing one thing at a time."""
    command = BACKEND.command(key)
    command[command.index("--port") + 1] = str(PORT)
    again = as_chat(key, long_question(), 120, cache_prompt=True)      # only the first one reads the prompt
    other = as_chat(key, long_question("Name the three parts of this code that are most likely to break, and why."), 120, cache_prompt=True)
    steps = (("short prompt", as_chat(key, PROMPTS["prose"], 120), True), ("long prompt, right after reading", again, False),
             ("another question about it, cool", other, True),      # its experts are not in memory yet, unlike those of the row below
             ("the first question again, cool", again, True), ("the same, 6 guesses", {**again, "speculative.n_max": 6}, True))
    rows, log = [], folder / f"{key}-after.log"
    with started(key, command, log, tuned.switches(key)):
        watch = chip.Watch()
        try:
            for way, ask, rest in steps:
                if rest:
                    cool_down()
                heat, seen = power.thermal_level(), log.stat().st_size
                watch.take()
                answer = post(ask)
                t = answer["timings"]
                wrote, right = t["predicted_n"], t.get("draft_n_accepted") or 0
                rows.append({"way": way, "read": t["prompt_n"], "tokens": wrote, "tok_s": t["predicted_per_second"], "drafted": t.get("draft_n") or 0, "accepted": right,
                             "pass_ms": t["predicted_ms"] / max(1, wrote - right), "heat": [heat, power.thermal_level()], "chip": watch.take(),
                             "log": [seen, log.stat().st_size], "answer": answer["choices"][0]["message"]["content"]})
                print(f"  {way}: {rows[-1]['tok_s']:.1f} tok/s", flush=True)
                (folder / "after.json").write_text(json.dumps(rows, indent=1))
        except KeyboardInterrupt:
            print("\nStopped.")
        finally:
            watch.close()
    return rows


def hot(key: str, helper: Path | None, folder: Path) -> list[dict]:
    """How fast it writes once the computer is warm, for each way in WARM and FAST. The first way runs again at the end."""
    every = setups(key, helper)
    ways = {**WARM, **(FAST if helper else {})}
    fast = with_copies(every[f"helper, {max(AHEAD)} ahead"]) if helper else []
    page = long_question()[:PAGE_CHARS]
    asks = [as_chat(key, f"{page}\n\n{ask}", PAGE_TOKENS, cache_prompt=True) for ask in ("Explain in detail what this code does.", "Which parts of this code can fail, and how?",
                                                                                                "Add a docstring to the longest function above and write that function out again in full.")]
    rows, warm = [], False
    for n, way in enumerate([*ways, NOW], 1):
        more, switches = ways[way]
        command = fast if way in FAST else every[NOW]
        log = folder / f"{key}-hot-{n}.log"
        try:
            with started(key, [*command, *more], log, {**tuned.switches(key), **switches}), contextlib.ExitStack() as stop:
                watch = chip.Watch()
                stop.callback(watch.close)
                until = time.time() + (0 if warm else HEAT_SECONDS)
                while time.time() < until and (power.thermal_level() or 0) < HOT:
                    post(as_chat(key, PROMPTS["code"], PAGE_TOKENS))
                warm = True
                for number, question in enumerate(asks):
                    # the fast mode has its own number of guesses
                    ask = {k: v for k, v in question.items() if way not in FAST or k != "speculative.n_max"}
                    watch.take()
                    heat = power.thermal_level()
                    answer = post(ask)
                    t = answer["timings"]
                    did, wrote = watch.take(), t["predicted_n"]
                    rows.append({"way": way, "ask": number, "read": t["prompt_n"], "read_s": t["prompt_ms"] / 1000, "tok_s": t["predicted_per_second"], "heat": [heat, power.thermal_level()], "chip": did,
                                 "pass_ms": t["predicted_ms"] / max(1, wrote - (t.get("draft_n_accepted") or 0)), "answer": answer["choices"][0]["message"]["content"]})
                    (folder / "hot.json").write_text(json.dumps(rows, indent=1))
                    print(f"  {n}/{len(ways) + 1} {way}: {rows[-1]['tok_s']:.1f} tok/s", flush=True)
        except KeyboardInterrupt:
            print("\nStopped.")
            break
        except (RuntimeError, OSError) as e:
            print(f"  {way}: {e}", flush=True)
    return rows


def hot_table(rows: list[dict]) -> str:
    names = ("chip W", "cpu W", "gpu W", "gpu MHz", "SSD MB/s")
    lines = [f"{'':19}{'read now':>9}{'seconds':>9}{'tok/s':>7}{'ms a pass':>11}" + "".join(f"{n:>10}" for n in names) + f"{'heat':>8}  answer"]
    first = {}
    for r in rows:
        same = "the same" if first.setdefault(r["ask"], r["answer"]) == r["answer"] else "differs"
        cells = "".join(f"{r['chip'][n]:10.1f}" if n in r["chip"] else f"{'--':>10}" for n in names)
        lines.append(f"{r['way']:19}{r['read']:9}{r['read_s']:9.1f}{r['tok_s']:7.1f}{r['pass_ms']:11.0f}{cells}{r['heat'][0]!s:>4} to {r['heat'][1]}  {same}")
    return "\n".join(lines)


def after_table(rows: list[dict]) -> str:
    lines = [f"{'':36}{'read now':>9}{'tok/s':>7}{'ms a pass':>11}{'guesses right':>15}{'heat':>7}"]
    for r in rows:
        guesses, heat = f"{r['accepted']} of {r['drafted']}", "{} to {}".format(*r["heat"])
        lines.append(f"{r['way']:36}{r['read']:9}{r['tok_s']:7.1f}{r['pass_ms']:11.0f}{guesses:>15}{heat:>7}")
    return "\n".join(lines)


def prompts(key: str, folder: Path, ways: tuple = READING, runs: int | None = None) -> list[dict]:
    """One row per way to read the same long prompt. The first way runs first and last, or every way `runs` times in turn."""
    ask = as_chat(key, long_question(), 120)
    rows = []
    order = in_turn(list(ways), runs) if runs else [*ways, ways[0]]
    for n, (way, chunk, cache) in enumerate(order, 1):
        command = BACKEND.command(key)
        command[command.index("--port") + 1] = str(PORT)
        command = engine.in_big_chunks(command, chunk or SMALL)
        big = engine.big_reads(usual_chunk(key), cache * 1024) if chunk else {engine.READ: "", "LLAMA_MOE_PROMPT_AHEAD": "0"}      # the present setup may have them on
        if ways is GROUPED:
            big[GROUP] = str(IN_GROUPS if way.endswith("in groups") else 0)
        log = folder / f"{key}-prompt-{n}.log"
        try:
            cool_down()
            with started(key, command, log, {**tuned.switches(key), **big}):
                heat = power.thermal_level()
                answer = post(ask)
        except KeyboardInterrupt:
            print("\nStopped.")
            break
        except RuntimeError as e:
            print(f"  {way}: {e}", flush=True)
            continue
        t, said = answer["timings"], log.read_text(errors="replace")
        rows.append({"way": way, "tokens": t["prompt_n"], "seconds": t["prompt_ms"] / 1000, "tok_s": t["prompt_per_second"], "writes": t["predicted_per_second"], "heat": [heat, power.thermal_level()],
                     "changed_ms": [int(ms) for ms in re.findall(r"nonos_read: .* changed in (\d+) ms", said)], "answer": answer["choices"][0]["message"]["content"]})
        print(f"  {n}/{len(order)} {way}: {rows[-1]['tok_s']:.1f} tok/s", flush=True)
        if chunk and len(rows[-1]["changed_ms"]) < 2:
            print("      this engine did not change over for the prompt: build it again (engine/build.sh)", flush=True)
        (folder / "prompt.json").write_text(json.dumps(rows, indent=1))
        if big.get(GROUP, "0") != "0" and "nonos_qsa:" not in said:       # without them the next ways would not fit in memory
            raise SystemExit("This engine cannot read in groups yet. Build the new one with engine/build.sh, then run this again.")
    return rows


def where(key: str, helper: Path | None, folder: Path, reading: bool = False) -> str:
    """The operations the GPU spent most time on while the model wrote one edit, or read the long prompt of --prompt. The 180B leans
    toward experts in memory; a model that is whole in memory has nothing to lean toward and runs as it does now, but on our engine,
    the only one that can tell."""
    streamed = key in STREAMED
    command = setups(key, helper)[f"helper, {max(AHEAD)} ahead" if helper and streamed else NOW]
    if not streamed:
        command = [engine.engine_binary({"engine": "nonos"}), *command[1:]]
    lean = {tuned.LEAN: "0.25"} if streamed else {}
    ask = {"temperature": 0, "cache_prompt": False, "chat_template_kwargs": {"enable_thinking": False}, "max_tokens": 120,
           "messages": [{"role": "user", "content": PROMPTS["edit"]}]}
    if reading:
        _, chunk, cache = READING[-1]
        command, ask = engine.in_big_chunks(command, chunk), as_chat(key, long_question(), 1)
        lean = engine.big_reads(usual_chunk(key), cache * 1024)        # a prompt never leans, and one token keeps writing out of the shares
    log = folder / f"{key}-where.log"
    cool_down()
    with started(key, command, log, {**tuned.switches(key), **lean, "LLAMA_METAL_PROFILE": "1"}):
        post(ask, 3600)
    found = re.findall(r"nonos_prof: (.*)", log.read_text(errors="replace"))
    return "\n".join(found) or "This engine cannot tell: build it again (engine/build.sh)."


def prompt_table(rows: list[dict]) -> str:
    lines = [f"{'':30}{'tokens':>8}{'seconds':>9}{'tok/s':>8}{'then writes':>13}   answer"]
    for r in rows:
        same = "" if r is rows[0] else "the same" if r["answer"] == rows[0]["answer"] else "DIFFERENT"
        lines.append(f"{r['way']:30}{r['tokens']:8}{r['seconds']:9.1f}{r['tok_s']:8.1f}{r['writes']:13.1f}   {same}")
    return "\n".join(lines)


def measure(key: str, command: list[str], extra: dict, tokens: int, *, log: Path, switches: dict[str, str] | None = None) -> list[dict]:
    """One row per prompt. RuntimeError with the engine's last words when it does not start."""
    rows = []
    with started(key, command, log, switches), contextlib.ExitStack() as stop:
        ask = {"temperature": 0, "cache_prompt": False, "chat_template_kwargs": {"enable_thinking": False}, **extra}
        watch = chip.Watch()
        stop.callback(watch.close)
        for name, prompt in PROMPTS.items():
            watch.take()
            heat = power.thermal_level()
            meter = power.EnergyMeter().start()
            answer = post({**ask, "max_tokens": tokens, "messages": [{"role": "user", "content": prompt}]})
            t = answer["timings"]
            energy = meter.stop(t["predicted_n"]) or {}
            battery = power.read()
            charger = bool((battery or {}).get("on_ac"))
            wrote, right = t["predicted_n"], t.get("draft_n_accepted") or 0
            rows.append({"prompt": name, "asked": {**ask, "max_tokens": tokens}, "prompt_tokens": t.get("prompt_n"), "tok_s": t["predicted_per_second"], "tokens": wrote, "drafted": t.get("draft_n") or 0,
                         "accepted": right, "per_pass": wrote / max(1, wrote - right), "heat_before": heat,
                         "watts": energy.get("watts"), "charger": charger, "saver": power.profile(battery, power.low_power_mode()) == "saver",
                         "j_per_token": None if charger else energy.get("j_per_token"),       # on the charger the reading jumps about
                         "sha": hashlib.sha256(answer["choices"][0]["message"]["content"].encode()).hexdigest()[:16],
                         "heat_after": power.thermal_level(), "chip": watch.take(), "answer": answer["choices"][0]["message"]["content"]})
    return rows


def where_time_goes(log: str) -> str:
    """What the engine said when it closed: how busy the GPU was, how long the SSD read, how often an expert was in memory."""
    gpu = re.findall(r"GPU busy [\d.]+ ms of ([\d.]+) ms \(([\d.]+)%\)(?:, ([\d.]+) ms per buffer)?", log)
    fills = re.findall(r"(\d+) layer fills, waiting for the router ([\d.]+) ms, reading experts ([\d.]+) ms", log)
    hits = re.findall(r"ubatch <= 8: .*hit rate = ([\d.]+)%", log)
    if not gpu or not float(gpu[-1][0]):
        return ""
    span = float(gpu[-1][0])
    parts = [f"GPU at work {float(gpu[-1][1]):.0f}% of the time" + (f" at {float(gpu[-1][2]):.2f} ms a step" if gpu[-1][2] else "")]
    if fills:
        parts += [f"SSD reading {100 * float(fills[-1][2]) / span:.0f}%", f"waiting for the router {100 * float(fills[-1][1]) / span:.0f}%"]
    if still := re.findall(r"nonos_gaps: .* still (.*)", log):
        parts.append("GPU still " + ", ".join(f"{long} {100 * float(ms) / span:.0f}%" for long, ms in re.findall(r"(<\d+ us|longer): ([\d.]+) ms", still[-1])))
    for long, ms, rest in re.findall(r"nonos_pauses: (.+?): \d+, ([\d.]+) ms: (.*)", log):
        causes = ", ".join(f"{cause} {100 * float(part) / span:.1f}%" for cause, part in re.findall(r"([a-z][a-z ]*) ([\d.]+) ms", rest))
        parts.append(f"pauses {long} {100 * float(ms) / span:.1f}% ({causes})")
    for kind, tokens, whole, still, ssd in re.findall(r"nonos_passes: (writing|prompt): \d+ passes, ([\d.]+) tokens, ([\d.]+) ms each, GPU at work [\d.]+ ms, still ([\d.]+) ms, ([\d.]+) ms", log):
        parts.append(f"a {kind} pass of {float(tokens):.0f} tokens {float(whole):.0f} ms with the GPU still for {float(still):.0f}, {float(ssd):.0f} of them during a read")
    if early := re.findall(r"read early: .* ([\d.]+)% of the misses", log):
        parts.append(f"{float(early[-1]):.0f}% of the missing ones were read early")
    if hits:
        parts.append(f"{hits[-1]}% of the experts were in memory")
    return ", ".join(parts)


def table(results: dict[str, list[dict]]) -> str:
    lines = [" " * 18 + "".join(f"{p:>8}" for p in PROMPTS) + f"{'all':>8}   tokens per pass   J/token"]
    for way, rows in results.items():
        speed = speeds(rows)
        if not rows:
            lines.append(f"{way:18}  not measured")
            continue
        used = [r["j_per_token"] for r in rows if r.get("j_per_token")]
        joules = f"{statistics.mean(used):7.2f}" if used else f"{'--':>7}"
        cells = "".join(f"{speed[p]:8.1f}" if p in speed else f"{'--':>8}" for p in PROMPTS)
        lines.append(f"{way:18}{cells}{statistics.mean(speed.values()):8.1f}   {statistics.mean(r['per_pass'] for r in rows):15.2f}   {joules}")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("models", nargs="*", help="qwen38fn, qwen4u (default: both, if installed)")
    parser.add_argument("--helper", type=Path, help="the helper model to use, when only one model is tested")
    parser.add_argument("--tokens", type=int, default=300)
    parser.add_argument("--runs", type=int, choices=range(1, 11), metavar="1..10", help="how often each setup runs, in turn")
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--engine", action="store_true")
    parser.add_argument("--gpu", action="store_true")
    parser.add_argument("--record", action="store_true")
    parser.add_argument("--handover", action="store_true")
    parser.add_argument("--pauses", action="store_true")
    parser.add_argument("--lighter", type=Path, help="a file that engine/lighter.cpp made from the 35B, with --record qwen4u")
    parser.add_argument("--answers", action="store_true")
    parser.add_argument("--context", action="store_true")
    parser.add_argument("--prompt", action="store_true")
    parser.add_argument("--groups", action="store_true")
    parser.add_argument("--after", action="store_true")
    parser.add_argument("--short", action="store_true")
    parser.add_argument("--long", action="store_true")
    parser.add_argument("--where", action="store_true")
    parser.add_argument("--hot", action="store_true")
    parser.add_argument("--swings", action="store_true")
    parser.add_argument("--use", action="store_true")
    parser.add_argument("--lean", action="store_true")
    parser.add_argument("--reset", action="store_true")
    args = parser.parse_args()
    if args.reset:
        tuned.reset()
        return print("Back to the normal settings from the next time a model loads.")
    if args.lean and not args.use:
        parser.error("--lean belongs to --use")
    if args.gpu:
        gpu()
        return None
    if args.use:
        return use(args.lean)
    if (args.record or args.where) and args.models == ["qwen4u"]:
        pass
    elif (args.engine or args.swings or args.record or args.prompt or args.after or args.short or args.long or args.where or args.hot) and args.models not in ([], *([k] for k in STREAMED)):
        parser.error(f"only one of {' and '.join(STREAMED)}, which the engine streams")
    if args.where and args.prompt and args.models == ["qwen4u"]:
        parser.error("--where --prompt is about the experts the 180B streams")
    for flag in ("handover", "pauses"):
        if getattr(args, flag) and (not args.record or args.models == ["qwen4u"]):
            raise SystemExit(f"--{flag} goes with --record, and is for the 180B.")
    if args.answers:
        if args.models not in ([], ["qwen4u"]) or not args.lighter or args.record:
            raise SystemExit("--answers goes with --lighter FILE, and is for the 35B.")
        args.models = ["qwen4u"]
    if args.lighter and not ((args.record or args.answers) and args.models == ["qwen4u"] and args.lighter.is_file()):
        raise SystemExit("--lighter goes with --record qwen4u, and names a file that `lighter` wrote.")
    if args.groups and (not args.prompt or args.where):
        parser.error("--groups goes with --prompt")
    if args.context and (args.engine or args.swings or args.record or args.prompt or args.after or args.short or args.long or args.where or args.hot or args.models):
        parser.error("--context compares the 35B with itself, on its own")
    keys = ["qwen4u"] if args.context else args.models or ["qwen38fn"] if args.engine or args.swings or args.record or args.prompt or args.after or args.short or args.long or args.where or args.hot else args.models or [k for k in HELPERS if k in MODELS and (HOME / MODELS[k]["path"]).exists()]
    if unknown := [k for k in keys if k not in HELPERS or k not in MODELS]:
        parser.error(f"not a model this can test: {', '.join(unknown)}")
    if not keys:
        parser.error(f"neither model is installed in {HOME}")
    if running:
        if (dashboard("/api/agent/current") or {}).get("running"):
            raise SystemExit("An agent task is running. Let it finish or stop it first.")
        dashboard("/api/unload", {})
        time.sleep(2)
    if model_server_on(PORT) or other_model_servers(PORT):
        raise SystemExit("Another program holds a model in memory (GGFAT, Ollama or LM Studio). Quit it, then run this again.")
    folder = HOME / "bench" / time.strftime("draft-%Y%m%d-%H%M")
    folder.mkdir(parents=True, exist_ok=True)
    if args.answers:
        print(f"\n{MODELS[keys[0]]['label']}: short coding tasks with and without the lighter tables", flush=True)
        text = speed_answers.table(speed_answers.measure(sys.modules[__name__], keys[0], args.lighter, folder))
        (folder / "table.txt").write_text(text + "\n")
        return print(f"\n{text}\n\nKept in {folder}")
    if args.swings:
        print(f"\n{MODELS[keys[0]]['label']}: the same answer {ANSWERS} times", flush=True)
        text = chip.table(swings(keys[0], folder))
        (folder / "table.txt").write_text(text + "\n")
        return print(f"\n{text}\n\nKept in {folder}")
    if args.where:
        print(f"\n{MODELS[keys[0]]['label']}: where the GPU spends its time, slower than normal on purpose", flush=True)
        text = where(keys[0], args.helper or find_helper(keys[0]), folder, reading=args.prompt)
        (folder / "table.txt").write_text(text + "\n")
        return print(f"\n{text}\n\nKept in {folder}")
    if args.hot:
        print(f"\n{MODELS[keys[0]]['label']}: writing on a warm computer, after reading a page", flush=True)
        text = hot_table(hot(keys[0], args.helper or find_helper(keys[0]), folder))
        (folder / "table.txt").write_text(text + "\n")
        return print(f"\n{text}\n\nKept in {folder}")
    if args.short:
        print(f"\n{MODELS[keys[0]]['label']}: short prompts", flush=True)
        text = speed_short.table(speed_short.measure(sys.modules[__name__], keys[0], folder, args.runs or 3))
        (folder / "table.txt").write_text(text + "\n")
        return print(f"\n{text}\n\nKept in {folder}")
    if args.long:
        print(f"\n{MODELS[keys[0]]['label']}: reading a prompt that fills a 128k context", flush=True)
        text = speed_long.table(speed_long.measure(sys.modules[__name__], keys[0], folder, args.runs or 1))
        (folder / "table.txt").write_text(text + "\n")
        return print(f"\n{text}\n\nKept in {folder}")
    if args.after:
        print(f"\n{MODELS[keys[0]]['label']}: writing before and after a long prompt", flush=True)
        text = after_table(after(keys[0], folder))
        (folder / "table.txt").write_text(text + "\n")
        return print(f"\n{text}\n\nKept in {folder}")
    if args.prompt:
        print(f"\n{MODELS[keys[0]]['label']}: reading one long prompt", flush=True)
        text = prompt_table(prompts(keys[0], folder, GROUPED if args.groups else READING, args.runs))
        (folder / "table.txt").write_text(text + "\n")
        return print(f"\n{text}\n\nKept in {folder}")
    everything, stopped, swapped = {}, False, swap.used_gb()
    for key in keys:
        helper = None if args.engine else args.helper if args.helper and len(keys) == 1 else find_helper(key)
        found = "comparing how far the engine reads ahead" if args.engine else f"helper: {helper or 'none found, so only the ways without one'}"
        print(f"\n{MODELS[key]['label']}\n  {found}", flush=True)
        ways = setups(key, helper)
        switches = {way: {**tuned.switches(key), **s} for way, s in ({NOW: {}, **SWITCHES}).items()} if args.engine else {}
        if args.engine:
            ways = dict.fromkeys(switches, ways[NOW])
        if args.context:
            ways = {NOW: ways[NOW], SHORT: short_context(ways[NOW])}
        if args.record:
            if not helper:
                raise SystemExit("This needs the helper model that belongs to it: give its file with --helper.")
            alone, tries = f"helper, {max(AHEAD)} ahead", dict.fromkeys((OURS, LIGHTER), WHOLE[OURS]) if args.lighter else WHOLE if key not in STREAMED else PAUSES if args.pauses else GATED if args.handover else RECORD
            ways = {NOW: ways[NOW], **{way: ways[alone if "helper" in way else NOW] for way in tries}}
            if key not in STREAMED:
                ours = engine.engine_binary({"engine": "nonos"})
                ways = {way: command if way == NOW else [ours, *command[1:]] for way, command in ways.items()}
            if args.lighter:
                ways[LIGHTER] = [*ways[LIGHTER], "--shard", str(args.lighter.resolve())]
            sizes = COPIES if key in STREAMED else LONG_COPIES
            ways = {way: with_copies(command, sizes) if way.endswith("copies") else command for way, command in ways.items()}
            unpack = {tuned.UNPACK: gpu(lambda line: print(f"  {line}", flush=True))}
            switches = {way: {**tuned.switches(key), **(tries[way] | unpack if way in tries else {})} for way in ways}
        if args.quick and len(short := [way for way in ways if way in QUICK]) > 1:
            ways = {way: ways[way] for way in short}
            switches = {way: s for way, s in switches.items() if way in ways}
        results, whys = {way: [] for way in ways}, {}
        everything[key] = {"helper": str(helper), "commands": ways, "rows": results, "time": whys, **({"switches": switches} if args.engine else {"env": switches} if args.record else {})}
        order = in_turn(list(ways), args.runs) if args.runs else [*ways, NOW] if args.quick or args.record else [*ways, *reversed(ways)]
        for n, way in enumerate(order, 1):
            try:
                if args.record and n > 1:
                    time.sleep(RECORD_REST)
                starts_at = cool_down()
            except KeyboardInterrupt:
                stopped = True
                break
            chat = MODELS[key].get("draft", {}).get("chat")
            extra = {"speculative.n_max": chat} if chat and (way == NOW or args.engine or way in SWITCHES) and not tuned.drafting(key) else {}       # as a chat asks for it
            try:
                log = folder / f"{key}-{n:02d}-{way.replace(' ', '-').replace(',', '')}.log"
                rows = measure(key, ways[way], extra, args.tokens, log=log, switches=switches.get(way))
                results[way] += [{**r, "start_C": starts_at} for r in rows]
                print(f"  {n}/{len(order)} {way}: " + ", ".join(f"{r['prompt']} {r['tok_s']:.1f}" for r in rows) + " tok/s", flush=True)
                if clocks := [f"{r['chip']['gpu MHz']:.0f}" for r in rows if (r.get("chip") or {}).get("gpu MHz")]:
                    print(f"      GPU clock {', '.join(clocks)} MHz" + (f", started at {starts_at:.0f} C" if starts_at else ""), flush=True)
                said = log.read_text(errors="replace") if log.exists() else None
                for switch, (words, can) in SAYS.items():
                    if switch in (switches.get(way) or {}) and said is not None and words not in said:
                        raise SystemExit(f"This engine cannot {can} yet. Build the new one with engine/build.sh, then run this again.")
                if said and (why := where_time_goes(said)):
                    whys[way] = why
                    print(f"      {why}", flush=True)
                if (grown := swap.used_gb() - swapped) > swap.MOST_GB:
                    print(f"Stopped: swap grew by {grown:.1f} GB.", flush=True)
                    stopped = True
                    break
            except KeyboardInterrupt:
                stopped = True
                break
            except (RuntimeError, OSError, KeyError) as e:
                print(f"  {n}/{len(order)} {way}: {e}", flush=True)
            if n == len(order) and way == NOW and order.count(NOW) == 2 and slow_start(results[NOW]):
                print("  the first run was slow for a reason of the machine, so it does not count. Once more:", flush=True)
                everything[key]["slow_start"], results[NOW][:] = results[NOW][:len(PROMPTS)], results[NOW][len(PROMPTS):]
                order.append(NOW)
            (folder / "results.json").write_text(json.dumps(everything, indent=1))
        if stopped:
            print(f"\nStopped after {n - 1} of {len(order)} runs. Setups that ran only once are less certain.")
        print("\n" + table(results), flush=True)
        if (args.engine or args.record) and (wrong := other_answers(results)):
            print(f"WROTE SOMETHING ELSE, so never used: {', '.join(wrong)}" + (" (leaning and lighter tables always may)" if args.record else ""))
        if stopped:
            break
    text = "\n\n".join(f"{MODELS[k]['label']}, tok/s\n{table(r['rows'])}\n" + "\n".join(f"{w}: {why}" for w, why in r["time"].items()) for k, r in everything.items())
    (folder / "table.txt").write_text(text + "\n")
    print(f"\nKept in {folder}")
    for key, r in everything.items():
        if why := doubt(r["rows"]):
            print(f"{MODELS[key]['label']}: do not compare these numbers, {why}.")
    if any(fastest(r["rows"]) != NOW and not doubt(r["rows"]) for r in everything.values()):
        print("A faster setup was found. To use it from now on: ggfat speed --use")


if __name__ == "__main__":
    main()
