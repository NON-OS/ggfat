"""Runs the tests of every package from the source, each in a process of its own."""
import os
import subprocess
import sys
from pathlib import Path

packages = sorted((Path(__file__).resolve().parent / "packages").iterdir())
env = {**os.environ, "PYTHONPATH": os.pathsep.join(str(p / "src") for p in packages)}
sys.exit(max(subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", str(p / "tests")], env=env).returncode for p in packages))
