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
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))
from agent import AGENT
from backend import BACKEND
from config import MODELS, SANDBOX
import jobstore
import sysinfo
from sandbox import jailed
from tools import run_env

TASKS = ROOT / "bench" / "agent_tasks"
TASK_LIMIT_SECONDS = 45 * 60
CHECK_LIMIT_SECONDS = 60
POLL_SECONDS = 1


def check(task: Path, project: Path) -> str:
    """An empty string when the hidden check passes, else the last line it printed. It runs the agent's code, so it
    runs in the agent's sandbox. PermissionError when this machine has no sandbox."""
    passed = secrets.token_hex(16)          # said last, so code that ends the check early does not count as passing
    program = (f"import sys\nsys.path.append({str(project)!r})\n{(task / 'check.py').read_text()}\nprint({passed!r})")
    command = jailed(["python3", "-I", "-c", program], "off", project)
    try:
        r = subprocess.run(command, cwd=project, env=run_env("off", ""), capture_output=True, text=True,
                           timeout=CHECK_LIMIT_SECONDS)
    except subprocess.TimeoutExpired:
        return f"the check took over {CHECK_LIMIT_SECONDS} s"
    if r.returncode == 0 and r.stdout.strip().endswith(passed):
        return ""
    return (r.stderr.strip().splitlines() or [f"exit {r.returncode}, and the check did not finish"])[-1]


def run(task: Path, model: str, brain: str) -> dict:
    """One task from a clean copy: whether it is really done, what the agent claimed, and what it took."""
    project = Path(tempfile.mkdtemp(prefix=f"bench-{task.name}-", dir=SANDBOX)).resolve()
    if (task / "start").is_dir():
        shutil.copytree(task / "start", project, dirs_exist_ok=True)
    began = time.time()
    jid = AGENT.start((task / "task.md").read_text().strip(), model, auto=True, work=project, brain=brain)
    job = AGENT.get(jid)
    while not job["done"]:
        if time.time() - began > TASK_LIMIT_SECONDS:
            job["stop"].set()
        time.sleep(POLL_SECONDS)
    seconds = round(time.time() - began)
    wrong = check(task, project)
    broke = next((e["text"] for e in job["events"] if e["kind"] == "error"), "")
    if broke and not job["trace"]:
        raise SystemExit(f"the model never got to work: {broke}")
    claimed = jobstore.summarize({**job, "root": str(project)})["status"]
    return {"task": task.name, "done": not wrong, "check": wrong, "agent_says": claimed, "seconds": seconds,
            "steps": sum(e["kind"] == "step" for e in job["events"]), "writing_tok_s": round(BACKEND.last_tok_s, 1),
            "log": [{k: v for k, v in e.items() if k != "t"} for e in job["events"] if e["kind"] != "token"]}


def main() -> None:
    names = sorted(p.name for p in TASKS.iterdir() if p.is_dir())
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", required=True, choices=list(MODELS))
    ap.add_argument("--brain", default="", choices=["", *MODELS], help="model for the hard moments")
    ap.add_argument("--task", action="append", choices=names, help="only this one; can be given more than once")
    a = ap.parse_args()
    SANDBOX.mkdir(parents=True, exist_ok=True)
    rows = []
    try:
        for name in a.task or names:
            row = run(TASKS / name, a.model, a.brain)
            rows.append(row)
            print(f"{name:12} {'DONE' if row['done'] else 'FAILED'}  {row['steps']} steps  {row['seconds']} s  "
                  f"agent says: {row['agent_says']}  {row['check']}", flush=True)
    finally:
        BACKEND.stop()
    out = ROOT / "bench" / f"agent-{a.model}-{time.strftime('%Y%m%d-%H%M')}.json"
    out.write_text(json.dumps({"model": a.model, "brain": a.brain, "memory": sysinfo.memory(), "tasks": rows}, indent=1))
    print(f"{sum(r['done'] for r in rows)} of {len(rows)} done, details in {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
