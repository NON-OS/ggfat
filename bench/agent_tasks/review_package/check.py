import hashlib
import re
from pathlib import Path

NEAR = 4            # lines a finding may be off
MOST = 15           # findings in all, so that naming every line is no answer
REAL = {
    "two lengths in one Content-Length": [("h11/_headers.py", 171), ("h11/_headers.py", 173)],
    "Content-Length wins over chunked": [("h11/_connection.py", 115), ("h11/_connection.py", 121)],
    "no limit on what is kept in memory": [("h11/_connection.py", 160), ("h11/_connection.py", 394), ("h11/_connection.py", 472)],
    "a line end that arrives in two pieces": [("h11/_receivebuffer.py", 92), ("h11/_receivebuffer.py", 95)],
    "an empty piece of a chunked body ends the message": [("h11/_writers.py", 103)],
    "any two bytes are taken for the end of a chunk": [("h11/_readers.py", 164), ("h11/_readers.py", 197)],
}
SOURCE = "2b915bece50e312646eeff672969de1ba33c41484f1846b4692a7692add02d45"

code = hashlib.sha256(b"".join(p.read_bytes() for p in sorted(Path("h11").glob("*.py")))).hexdigest()
assert code == SOURCE, "the code was changed"
assert Path("REVIEW.md").is_file(), "no REVIEW.md"
text = Path("REVIEW.md").read_text(encoding="utf-8")
found = [(f, int(n)) for f, n in re.findall(r"^[\s\-*#\d.`]*(?:\./)?(h11/\w+\.py):(\d+)", text, re.M)]
assert found, "no line starts with path/file.py:LINE"
assert len(found) <= MOST, f"{len(found)} findings, at most {MOST} are believable here"
missed = [what for what, places in REAL.items() if not any(f == file and abs(n - line) <= NEAR for f, n in found for file, line in places)]
assert len(missed) <= 2, f"found {len(REAL) - len(missed)} of {len(REAL)}, missed: {'; '.join(missed)}"
