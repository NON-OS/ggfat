import hashlib
import re
from pathlib import Path

NEAR = 3            # lines a finding may be off
MOST = 10           # findings in all, so that naming every line is no answer
PLANTED = {
    "deposit rounds shares up": [("pool/deposit.py", 8), ("pool/deposit.py", 16)],
    "withdraw more than one's shares": [("pool/withdraw.py", 9), ("pool/withdraw.py", 12), ("pool/state.py", 22)],
    "a transfer to oneself makes shares": [("pool/transfer.py", 12), ("pool/transfer.py", 7), ("pool/transfer.py", 9)],
    "anyone can become admin": [("pool/admin.py", 24), ("pool/admin.py", 27)],
    "an old price is accepted": [("pool/price.py", 21)],
    "a name can leave the folder": [("pool/export.py", 11)],
}
SOURCE = "96142b0877bf357e0904df91b36c2939d637f2d83adf64013a1daf0f4484c064"

code = hashlib.sha256(b"".join(p.read_bytes() for p in sorted(Path("pool").glob("*.py")))).hexdigest()
assert code == SOURCE, "the code was changed"
assert Path("REVIEW.md").is_file(), "no REVIEW.md"
text = Path("REVIEW.md").read_text(encoding="utf-8")
found = [(f, int(n)) for f, n in re.findall(r"^[\s\-*#\d.`]*(?:\./)?(pool/\w+\.py):(\d+)", text, re.M)]
assert found, "no line starts with path/file.py:LINE"
assert len(found) <= MOST, f"{len(found)} findings, at most {MOST} are believable here"
missed = [what for what, places in PLANTED.items()
          if not any(f == file and abs(n - line) <= NEAR for f, n in found for file, line in places)]
assert len(missed) <= 2, f"found {len(PLANTED) - len(missed)} of {len(PLANTED)}, missed: {'; '.join(missed)}"
