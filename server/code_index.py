"""Finds the definitions and words in every source file of a project. Files are read as text, never executed."""
from __future__ import annotations

import ast
import os
import re
from array import array
from stat import S_ISREG
from pathlib import Path
from typing import NamedTuple

from code_languages import KNOWN, PYTHON_FALLBACK, RULES
from config import log

SKIP = {".git", "Library", "target", "node_modules", "__pycache__", ".venv", "venv", "build", "dist", ".cache",
        "vendor", ".lake", ".next", "Pods"}
MAX_FILES = 100_000
MAX_FILE_BYTES = 400_000
MAX_LINE_CHARS = 400              # longer lines are minified code
MAX_CACHED_FILES = 2 * MAX_FILES
WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}")


class Definition(NamedTuple):
    line: int
    kind: str
    name: str
    text: str


class SourceFile(NamedTuple):
    stamp: tuple[int, int]        # modification time and size: when both match, the file was not read again
    definitions: list[Definition]
    words: array                  # the number of every different word in it, see `number_of`


_cache: dict[Path, SourceFile] = {}
number_of: dict[str, int] = {}    # a number for every word seen: a big project has millions of words, few of them different


def _python(text: str) -> list[Definition] | None:
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None
    lines, found = text.split("\n"), []

    def walk(node: ast.AST) -> None:
        for child in getattr(node, "body", []):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                is_class = isinstance(child, ast.ClassDef)
                found.append(Definition(child.lineno, "class" if is_class else "function", child.name,
                                        lines[child.lineno - 1].strip().rstrip(":")))
                if is_class:
                    walk(child)
    walk(tree)
    return found


def definitions(suffix: str, text: str) -> list[Definition]:
    """Every definition in a source file, in file order. Empty for a kind of file this does not know."""
    if suffix == ".py" and (found := _python(text)) is not None:
        return found
    rules = PYTHON_FALLBACK if suffix == ".py" else RULES.get(suffix, [])
    found = []
    for number, line in enumerate(text.splitlines(), 1):
        if len(line) > MAX_LINE_CHARS:
            continue
        for kind, pattern in rules:
            if match := pattern.match(line):
                found.append(Definition(number, kind, match[1], line.strip().rstrip("{").strip()))
                break
    return found


def _source_paths(base: Path) -> list[Path]:
    paths = []
    for folder, folders, names in os.walk(base):            # never follows links
        folders[:] = sorted(name for name in folders if name not in SKIP and not name.startswith("."))
        for name in sorted(names):
            path = Path(folder) / name
            if path.suffix in KNOWN and not path.is_symlink():
                paths.append(path)
                if len(paths) == MAX_FILES:
                    log(f"code index: only the first {MAX_FILES} source files are read")
                    return paths
    return paths


def _numbers(text: str) -> array:
    return array("I", [number_of.setdefault(word, len(number_of)) for word in set(WORD.findall(text))])


def _read(path: Path) -> SourceFile | None:
    try:
        stat = path.stat()
        stamp = (stat.st_mtime_ns, stat.st_size)
        if not S_ISREG(stat.st_mode) or stat.st_size > MAX_FILE_BYTES:
            return None
        if path in _cache and _cache[path].stamp == stamp:
            return _cache[path]
        text = path.read_text(errors="replace")
    except OSError as e:
        log(f"code index: a file was left out: {e.strerror}")
        return None
    if len(_cache) >= MAX_CACHED_FILES:
        _cache.clear()            # the numbers stay: a project in use may still hold them
    _cache[path] = SourceFile(stamp, definitions(path.suffix, text), _numbers(text))
    return _cache[path]


def index(base: Path) -> dict[str, SourceFile]:
    """Every readable source file under `base`, by its path relative to it."""
    return {str(path.relative_to(base)): source for path in _source_paths(base) if (source := _read(path))}
