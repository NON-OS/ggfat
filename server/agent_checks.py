"""What the harness does for the agent itself: the briefing it starts from, and running the project's tests."""
from __future__ import annotations

import re
import time
from collections.abc import Callable
from pathlib import Path

import codemap
import gate
import memory_store
from checkpoints import Checkpoints
from config import log, receipt
from context import CHARS_PER_TOKEN
from prompts import EMPTY_FOLDER, MEMORY, PROJECT_MAP, TESTS_ARE
from safety import fence, injection_reason, needs_approval, redact
from tools import run_tool

BRIEFING_SHARE = 10           # the briefing takes one part in this many of the context
BRIEFING_CONTEXT = 32768      # of a longer context it takes no more than of this one: a bigger map is slower to read, not better
MEMORY_SHARE = 3              # and memory at most one part in this many of the briefing
MAX_TRACE_CHARS = 4000
NO_PYTEST_HERE = re.compile(r"No module named ['\"]?pytest\b|\bpytest: (?:command )?not found")

Emit = Callable[..., None]    # (job, kind, **data)


def _screened(job: dict, text: str, emit: Emit, *, what: str, tool: str, step: int) -> str:
    """`text` without secrets. An instruction-like phrase in it taints the job."""
    safe, _ = redact(text)
    if not job["tainted"] and (marker := injection_reason(safe)):
        job["tainted"], job["taint_reason"] = True, f"{what} contains an instruction-like phrase: {marker!r}"
        emit(job, "taint", reason=job["taint_reason"], step=step, tool=tool)
    return safe


def is_empty(folder: Path) -> bool:
    """Whether a folder holds nothing but hidden files."""
    try:
        return all(entry.name.startswith(".") for entry in Path(folder).iterdir())
    except OSError:
        return False


def briefing(job: dict, ctx: int, emit: Emit) -> str:
    """The project's map, what earlier sessions recorded, and its test command. The job starts without it on an error."""
    room = int(min(ctx, BRIEFING_CONTEXT) * CHARS_PER_TOKEN / BRIEFING_SHARE)
    try:
        past = "" if job.get("prior") else memory_store.as_text(job["root"], room // MEMORY_SHARE)
        code = codemap.project_map(Path(job["root"]).resolve(), job["task"], room - len(past))
    except OSError as e:
        log(f"agent starts without a project map: {e.strerror}")
        return ""
    parts = [EMPTY_FOLDER] if is_empty(job["root"]) else []
    if past:
        safe = _screened(job, past, emit, what="project memory", tool="memory", step=0)
        parts.append(MEMORY.format(memory=fence("memory", "", safe)))
    if code:
        safe = _screened(job, code, emit, what="project map", tool="map", step=0)
        parts.append(PROJECT_MAP.format(map=fence("map", "", safe)))
    if command := _test_command(job):
        parts.append(TESTS_ARE.format(cmd=command))
    emit(job, "briefing", files=code.split(" ", 1)[0] or "0", sessions=len(memory_store.recall(job["root"])) if past else 0)
    return "".join("\n\n" + part for part in parts)


def _test_command(job: dict) -> str | None:
    try:
        return gate.check_command(job["root"])
    except OSError as e:
        log(f"the project's test command cannot be read: {e.strerror}")
        return None


def baseline(job: dict, emit: Emit) -> str:
    """pass, fail or none: how the tests stood before the first change."""
    command = _test_command(job)
    if not command or needs_approval("run", job["auto"], job["tainted"]):
        return "none"
    emit(job, "verifying", command=command, before=True)
    try:
        shown = run_tool("run", {"command": command, "timeout": gate.BASELINE_TIMEOUT_SECONDS})
        return "none" if shown.startswith(gate.TIMED_OUT) else gate.outcome(shown)      # slow is not the same as failing
    except Exception as e:                       # a tool can fail in many ways, and none of them ends the job
        log(f"the tests could not run before the first change: {e}")
        return "none"


def run_tests(job: dict, step: int, checkpoints: Checkpoints, emit: Emit) -> tuple[str, str, str]:
    """(pass, fail, none or skipped; the command; its output). Skipped when the user approves every command."""
    command = _test_command(job)
    if not command:
        return "none", "", ""
    if needs_approval("run", job["auto"], job["tainted"]):
        return "skipped", command, ""
    emit(job, "verifying", command=command)
    try:
        job["snaps"].append((step, checkpoints.snap(f"before check at step {step}")))
        output = run_tool("run", {"command": command, "timeout": gate.TIMEOUT_SECONDS})
    except Exception as e:                       # shown to the user as the result, and counted as not tested
        output = f"ERROR: {e}"
    output = _screened(job, output, emit, what="test output", tool="run", step=step)
    job["trace"].append({"step": step, "tool": "run", "args": {"command": command}, "decision": "harness check",
                         "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "tainted": job["tainted"],
                         "output": output[:MAX_TRACE_CHARS],
                         "output_sha256": receipt.sha256_text(output) if receipt else ""})
    return gate.outcome(output), command, output
