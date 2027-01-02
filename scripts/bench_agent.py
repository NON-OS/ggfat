#!/usr/bin/env python3
"""Does the agent finish everyday coding work with this model? Each task in bench/agent_tasks starts from a small
project, and a check the model never sees decides whether it is done.

  python3 scripts/bench_agent.py --model qwen4u
  python3 scripts/bench_agent.py --model qwen38fn --task fix_bug

Close the dashboard's model first: two models do not fit in memory. The agent runs without asking, in folders of
its own under the workspace, with the internet off. Results go to bench/, with every step the agent took.
"""
from __future__ import annotations

import argparse
import json
import secrets
import signal
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))
from agent import AGENT
from backend import BACKEND
from config import HOME, MODELS, SANDBOX
import jobstore
import sysinfo
import bench_sources
import engine_log
from sandbox import jailed
from tools import run_env

TASKS = ROOT / "bench" / "agent_tasks"
TASK_LIMIT_MINUTES = 45
CHECK_LIMIT_SECONDS = 60
POLL_SECONDS = 1
END_SECONDS = 20                 # for a task to end after it was told to


def check(task: Path, project: Path, by: str = "check.py") -> str:
    """An empty string when the hidden check passes, else the last line it printed. It runs the agent's code, so it
    runs in the agent's sandbox. PermissionError when this machine has no sandbox."""
    passed = secrets.token_hex(16)          # said last, so code that ends the check early does not count as passing
    program = (f"import sys\nsys.path.append({str(project)!r})\n{(task / by).read_text()}\nprint({passed!r})")
    command = jailed(["python3", "-I", "-c", program], "off", project)
    try:
        r = subprocess.run(command, cwd=project, env=run_env("off", ""), capture_output=True, text=True,
                           timeout=CHECK_LIMIT_SECONDS)
    except subprocess.TimeoutExpired:
        return f"the check took over {CHECK_LIMIT_SECONDS} s"
    if r.returncode == 0 and r.stdout.strip().endswith(passed):
        return ""
    return (r.stderr.strip().splitlines() or [f"exit {r.returncode}, and the check did not finish"])[-1]


def calls_made(trace: list[dict]) -> dict:
    """How often each tool was used, and how many calls were the same as an earlier one."""
    calls = [(t["tool"], json.dumps(t.get("args"), sort_keys=True)) for t in trace]
    return {"tools": dict(Counter(tool for tool, _ in calls).most_common()), "repeated": len(calls) - len(set(calls))}


def run(task: Path, model: str, brain: str, minutes: int = TASK_LIMIT_MINUTES) -> dict:
    """One task from a clean copy: whether it is really done, what the agent claimed, and what it took."""
    project = Path(tempfile.mkdtemp(prefix=f"bench-{task.name}-", dir=SANDBOX)).resolve()
    bench_sources.start(task, project)
    began, before = time.time(), engine_log.size(HOME / "backend.log")
    jid = AGENT.start((task / "task.md").read_text().strip(), model, auto=True, work=project, brain=brain)
    job = AGENT.get(jid)
    while not job["done"]:
        if time.time() - began > minutes * 60:
            job["stop"].set()
        time.sleep(POLL_SECONDS)
    seconds = round(time.time() - began)
    tokens = engine_log.since(HOME / "backend.log", before)
    wrong = check(task, project)
    strict = check(task, project, "strict.py") if (task / "strict.py").is_file() else None      # told beside the verdict, decides nothing
    broke = next((e["text"] for e in job["events"] if e["kind"] == "error"), "")
    if broke and not job["trace"]:
        raise SystemExit(f"the model never got to work: {broke}")
    claimed = jobstore.summarize({**job, "root": str(project)})["status"]
    return {"task": task.name, "done": not wrong, "check": wrong, "strict": strict, "agent_says": claimed, "seconds": seconds,
            "steps": sum(e["kind"] == "step" for e in job["events"]), "writing_tok_s": round(BACKEND.last_tok_s, 1), "tokens": tokens, **calls_made(job["trace"]),
            "log": [{k: v for k, v in e.items() if k != "t"} for e in job["events"] if e["kind"] != "token"]}


def table(rows: list[dict]) -> str:
    """One line for each run, with the reason of a failed one at its end."""
    out = [f"{'run':>3}  {'task':15} {'result':7}{'steps':>6}{'seconds':>9}{'read':>9}{'again':>8}{'written':>9}  why"]
    for n, r in enumerate(rows, 1):
        t = r["tokens"]
        out.append(f"{n:3}  {r['task']:15} {'passed' if r['done'] else 'FAILED':7}{r['steps']:6}{r['seconds']:9}{t['read']:9}{t['read_again']:8}"
                   f"{t['written']:9}  {r['check']}")
    return "\n".join(out)


def _told_to_end(*_: object) -> None:
    raise SystemExit("Ended from outside. The task it was at does not count.")


def _end() -> None:
    """Ends the task that still runs, with the command it waits for, and unloads the model. A killed bench left 12 GB of it behind."""
    for job in [job for job in AGENT.jobs.values() if not job["done"]]:
        job["stop"].set()
        until = time.monotonic() + END_SECONDS
        while not job["done"] and time.monotonic() < until:
            time.sleep(0.1)
    BACKEND.stop()


def main() -> None:
    names = sorted(p.name for p in TASKS.iterdir() if p.is_dir())
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", required=True, choices=list(MODELS))
    ap.add_argument("--brain", default="", choices=["", *MODELS], help="model for the hard moments")
    ap.add_argument("--task", action="append", choices=names, help="only this one; can be given more than once")
    ap.add_argument("--runs", type=int, default=1, help="times each task is done: one run says little about a model")
    ap.add_argument("--minutes", type=int, default=TASK_LIMIT_MINUTES, help="when a task is stopped; a slow computer needs more")
    ap.add_argument("--steady", default="", help="one thinking effort for every step, as the model's template calls it, to compare "
                    "with switching: the 35B then does not read all again after a step with thinking. off: it reasons in its replies")
    a = ap.parse_args()
    if a.steady:
        MODELS[a.model]["steady_effort"] = a.steady
    signal.signal(signal.SIGTERM, _told_to_end)
    SANDBOX.mkdir(parents=True, exist_ok=True)
    rows = []
    out = ROOT / "bench" / f"agent-{a.model}-{time.strftime('%Y%m%d-%H%M')}.json"      # written after every task, so a stop loses one
    try:
        for name in [n for n in a.task or names for _ in range(a.runs)]:
            row = run(TASKS / name, a.model, a.brain, a.minutes)
            rows.append(row)
            print(f"{name:12} {'DONE' if row['done'] else 'FAILED'}  {row['steps']} steps  {row['seconds']} s  {row['repeated']} repeated calls  "
                  f"agent says: {row['agent_says']}  {row['check']}"
                  f"{'  stricter check: ' + (row['strict'] or 'passes') if row['strict'] is not None else ''}", flush=True)
            out.write_text(json.dumps({"model": a.model, "brain": a.brain, "steady": a.steady, "memory": sysinfo.memory(), "tasks": rows}, indent=1))
    finally:
        _end()
    print(table(rows))
    print(f"{sum(r['done'] for r in rows)} of {len(rows)} done, details in {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
