"""Names a Python file uses from the project's other files and that are not there. Found by reading the code, nothing is run.

A model that writes `cli.run_for_test()` in a test and never writes that function learns it only when the tests run, many
steps later. This says so in the same step. It stays silent wherever the answer is not certain."""
from __future__ import annotations

import ast
import os
import sys
import warnings
from collections.abc import Iterator
from pathlib import Path

MAX_BYTES = 400_000
MAX_FILES = 300             # files looked at for uses of the module that was just written
MOST = 5                    # names told at once
SKIPPED = frozenset({"node_modules", "venv", "env", "build", "dist", "target", "__pycache__", "site-packages"})
MODULE_NAMES = frozenset({"__name__", "__doc__", "__file__", "__package__", "__spec__", "__loader__", "__dict__", "__path__"})
OPEN_ENDED = frozenset({"globals", "setattr", "exec", "vars"})     # a module that calls one of these can have any name


def _parse(path: Path) -> ast.Module | None:
    try:
        if path.is_symlink() or path.stat().st_size > MAX_BYTES:
            return None
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")         # an odd escape in the project's code is not our news
            return ast.parse(path.read_bytes())
    except (OSError, SyntaxError, ValueError, RecursionError, MemoryError):
        return None


def _targets(node: ast.AST) -> Iterator[str]:
    for part in ast.walk(node):
        if isinstance(part, ast.Name) and isinstance(part.ctx, ast.Store):
            yield part.id


def _top_level(body: list[ast.stmt]) -> Iterator[ast.stmt]:
    """The statements a module runs when it is imported, also those inside if, try, with and loops."""
    for node in body:
        yield node
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        for field in ("body", "orelse", "finalbody"):
            yield from _top_level(getattr(node, field, None) or [])
        for part in [*getattr(node, "handlers", []), *getattr(node, "cases", [])]:
            yield from _top_level(part.body)


def defined(tree: ast.Module) -> set[str] | None:
    """The names a module has once it is imported. None when that cannot be known."""
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Global):
            names.update(node.names)
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in OPEN_ENDED:
            return None
    for node in _top_level(tree.body):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                if alias.name == "*":
                    return None
                names.add(alias.asname or alias.name.split(".")[0])
        else:
            names.update(_targets(node))
            names.update(n for p in ast.walk(node) for n in [getattr(p, "name", None), getattr(p, "rest", None)] if isinstance(n, str))
    return None if "__getattr__" in names else names


class _Project:
    def __init__(self, root: Path):
        self.root = Path(os.path.realpath(root))
        self.known: dict[Path, set[str] | None] = {}

    def module(self, dotted: str, near: Path) -> Path | None:
        """The project's file for an absolute import."""
        parts = dotted.split(".")
        if not all(parts) or parts[0] in getattr(sys, "stdlib_module_names", ()):
            return None
        above = [p for p in near.parents if p.is_relative_to(self.root)]
        found = {path for base in above for folder in (base, base / "src") if (path := self.file(folder.joinpath(*parts)))}
        return found.pop() if len(found) == 1 else None         # two of that name: which one is meant depends on how it runs

    def file(self, place: Path) -> Path | None:
        for path in (place / "__init__.py", place.with_name(place.name + ".py")):
            if path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(self.root):
                return path
        return None

    def names(self, path: Path) -> set[str] | None:
        if path not in self.known:
            tree = _parse(path)
            self.known[path] = None if tree is None else defined(tree)
        return self.known[path]

    def lacks(self, module: Path, name: str) -> bool:
        names = self.names(module)
        if names is None or name in names or name in MODULE_NAMES:
            return False
        # a package also has its folders and files, compiled ones too
        return not (module.name == "__init__.py" and ((module.parent / name).is_dir() or any(module.parent.glob(name + ".*"))))

    def missing(self, path: Path) -> Iterator[tuple[int, Path, str]]:
        """(line, module, name) for each name `path` takes from a module of the project that does not have it."""
        tree = _parse(path)
        if tree is None:
            return
        modules: dict[str, Path] = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if (alias.asname or "." not in alias.name) and (found := self.module(alias.name, path)):
                        modules[alias.asname or alias.name] = found
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    base = path.parents[node.level - 1] if node.level <= len(path.parents) else self.root
                    source = self.file(base.joinpath(*node.module.split("."))) if node.module else self.file(base)
                else:
                    source = self.module(node.module or "", path)
                for alias in node.names if source else ():
                    if alias.name == "*":
                        continue
                    if self.lacks(source, alias.name):
                        yield node.lineno, source, alias.name
                    elif source.name == "__init__.py" and (sub := self.file(source.parent / alias.name)) \
                            and alias.name not in (self.names(source) or ()):
                        modules[alias.asname or alias.name] = sub
        # a name that is also a variable, an argument or given a new attribute somewhere may be something else there
        taken = set(_targets(tree)) | {n.arg for n in ast.walk(tree) if isinstance(n, ast.arg)}
        uses = [n for n in ast.walk(tree) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)]
        given = {(n.value.id, n.attr) for n in uses if not isinstance(n.ctx, ast.Load)}
        for node in uses:
            alias = node.value.id
            if alias in modules and alias not in taken and (alias, node.attr) not in given and self.lacks(modules[alias], node.attr):
                yield node.lineno, modules[alias], node.attr


def _python_files(root: Path) -> Iterator[Path]:
    left = MAX_FILES
    for folder, folders, files in os.walk(root):
        folders[:] = sorted(f for f in folders if not f.startswith(".") and f not in SKIPPED)
        for name in sorted(files):
            if name.endswith(".py"):
                yield Path(folder, name)
                left -= 1
                if not left:
                    return


def note(root: Path, written: Path) -> str:
    """What to tell the model after it wrote a Python file, or ""."""
    if written.suffix != ".py":
        return ""
    project, written = _Project(root), Path(os.path.realpath(written))
    stem = written.parent.name if written.name == "__init__.py" else written.stem
    found = [(written, *m) for m in project.missing(written)]
    for path in _python_files(project.root):
        if path != written and stem.encode() in _bytes(path):
            found += [(path, *m) for m in project.missing(path) if m[1] == written]
    told: dict[tuple[Path, str], str] = {}
    for path, line, module, name in found:
        told.setdefault((module, name), f"- {path.relative_to(project.root)}:{line} uses {name}, and "
                                        f"{module.relative_to(project.root)} has no {name}")
    if not told:
        return ""
    more = f"\n- and {len(told) - MOST} more" if len(told) > MOST else ""
    return "\nNOTE: names that do not exist:\n" + "\n".join(list(told.values())[:MOST]) + more + "\nWrite them, or use what is there."


def _bytes(path: Path) -> bytes:
    try:
        return b"" if path.is_symlink() or path.stat().st_size > MAX_BYTES else path.read_bytes()
    except OSError:
        return b""
