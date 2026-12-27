"""A short map of a project and exact lookups in it, so a model need not read whole files to find its way."""
from __future__ import annotations

import math
import re
from collections import Counter
from pathlib import Path

from code_index import KNOWN, WORD, SourceFile, definitions, index

TESTS = re.compile(r"(^|/)(tests?|spec|bench|examples?)/|(^|/)test_|[._]test\.")
TEST_WEIGHT = 0.4                 # tests use everything and explain little
PATH_MATCH_SCORE = 4              # a word of the task in the file's path
NAME_MATCH_SCORE = 3              # a definition the task names
MAX_COUNTED_USES = 50
DEFINITIONS_PER_FILE = 8
MIN_BLOCK_CHARS = 200             # with less room left, no further file is tried
MAX_LINE_CHARS = 140
MAX_USES = 60


def _importance(path: str, source: SourceFile, used_in: Counter, asked: set[str]) -> float:
    names = {d.name for d in source.definitions}
    uses = sum(math.log1p(min(max(used_in[name] - 1, 0), MAX_COUNTED_USES)) for name in names)
    score = uses / math.sqrt(len(names) + 1)
    score += PATH_MATCH_SCORE * len(asked & {word.lower() for word in WORD.findall(path)})
    score += NAME_MATCH_SCORE * len(asked & {name.lower() for name in names})
    return score * TEST_WEIGHT if TESTS.search(path) else score


def _block(path: str, source: SourceFile, used_in: Counter, asked: set[str]) -> str:
    ranked = sorted(source.definitions, key=lambda d: (d.name.lower() not in asked, -used_in[d.name], d.line))
    lines = [path, *(f"  {d.line}: {d.text[:MAX_LINE_CHARS]}" for d in sorted(ranked[:DEFINITIONS_PER_FILE]))]
    if len(ranked) > DEFINITIONS_PER_FILE:
        lines.append(f"  ... {len(ranked) - DEFINITIONS_PER_FILE} more")
    return "\n".join(lines)


def project_map(base: Path, task: str, room: int) -> str:
    """The files the project leans on and those the task names, with their definitions, in about `room` characters.
    Empty for a project without code."""
    files = index(base)
    if not files:
        return ""
    used_in = Counter(word for source in files.values() for word in source.words)
    asked = {word.lower() for word in WORD.findall(task)}
    ranked = sorted(files.items(), key=lambda item: (-_importance(*item, used_in, asked), item[0]))
    blocks = [f"{len(files)} source files"]
    left = room - len(blocks[0])
    for path, source in ranked:
        if left < MIN_BLOCK_CHARS:
            break
        block = _block(path, source, used_in, asked)
        if len(block) < left:
            blocks.append(block)
            left -= len(block) + 1
    if hidden := len(files) - len(blocks) + 1:
        blocks.append(f"[{hidden} more files not shown: use tree, find_symbol or outline]")
    return "\n".join(blocks)


def outline(base: Path, path: Path) -> str:
    """The definitions in one file with their line numbers. OSError when it cannot be read."""
    if path.suffix not in KNOWN:
        return f"no outline for {path.suffix or 'this kind of'} files: use read_file"
    text = path.read_text(errors="replace")
    found = [f"{d.line:5d}  {d.text[:MAX_LINE_CHARS]}" for d in definitions(path.suffix, text)]
    return "\n".join([f"{path.relative_to(base)}  ({len(text.splitlines())} lines)", *(found or ["(no definitions found)"])])


def find_symbol(base: Path, name: str) -> str:
    """Where a name is defined and every line that uses it."""
    name = re.split(r"\.|::", name.strip().rstrip("()"))[-1]
    if not re.fullmatch(r"\w+", name):
        return "give one name, for example parse_header"
    word, defined, used, files = re.compile(rf"\b{re.escape(name)}\b"), [], [], 0
    for path, source in index(base).items():
        here = {d.line: d.text for d in source.definitions if d.name.split(".")[-1] == name}
        defined += [f"{path}:{line}: {text[:MAX_LINE_CHARS]}" for line, text in here.items()]
        if WORD.fullmatch(name) and name not in source.words:
            continue
        lines = enumerate((base / path).read_text(errors="replace").splitlines(), 1)
        uses = [f"{path}:{number}: {line.strip()[:MAX_LINE_CHARS]}" for number, line in lines
                if number not in here and word.search(line)]
        files += bool(uses)
        used += uses
    if not defined and not used:
        return f"{name}: not found in the source files"
    out = [f"DEFINED ({len(defined)})", *(defined or ["(not defined in this project)"]),
           f"USED ({len(used)} times in {files} files)", *used[:MAX_USES]]
    if len(used) > MAX_USES:
        out.append(f"[{len(used) - MAX_USES} more uses not shown]")
    return "\n".join(out)
