"""The harness checks the work itself. A model that says "all tests pass" is a claim; this is the evidence."""
from __future__ import annotations

import json
import re
import shlex
from collections.abc import Callable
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
NO_PACKAGES = re.compile(r"offline mode|--offline|failed to (?:download|fetch|get )|could not resolve|[Nn]o matching package|dial tcp|lookup .*: |"
                         r"canceled due to missing packages|[Nn]o default toolchain|unable to access|not the tsc command", re.I)
TESTS_BROKE = re.compile(r"\b(?:FAILED|FAIL|ERROR|Traceback|[1-9]\d* (?:failed|errors?))\b")


def build_command(base: Path) -> str | None:
    """What compiles this project without running it, or None. Found like the test command."""
    return _found(base, _build_in)


def check_command(base: Path) -> str | None:
    """The project's own test command, or None when it has no tests this can recognise. When the project is not in `base`
    itself but in the only folder of it that has tests, the command goes there first. OSError when a file cannot be read."""
    return _found(base, _command_in)


def _found(base: Path, command_in: Callable[[Path], str | None]) -> str | None:
    if command := command_in(base):
        return command
    folders = [f for f in base.iterdir() if f.is_dir() and not f.is_symlink() and not f.name.startswith(".")
               and f.name not in ("node_modules", "venv", "env", "target", "build", "dist")] if base.is_dir() else []
    found = [(f, command) for f in sorted(folders) if (command := command_in(f))] if len(folders) <= MAX_FOLDERS else []
    return f"cd {shlex.quote('./' + found[0][0].name)} && {{ {found[0][1]}; }}" if len(found) == 1 else None


def _build_in(base: Path) -> str | None:
    if (base / "Cargo.toml").is_file():
        return "cargo check --quiet --all-targets"
    if (base / "go.mod").is_file():
        return "go build ./... && go vet ./..."
    if (base / "tsconfig.json").is_file():
        return "npx --no-install tsc --noEmit"
    if (base / "Makefile").is_file():
        return "make"
    return None


def cannot_build(output: str) -> bool:
    """Whether the build stopped for a reason that is not in the code: no compiler, or a package it cannot download."""
    return output.startswith((TIMED_OUT, *(f"exit {code}" for code in NOT_RUNNABLE))) or bool(NO_PACKAGES.search(output))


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


def no_tests_in(result: str) -> bool:
    """Whether go or cargo built the project and found no test in it. They call that a success."""
    cargo = re.findall(r"^test result: ok\. (\d+) passed", result, re.M)
    return not any(map(int, cargo)) if cargo else "[no test files]" in result and not re.search(r"^ok\s", result, re.M)


def outcome(result: str) -> str:
    """pass, fail, or none when nothing was actually tested."""
    m = re.match(r"exit (-?\d+)", result)
    if not m:
        return "none"
    if m[1] in NOT_RUNNABLE or (m[1] == NO_TESTS_FOUND and re.search(r"no tests ran|NO TESTS RAN|Ran 0 tests", result)):
        return "none"
    if m[1] == "0":
        return "none" if re.search(r"Ran 0 tests", result) or no_tests_in(result) else "pass"
    return "fail"


def how_many(result: str) -> int | None:
    """How many tests really ran, as unittest, pytest and cargo count them: skipped ones did not. None when the output does not say."""
    if ran := re.findall(r"^Ran (\d+) tests?\b", result, re.M):
        return sum(map(int, ran)) - sum(map(int, re.findall(r"^(?:OK|FAILED) \(.*?\bskipped=(\d+)", result, re.M)))
    if cargo := re.findall(r"^test result: \w+\. (\d+) passed; (\d+) failed", result, re.M):
        return sum(int(n) for pair in cargo for n in pair)
    last = next((line for line in reversed(result.splitlines()) if re.search(r"\b\d+ (?:passed|failed|skipped|deselected)\b.* in [\d.]+s", line)), "")
    return sum(map(int, re.findall(r"(\d+) (?:passed|failed|xfailed|xpassed)\b", last))) if last else None


def broken_tests(result: str) -> frozenset[str]:
    """The names of the tests that failed, as unittest, pytest, cargo and go print them."""
    return frozenset(name for found in BROKEN.findall(result) for name in found if name)


def all_passed(result: str) -> bool:
    """Whether a command the model ran itself was a test run and all of it passed. Its exit code alone does not say so:
    `python3 -m unittest | tail` ends well whatever the tests did."""
    return outcome(result) == "pass" and bool(TESTS_RAN.search(result)) and not TESTS_BROKE.search(result)
