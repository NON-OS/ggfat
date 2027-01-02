"""What the harness does for the agent itself: the briefing it starts from, and running the project's tests."""
from __future__ import annotations

import re
import shutil
import subprocess
import time
from collections.abc import Callable
from pathlib import Path

import code_names
import codemap
import gate
import memory_store
from checkpoints import Checkpoints
from config import log, receipt
from context import CHARS_PER_TOKEN
from prompts import BUILD_CUT, BUILD_FAILS, BUILD_WORKS, EMPTY_FOLDER, MEMORY, PROJECT_MAP, PYTHON_HERE, PYTHON_NO_PYTEST, TESTS_ARE, TESTS_CUT, TESTS_FAIL, TESTS_NEXT, TESTS_RAN, TESTS_SAME, TESTS_STUCK, TESTS_STUCK_AGAIN
from safety import fence, injection_reason, needs_approval, redact
from tools import run_env, run_tool

BRIEFING_SHARE = 10           # the briefing takes one part in this many of the context
BRIEFING_CONTEXT = 32768      # of a longer context it takes no more than of this one: a bigger map is slower to read, not better
MEMORY_SHARE = 3              # and memory at most one part in this many of the briefing
MAX_TRACE_CHARS = 4000
QUICK_SECONDS = 15            # tests that take longer run when the model asks for them and at the end, not after each edit
SHOWN_CHARS = 2000            # of a failing run after an edit: the end, where the errors are
CODE = frozenset({".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".rs", ".go", ".c", ".h", ".cc", ".cpp", ".hpp", ".lean"})
COMPILED = frozenset({".rs", ".go", ".ts", ".tsx", ".c", ".h", ".cc", ".cpp", ".hpp"})
BUILD_SECONDS = 120            # the first build also compiles what the project depends on
ASKS_TESTS = re.compile(r"\b(?:unit)?tests?\b", re.I)
WORTH_TESTING = 20             # lines a file has when it is more than a start
STUCK_TRIES = 3                # changes in a row that did not bring the number of failing tests down
TIMES = re.compile(r"\b\d+(?:\.\d+)? ?m?s\b")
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
    if is_empty(job["root"]) or ".py" in code:
        parts += python_here()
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


def python_here() -> list[str]:
    """Which Python the agent's commands get, so that no step is spent on asking."""
    env = run_env("off", "")
    python = shutil.which("python3", path=env["PATH"])
    ask = "import sys, importlib.util as u; print(sys.version.split()[0], u.find_spec('pytest') is not None)"
    try:
        version, pytest = subprocess.run([python, "-c", ask], cwd="/", env=env, capture_output=True, text=True, timeout=10,
                                         check=True).stdout.split() if python else ("", "")
    except (OSError, ValueError, subprocess.SubprocessError):
        return []
    if not version:
        return []
    return [PYTHON_HERE.format(version=version) + ("" if pytest == "True" else " " + PYTHON_NO_PYTEST)]


def after_edit(job: dict, step: int, path: Path, emit: Emit) -> str:
    """What the model should know about the file it just wrote, given with the result of the same step: names that do not
    exist, or how the tests stand now. "" when there is nothing to say."""
    if path.suffix not in CODE:
        return ""
    try:
        if missing := code_names.note(Path(job["root"]), path):
            return missing                       # the tests would only say the same, longer
        command = _test_command(job)
    except OSError as e:
        log(f"the new file cannot be checked: {e.strerror}")
        return ""
    if needs_approval("run", job["auto"], job["tainted"]):
        return ""
    if not command or job.get("slow_tests"):
        return _compiles(job, step, path, emit) + ("" if command else tests_next(job, path))
    emit(job, "verifying", command=command)
    started = time.monotonic()
    try:
        output = run_tool("run", {"command": command, "timeout": QUICK_SECONDS})
    except Exception as e:                       # as in baseline: a tool can fail in many ways
        log(f"the tests could not run after an edit: {e}")
        return ""
    job["slow_tests"] = output.startswith(gate.TIMED_OUT) or time.monotonic() - started > QUICK_SECONDS / 2
    verdict = "none" if output.startswith(gate.TIMED_OUT) else gate.outcome(output)
    output = _screened(job, output, emit, what="test output", tool="run", step=step)
    _record(job, step, command, output)
    if output.startswith(gate.TIMED_OUT):
        return "\n" + TESTS_CUT.format(cmd=command, seconds=QUICK_SECONDS) + _compiles(job, step, path, emit)
    if verdict == "none":
        return "\n" + BUILD_WORKS.format(cmd=command) + tests_next(job, path, none_found=True) if gate.no_tests_in(output) else ""
    before, job["last_run"] = job.get("last_run"), TIMES.sub("", output)
    stuck = _stuck(job, verdict, output, emit)
    if verdict == "pass":
        return "\n" + TESTS_RAN.format(last=output.strip().splitlines()[-1][:200])
    if job["last_run"] == before:
        return "\n" + TESTS_SAME + stuck
    shown = output.strip()
    if len(shown) > SHOWN_CHARS:
        shown = "[the start is left out]\n" + shown[-SHOWN_CHARS:].split("\n", 1)[-1]
    return "\n" + TESTS_FAIL.format(cmd=command) + "\n" + shown + stuck


def _compiles(job: dict, step: int, path: Path, emit: Emit) -> str:
    """Compiles the project when its tests cannot say whether the code is right: there are none yet, or they are slow."""
    command = None if job.get("no_build") or path.suffix not in COMPILED else gate.build_command(Path(job["root"]))
    if not command:
        return ""
    emit(job, "verifying", command=command)
    try:
        output = run_tool("run", {"command": command, "timeout": BUILD_SECONDS})
    except Exception as e:                       # as in baseline: a tool can fail in many ways
        log(f"the project could not be compiled after an edit: {e}")
        return ""
    output = _screened(job, output, emit, what="build output", tool="run", step=step)
    _record(job, step, command, output)
    if output.startswith(gate.TIMED_OUT):
        return "\n" + BUILD_CUT.format(cmd=command, seconds=BUILD_SECONDS)
    if gate.cannot_build(output):
        job["no_build"] = True
        return ""
    if gate.outcome(output) != "fail":
        return "\n" + BUILD_WORKS.format(cmd=command)
    shown = output.strip()
    return "\n" + BUILD_FAILS.format(cmd=command) + "\n" + (shown if len(shown) <= SHOWN_CHARS else shown[:SHOWN_CHARS].rsplit("\n", 1)[0] + "\n[more errors are left out: fix these first]")


def tests_next(job: dict, path: Path, none_found: bool = False) -> str:
    """Asks for the tests the task wants, as long as there are none. Without them nothing tells the model what is really wrong:
    on 31 December it polished one file for 15 minutes, and its first test run came at minute 27."""
    if path.suffix not in CODE or not ASKS_TESTS.search(job["task"]) or (not none_found and _test_command(job)):
        return ""
    try:
        if sum(1 for line in path.read_text(errors="replace").splitlines() if line.strip()) < WORTH_TESTING:
            return ""
    except OSError:
        return ""
    return "\n" + TESTS_NEXT.format(file=path.name)


def _stuck(job: dict, verdict: str, output: str, emit: Emit) -> str:
    """What to say when the last changes brought the tests no further, else "". The next step is then thought through first."""
    if verdict == "pass":
        job["failing"], job["stuck"] = [], 0
        return ""
    runs = job.setdefault("failing", [])
    runs.append(gate.broken_tests(output))
    if len(runs) <= STUCK_TRIES or len(runs[-1]) < len(runs[-1 - STUCK_TRIES]):
        return ""
    job["failing"], job["stuck"], job["phase"] = [runs[-1]], job.get("stuck", 0) + 1, "stuck"
    names = ", ".join(sorted(runs[-1])[:5]) or "see above"
    emit(job, "stalled", text=f"{STUCK_TRIES} changes in a row, and these tests still fail: {names}")
    return "\n\n" + (TESTS_STUCK if job["stuck"] == 1 else TESTS_STUCK_AGAIN).format(n=STUCK_TRIES, names=names)


def baseline(job: dict, emit: Emit) -> str:
    """pass, fail or none: how the tests stood before the first change."""
    command = _test_command(job)
    if not command or needs_approval("run", job["auto"], job["tainted"]):
        return "none"
    emit(job, "verifying", command=command, before=True)
    try:
        started = time.monotonic()
        shown = run_tool("run", {"command": command, "timeout": gate.BASELINE_TIMEOUT_SECONDS})
        job["slow_tests"] = time.monotonic() - started > QUICK_SECONDS / 2
        job["tests_before"] = None if shown.startswith(gate.TIMED_OUT) else gate.how_many(shown)
        return "none" if shown.startswith(gate.TIMED_OUT) else gate.outcome(shown)      # slow is not the same as failing
    except Exception as e:                       # a tool can fail in many ways, and none of them ends the job
        log(f"the tests could not run before the first change: {e}")
        return "none"


def _record(job: dict, step: int, command: str, output: str) -> None:
    job["trace"].append({"step": step, "tool": "run", "args": {"command": command}, "decision": "harness check",
                         "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "tainted": job["tainted"],
                         "output": output[:MAX_TRACE_CHARS],
                         "output_sha256": receipt.sha256_text(output) if receipt else ""})


def run_tests(job: dict, step: int, checkpoints: Checkpoints, emit: Emit) -> tuple[str, str, str]:
    """(pass, fail, none or skipped; the command; its output). Skipped when the user approves every command."""
    command = _test_command(job)
    if not command and not job.get("no_build"):
        try:
            command = gate.build_command(Path(job["root"]))      # without tests it has to compile at least
        except OSError as e:
            log(f"the project's build command cannot be read: {e.strerror}")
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
    _record(job, step, command, output)
    if command == _build_or_none(job) and (gate.cannot_build(output) or gate.outcome(output) == "pass"):
        return "none", command, output           # that it compiles is no proof that it works
    return gate.outcome(output), command, output


def _build_or_none(job: dict) -> str | None:
    try:
        return gate.build_command(Path(job["root"]))
    except OSError:
        return None
