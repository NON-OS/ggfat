"""Notes kept as lines of text in the file named by NOTES_FILE: `x text` when done, `- text` when open."""
import os
from pathlib import Path


def path():
    return Path(os.environ.get("NOTES_FILE", "notes.txt"))


def load():
    if not path().exists():
        return []
    rows = [line for line in path().read_text(encoding="utf-8").splitlines() if line]
    return [{"id": number, "done": row[0] == "x", "text": row[2:]} for number, row in enumerate(rows, 1)]


def add(text):
    with path().open("a", encoding="utf-8") as file:
        file.write(f"- {text}\n")
