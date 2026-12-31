"""The harness checks the work itself. A model that says "all tests pass" is a claim; this is the evidence."""
from __future__ import annotations

import json
import re
import shlex
from pathlib import Path

ROUNDS = 3                      # how often a failing check sends the model back to work
TIMEOUT_SECONDS = 600
BASELINE_TIMEOUT_SECONDS = 120
MAX_CONFIG_CHARS = 200_000
NOT_RUNNABLE = ("126", "127")   # the shell's codes for a command it cannot execute or find
TIMED_OUT = "exit 124"          # what a command that ran out of time reports: tests that hang have failed
NO_TESTS_FOUND = "5"            # pytest and unittest
MAX_FOLDERS = 200               # a folder with more than this in it is not searched for the project
RAN_NONE = re.compile(r"^(?:Ran 0 tests|.*no tests ran)", re.M | re.I)
TESTS_RAN = re.compile(r"^(?:Ran [1-9]\d* tests?\b|.*\b\d+ passed\b|test result: ok)", re.M)
BROKEN = re.compile(r"^(?:FAIL|ERROR): (\w+)|^(?:FAILED|ERROR) \S*?::(\S+)|^test (\S+) \.\.\. FAILED|^\s*--- FAIL: (\S+)", re.M)
TESTS_BROKE = re.compile(r"\b(?:FAILED|FAIL|ERROR|Traceback|[1-9]\d* (?:failed|errors?))\b")


def check_command(base: Path) -> str | None:
    """The project's own test command, or None when it has no tests this can recognise. When the project is not in `base`
    itself but in the only folder of it that has tests, the command goes there first. OSError when a file cannot be read."""
    if command := _command_in(base):
        return command
    folders = [f for f in base.iterdir() if f.is_dir() and not f.is_symlink() and not f.name.startswith(".")
               and f.name not in ("node_modules", "venv", "env", "target", "build", "dist")] if base.is_dir() else []
    found = [(f, command) for f in sorted(folders) if (command := _command_in(f))] if len(folders) <= MAX_FOLDERS else []
    return f"cd {shlex.quote('./' + found[0][0].name)} && {{ {found[0][1]}; }}" if len(found) == 1 else None


def _command_in(base: Path) -> str | None:
    def text(name: str) -> str:
        p = base / name
        return p.read_text(errors="replace")[:MAX_CONFIG_CHARS] if p.is_file() and not p.is_symlink() else ""
    if text("Cargo.toml"):
        return "cargo test --quiet"
    if text("go.mod"):
        return "go test ./..."
    pkg = text("package.json")
    if pkg:
        try:
            script = (json.loads(pkg).get("scripts") or {}).get("test", "")
        except (ValueError, AttributeError):         # a broken package.json names no test command
            script = ""
        if script and "no test specified" not in script:
            return "npm test --silent"
    tests = [d for d in (base / "tests", base / "test") if d.is_dir() and any(d.rglob("test*.py"))]
    if tests or any(base.glob("test_*.py")):
        # pytest when it is installed, else the standard runner; decided inside the sandbox, where the tests run
        where = tests[0].name if tests else "."
        return ("if python3 -c 'import pytest' 2>/dev/null; then python3 -m pytest -q; "
                f"else python3 -m unittest discover -s {where}; fi")
    if re.search(r"^test\s*:", text("Makefile"), re.M):
        return "make test"
    if text("lakefile.toml") or text("lakefile.lean"):
        return "lake build"
    return None


def outcome(result: str) -> str:
    """pass, fail, or none when nothing was actually tested."""
    m = re.match(r"exit (-?\d+)", result)
    if not m:
        return "none"
    if m[1] in NOT_RUNNABLE or (m[1] == NO_TESTS_FOUND and re.search(r"no tests ran|NO TESTS RAN|Ran 0 tests", result)):
        return "none"
    if m[1] == "0":
        return "none" if re.search(r"Ran 0 tests", result) else "pass"
    return "fail"


def broken_tests(result: str) -> frozenset[str]:
    """The names of the tests that failed, as unittest, pytest, cargo and go print them."""
    return frozenset(name for found in BROKEN.findall(result) for name in found if name)


def all_passed(result: str) -> bool:
    """Whether a command the model ran itself was a test run and all of it passed. Its exit code alone does not say so:
    `python3 -m unittest | tail` ends well whatever the tests did."""
    return outcome(result) == "pass" and bool(TESTS_RAN.search(result)) and not TESTS_BROKE.search(result)
