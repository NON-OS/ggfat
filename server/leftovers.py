"""Finds what does not belong in finished code, in the lines a job added. Only marks that are wrong in any project:
style is the model's task, and a false alarm costs a whole step."""

from __future__ import annotations

import re
from pathlib import Path, PurePosixPath

MAX_SHOWN = 12
_HUNK = re.compile(r"^@@ -\S+ \+(\d+)")
_TEST_PATH = re.compile(r"(?:^|/)(?:tests?|benches|examples|fixtures)(?:/|$)|(?:^|/)test_|[._]test\.|_tests?\.", re.I)
_COMMENT = r"(?://|#|/\*|<!--|^\s*\*)"
_ANY = [(re.compile(_COMMENT + r".*\b(?:TODO|FIXME|XXX|HACK)\b"), "an unfinished mark"),
        (re.compile(_COMMENT + r".*\b(?:placeholder|for now|simplified version|not implemented|in a real (?:app|implementation|system))\b", re.I), "says it is not finished")]
_BY_KIND = {
    ".rs": [(re.compile(r"\b(?:todo|unimplemented)!\("), "unfinished code"), (re.compile(r"\bdbg!\("), "a debug print"),
            (re.compile(r"\.unwrap\(\)|\.expect\(\"|\bpanic!\("), "can crash the program: pass the error up")],
    ".py": [(re.compile(r"^\s*(?:breakpoint\(\)|import pdb)"), "a debugger"), (re.compile(r"^\s*except(?:\s+(?:Base)?Exception)?\s*:\s*pass\b"), "hides every error"),
            (re.compile(r"^\s*except\s*:"), "catches everything, also Ctrl-C: name the error")],
    ".js": [(re.compile(r"^\s*debugger\b"), "a debugger")],
    ".go": [(re.compile(r"\bpanic\(\"(?:not implemented|todo)", re.I), "unfinished code")],
}
_BY_KIND.update(dict.fromkeys((".ts", ".tsx", ".jsx", ".mjs", ".cjs"), _BY_KIND[".js"]))
_UNSAFE = re.compile(r"\bunsafe\s*\{")
SAFETY_LINES = 4                 # the reason stands right above the block, or a few lines up when it is long


def _in_tests(root: Path, name: str, line: int) -> bool:
    """Whether this line of a Rust file is below its `#[cfg(test)]`, where a crash is how a test fails."""
    try:
        above = (root / name).read_text(errors="replace").splitlines()[:line]
    except OSError:
        return True
    return any("#[cfg(test)]" in text for text in above)


def found(diff: str, root: Path) -> list[str]:
    """"file:line: what it is" for each leftover in the added lines of a unified diff."""
    out: list[str] = []
    name, number, before = "", 0, []
    for line in diff.splitlines():
        if line.startswith("+++ "):
            name, before = line[6:] if line.startswith("+++ b/") else "", []
        elif m := _HUNK.match(line):
            number, before = int(m[1]), []
        elif name and line[:1] in ("+", " "):
            text, kind = line[1:], PurePosixPath(name).suffix
            if line[0] == "+" and kind and kind not in (".md", ".txt", ".json", ".lock"):
                why = next((why for pattern, why in _ANY + _BY_KIND.get(kind, []) if pattern.search(text)), "")
                if not why and kind == ".rs" and _UNSAFE.search(text) and not any("SAFETY:" in t for t in (*before[-SAFETY_LINES:], text)):
                    why = "unsafe without a // SAFETY: line"
                if why and not (_TEST_PATH.search(name) or (kind == ".rs" and _in_tests(root, name, number))):
                    out.append(f"{name}:{number}: {why}: {text.strip()[:100]}")
            before.append(text)
            number += 1
    return out


def note(diff: str, root: Path) -> str:
    rows = found(diff, root)
    more = f"\n... and {len(rows) - MAX_SHOWN} more" if len(rows) > MAX_SHOWN else ""
    return "\n".join(rows[:MAX_SHOWN]) + more
