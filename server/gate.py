"""The harness checks the work itself. A model that says "all tests pass" is a claim; this is the evidence."""
from __future__ import annotations

import json
import re
from pathlib import Path

ROUNDS = 3                      # how often a failing check sends the model back to work
TIMEOUT_SECONDS = 600
BASELINE_TIMEOUT_SECONDS = 120
MAX_CONFIG_CHARS = 200_000
NOT_RUNNABLE = ("126", "127")   # the shell's codes for a command it cannot execute or find
TIMED_OUT = "exit 124"          # what a command that ran out of time reports: tests that hang have failed
NO_TESTS_FOUND = "5"            # pytest and unittest


def check_command(base: Path) -> str | None:
    """The project's own test command, or None when it has no tests this can recognise.
    OSError when a project file cannot be read."""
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
