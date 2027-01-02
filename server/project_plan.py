"""Splits a project's goal into milestones, by asking the model once and checking what comes back."""
from __future__ import annotations

import json
import threading
from pathlib import Path

import codemap
from backend import BACKEND
from config import MODELS
from context import CHARS_PER_TOKEN, model_ctx
from plan_watch import WAITING, PlanWatch
from safety import fence, injection_reason, redact

MAX_MILESTONES = 24
ASK_MILESTONES = 10           # what the model is asked to stay under: every word of a plan is time in which nothing is built
SHORT_PLAN = 6                # after a plan that was too long
MAX_TITLE_CHARS = 100
MAX_TEXT_CHARS = 2500         # what is kept of a task or a check
ASK_TEXT_CHARS = 600          # what the model is asked to stay under
MAP_SHARE = 4                 # the map of the code takes one part in this many of the context
PLAN_TOKENS = 6_000           # at most, and never more than half of the context
TRIES = 2

PLANNER = """You plan software projects for one autonomous coding agent. The agent starts every milestone with an empty
memory: it sees the goal, your milestone and the code, nothing else.

Split the goal into milestones, in the order they must be built.
- Each one leaves a project that runs and whose tests pass.
- Each one is small enough for one sitting: a few files, one subject.
- The first one of a new project is the smallest version that works from end to end, with its first test.
- Say in "task" exactly what to build: behaviour, names, file places, formats, limits and errors. Decide what the goal
  leaves open. Later milestones must use the same names.
- Say in "check" what can be run or tested to prove it. Python tests run with python3 -m unittest, unless the project
  already uses pytest.
- The last one runs the whole thing the way a user would, fixes what is wrong and brings the README up to date.
- Use as few as the goal needs, and never more than {most}. Keep each "task" under {chars} characters
  and each "check" one sentence.

Reply with JSON only: [{{"title": "...", "task": "...", "check": "..."}}]"""
TOO_LONG = ("\n\nYour last plan was too long and was cut off, so it could not be used. Plan at most {most} milestones, with every "
            "\"task\" under {chars} characters and every \"check\" one sentence.")
AGAIN = "That was not usable: {why}. Reply again with the JSON list only."


def parse(reply: str) -> list[dict]:
    """The milestones in a model's reply. ValueError says what is wrong with it."""
    start, end = reply.find("["), reply.rfind("]")
    if start < 0 or end < start:
        raise ValueError("there is no JSON list in it")
    try:
        rows = json.loads(reply[start:end + 1])
    except ValueError as e:
        raise ValueError(f"the JSON is broken ({e})") from e
    if not 1 <= len(rows) <= MAX_MILESTONES:
        raise ValueError(f"it has {len(rows)} milestones, not 1 to {MAX_MILESTONES}")
    out = []
    for n, row in enumerate(rows, 1):
        fields = [row.get(k) if isinstance(row, dict) else None for k in ("title", "task", "check")]
        if not all(isinstance(f, str) and f.strip() for f in fields):
            raise ValueError(f"milestone {n} needs a title, a task and a check, all text")
        title, task, check = (f.strip() for f in fields)
        out.append({"title": title[:MAX_TITLE_CHARS], "task": task[:MAX_TEXT_CHARS], "check": check[:MAX_TEXT_CHARS],
                    "status": "open", "why": "", "job": ""})
    return out


def make(goal: str, root: Path, model: str, stop: threading.Event, watch: PlanWatch) -> tuple[list[dict], bool]:
    """The milestones, and whether the code they were planned from contains instruction-like text.
    ValueError when the model gives no usable plan, InterruptedError when the user stops it."""
    ctx = model_ctx(MODELS.get(model, {}))
    room = int(ctx * CHARS_PER_TOKEN / MAP_SHARE)
    code, _ = redact(codemap.project_map(root.resolve(), goal, room))
    ask = f"The goal: {goal}\n\n" + ("The project as it is now:\n" + fence("map", "", code) if code
                                     else "The folder has no code yet.")
    msgs = [{"role": "system", "content": PLANNER.format(most=ASK_MILESTONES, chars=ASK_TEXT_CHARS)}, {"role": "user", "content": ask}]
    why = ""
    for attempt in range(TRIES):
        watch.ask(WAITING if attempt == 0 else f"planning again: {why}")
        reply = ""
        for kind, piece in BACKEND.stream(model, msgs, max_tokens=min(PLAN_TOKENS, ctx // 2), temperature=0.2, stop_flag=stop, think=False, on_read=watch.read):
            if kind == "text":
                reply += piece
                watch.wrote(piece)
        if stop.is_set():
            raise InterruptedError("stopped by you")
        try:
            return parse(reply), bool(injection_reason(code))
        except ValueError as e:
            why = str(e)
            if BACKEND.cut:             # the half plan is left out: it would take the room the next one needs
                why = "it was too long and was cut off"
                msgs[1]["content"] = ask + TOO_LONG.format(most=SHORT_PLAN, chars=ASK_TEXT_CHARS // 2)
                continue
            msgs += [{"role": "assistant", "content": reply}, {"role": "user", "content": AGAIN.format(why=why)}]
    raise ValueError(f"the model gave no usable plan: {why}")
