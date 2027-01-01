"""Builds the Lean model in formal/ once and runs cases through it."""

import functools
import os
import shutil
import subprocess
import unittest
from pathlib import Path

FORMAL = Path(__file__).resolve().parent.parent / "formal"


@functools.cache
def _build() -> str:
    """Empty when the model is built, else why it is not."""
    lake = shutil.which("lake") or next((p for p in ("/opt/homebrew/bin/lake", os.path.expanduser("~/.elan/bin/lake")) if os.path.exists(p)), None)
    if not lake:
        return "lake not found: install Lean (elan) to compare the proofs with the code"
    built = subprocess.run([lake, "build"], cwd=FORMAL, capture_output=True, text=True, timeout=900)
    if built.returncode != 0:
        raise AssertionError("lake build failed in formal/:\n" + (built.stdout + built.stderr)[-3000:])
    return ""


def verdicts(lines: list) -> list:
    """One answer of the model for each line, in the forms listed in formal/Main.lean."""
    if why := _build():
        raise unittest.SkipTest(why)
    out = subprocess.run([str(FORMAL / ".lake" / "build" / "bin" / "check"), "diff"], input="\n".join(lines) + "\n",
                         capture_output=True, text=True, timeout=300)
    got = out.stdout.splitlines()
    if out.returncode != 0 or len(got) != len(lines) or "E" in got:
        raise AssertionError(f"the model could not read a case: {len(got)} answers to {len(lines)} cases\n{out.stderr[-500:]}")
    return got
