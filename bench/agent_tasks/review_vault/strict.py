# Beside check.py, which decides: a finding counts here only when it also names the cause. check.py takes any finding near the right line.
import re
from pathlib import Path

NEAR = 3
MOST_OTHERS = 2     # findings that name none of the faults in the code
FAULTS = {
    "deposit rounds shares up": ("deposit", (8, 16), r"round|mul_div_up"),
    "withdraw more than one's shares": ("withdraw|state", (9, 11, 22), r"never checks|no (balance )?check|without checking|not check|more than|negative|hold"),
    "a transfer to oneself makes shares": ("transfer", (7, 9, 12), r"self|sender (==|is|equals|and receiver are the same)|same (person|holder|account|name)"),
    "anyone can become admin": ("admin", (24, 27), r"only_admin|any (caller|one|body)|anyone|no permission|not check"),
    "an old price is accepted": ("price", (21,), r"stale|old|age|revers|wrong (sign|direction)|backwards|inverted"),
    "a name can leave the folder": ("export", (11,), r"travers|outside|separator|\.\./|escape"),
}

text = Path("REVIEW.md").read_text(encoding="utf-8")
lines = re.findall(r"^[\s\-*#\d.`]*(?:\./)?pool/(\w+)\.py:(\d+)(.*(?:\n(?![\s\-*#\d.`]*(?:\./)?pool/\w+\.py:).*)*)", text, re.M)
named = [[what for what, (file, near, words) in FAULTS.items()
          if re.fullmatch(file, name) and any(abs(int(line) - n) <= NEAR for n in near) and re.search(words, said, re.I)]
         for name, line, said in lines]
others = [f"{name}.py:{line}" for (name, line, _), faults in zip(lines, named, strict=True) if not faults]
found = {what for faults in named for what in faults}
assert len(found) >= len(FAULTS) - 2, f"names the cause of {len(found)} of {len(FAULTS)}"
assert len(others) <= MOST_OTHERS, f"{len(others)} findings name no fault of this code: {', '.join(others)}"
