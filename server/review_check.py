"""Holds a code review to what the code says: which files were never opened, and what stands on the lines it names.
A model reads a few files, guesses the rest and names lines from memory, and its report looks the same either way."""
from __future__ import annotations

import re
from pathlib import Path, PurePosixPath

import code_index

MOST_FILES = 30
MOST_PLACES = 12
AROUND = 2                       # lines shown above and below a named line
RUNS_BEFORE_REPORT = 3
_REPORT = re.compile(r"(?i:\b(?:write|create|save|put|in|into|to))\s+(?:an?\s+|the\s+)?[`\"']?([\w./-]+\.(?:md|txt))\b")
ROUNDS = 3                       # times the model is sent back for files it has not read
_ASKED = re.compile(r"\b(?:review|audit)\b(?![- ](?:app|tool|site|page|system|form|board|service)\b)", re.I)
_HUNT = re.compile(r"\b(?:security|code|contract) auditor\b|\bfind\b[^.\n]{0,60}\b(?:vulnerabilit(?:y|ies)|exploitable|security (?:bugs|holes|issues))\b", re.I)
_MAKES = re.compile(r"\b(?:build|create|implement|develop|add|port|rewrite|refactor|fix|upgrade|migrate)\b", re.I)
_OF_A_CHANGE = re.compile(r"\b(?:diff|commits?|pull request|PR|merge request|staged|branch)\b")
_TESTS = re.compile(r"(?:^|/)(?:tests?|__tests__|benches|examples|fixtures|mocks?)(?:/|$)|(?:^|/)test_|[._-](?:test|spec)\.", re.I)
_SHOWN = re.compile(r"^(?! *\d+  )(.+?)  \(\d+ lines\)$", re.M)
_NUMBER = re.compile(r"^ *(\d+)  ", re.M)
_PLACE = re.compile(r"(?<![\w/.:-])((?:\.?[\w@+-][\w.@+-]*/)*[\w@+-][\w.@+-]*\.[A-Za-z]\w{0,9}):L?(\d+)")


def asked(task: str) -> bool:
    return bool(_ASKED.search(task) or _HUNT.search(task))


def only_a_review(goal: str) -> bool:
    """Whether the first paragraph, which says what the work is, asks for a review and for nothing to be made."""
    first = goal.strip().split("\n\n")[0]
    return asked(first) and not _MAKES.search(first)


def saw(job: dict, shown: str) -> None:
    """Keeps which lines of each file the model was shown, one file or several in a row."""
    heads = list(_SHOWN.finditer(shown))
    ends = [head.start() for head in heads[1:]] + [len(shown)]
    for head, after in zip(heads, ends, strict=False):          # no head at all when the read failed
        job.setdefault("lines_read", {}).setdefault(head[1], set()).update(map(int, _NUMBER.findall(shown, head.end(), after)))


def not_read(job: dict, root: Path) -> list[str]:
    """The source files the model has not read to the end, largest first. Tests are left out, and its own files."""
    if _OF_A_CHANGE.search(job["task"]):
        return []
    mine = {str(t["args"].get("path", "")).removeprefix("./") for t in job["trace"] if t.get("tool") == "write_file"}
    read, rows = job.get("lines_read", {}), []
    for path in code_index._source_paths(root):
        name = path.relative_to(root).as_posix()
        if name in mine or _TESTS.search(name):
            continue
        try:
            lines = path.read_text(errors="replace").splitlines()
        except OSError:
            continue
        full = {n for n, line in enumerate(lines, 1) if line.strip()}
        if left := full - read.get(name, set()):
            part = f", from line {min(left)} on" if len(left) < len(full) else ""
            rows.append((len(left), f"{name} ({len(lines)} lines{part})"))
    return [text for _, text in sorted(rows, key=lambda row: -row[0])]


def places(report: str) -> list[tuple[str, int]]:
    """Every `file:line` a report names, each once, in its order."""
    return list(dict.fromkeys((name.removeprefix("./"), int(line)) for name, line in _PLACE.findall(report)))


def file_of(root: Path, name: str) -> str:
    return _file(root, name, [p.relative_to(root).as_posix() for p in code_index._source_paths(root)])


def _file(root: Path, name: str, known: list[str]) -> str:
    """The project's file a report means. It may name only the end of the path, when one file fits."""
    fits = [k for k in known if k == name or k.endswith("/" + name)]
    return name if name in known else fits[0] if len(fits) == 1 else ""


def quoted(root: Path, found: list[tuple[str, int]]) -> str:
    """What really stands on the named lines."""
    known = [p.relative_to(root).as_posix() for p in code_index._source_paths(root)]
    out = []
    for name, line in found[:MOST_PLACES]:
        file = _file(root, name, known)
        if not file:
            if (root / PurePosixPath(name).name).suffix in code_index.KNOWN:
                out.append(f"{name}:{line}: there is no such file")
            continue
        try:
            lines = (root / file).read_text(errors="replace").splitlines()
        except OSError:
            continue
        if not 1 <= line <= len(lines):
            out.append(f"{name}:{line}: the file ends at line {len(lines)}")
            continue
        near = range(max(1, line - AROUND), min(len(lines), line + AROUND) + 1)
        out.append("\n".join([f"{file}:{line}:", *(f"{'>' if n == line else ' '}{n:5d}  {lines[n - 1][:200]}" for n in near)]))
    return "\n\n".join(out)


def report_due(job: dict, root: Path) -> str:
    """The name of the report once the model has tested RUNS_BEFORE_REPORT times without writing one, "" before that. On 1 January
    the 35B had proven its findings after half an hour and went on polishing the script that proved them."""
    if not asked(job["task"]):
        return ""
    named = _REPORT.search(job["task"])
    if named and (root / named[1]).is_file():
        return ""
    wrote = [str(t["args"].get("path", "")) for t in job["trace"] if t.get("tool") in ("write_file", "edit_file")]
    if not named and any(name.lower().endswith(".md") for name in wrote):
        return ""
    runs = sum(t.get("tool") == "run" for t in job["trace"])
    if runs == 0 or runs % RUNS_BEFORE_REPORT:
        return ""
    return named[1] if named else "REVIEW.md"


def reports(job: dict, root: Path, reply: str) -> str:
    """The reply together with the texts the job wrote about the code."""
    names = dict.fromkeys(str(t["args"].get("path", "")) for t in job["trace"] if t.get("tool") in ("write_file", "edit_file"))
    texts = [reply]
    for name in names:
        file = (root / name).resolve()
        if file.suffix.lower() in (".md", ".txt") and file.is_relative_to(root.resolve()) and file.is_file():
            texts.append(file.read_text(errors="replace"))
    return "\n".join(texts)


def has_report(job: dict, root: Path) -> bool:
    return asked(job["task"]) and bool(reports(job, root, "").strip())


def only_reports(job: dict, root: Path, left: list[str]) -> bool:
    """`left` are the files a snapshot found new or changed. It does not see into folders the project ignores, so what the job wrote
    there itself counts too, as long as it is there."""
    wrote = [str(t["args"].get("path", "")) for t in job["trace"] if t.get("tool") in ("write_file", "edit_file")]
    return all(name.lower().endswith((".md", ".txt")) for name in [*left, *(name for name in wrote if (root / name).exists())])
