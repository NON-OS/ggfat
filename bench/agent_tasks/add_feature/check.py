import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def notes(*args):
    return subprocess.run([sys.executable, "-m", "notes", *args], capture_output=True, text=True, check=True).stdout


with tempfile.TemporaryDirectory() as folder:
    file = Path(folder) / "n.txt"
    os.environ["NOTES_FILE"] = str(file)
    assert json.loads(notes("list", "--json")) == []
    file.write_text('x pay "rent"\n- caffè\n', encoding="utf-8")
    want = [{"id": 1, "text": 'pay "rent"', "done": True}, {"id": 2, "text": "caffè", "done": False}]
    assert json.loads(notes("list", "--json")) == want, notes("list", "--json")
    assert notes("list") == '1. [x] pay "rent"\n2. [ ] caffè\n'
