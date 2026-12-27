"""Where the agent may work: the job's folder, path checks on real paths, and
the macOS kernel sandbox profile its commands run under."""

from __future__ import annotations

import os
import re
import sys
import threading
from pathlib import Path

from config import FORBIDDEN_PATHS, HOME, SANDBOX
from linux_sandbox import bwrap_argv
from tor import _tor_endpoint


_LOCAL = threading.local()


def root() -> Path:
    """The folder the current agent job may work in: the default sandbox, or a project folder."""
    return getattr(_LOCAL, "root", SANDBOX)


def project_folder(p: str) -> Path:
    """Validate a project folder the user picked for the agent."""
    path = Path(os.path.expanduser(p)).resolve()
    home = Path.home().resolve()
    if not path.is_dir():
        raise ValueError(f"{p} is not a folder")
    if path == home or home not in path.parents:
        raise PermissionError("pick a project folder inside your home folder, not the home folder itself")
    for bad in [*FORBIDDEN_PATHS, home / "Library", home / "local-ai" / "models", HOME / "skills"]:
        if path == bad or bad in path.parents or path in bad.parents:
            raise PermissionError(f"{p} is or contains a protected path")
    return path


# words that say what to do rather than what it is: left out of a project's folder name
_FILLER = frozenset({"a", "an", "the", "this", "that", "these", "those", "it", "its", "my", "your", "our", "their",
    "me", "us", "you", "i", "we", "to", "for", "of", "in", "on", "at", "by", "with", "without", "from", "into",
    "onto", "and", "or", "but", "so", "as", "is", "are", "be", "been", "was", "were", "do", "does", "make",
    "makes", "build", "builds", "create", "creates", "write", "writes", "implement", "implements", "add", "adds",
    "new", "simple", "small", "tiny", "quick", "basic", "little", "please", "just", "some", "can", "could",
    "would", "should", "will", "which", "who", "what", "how", "when", "where", "why", "using", "use", "uses",
    "via", "then", "also", "tests", "test", "unittest", "pytest", "code", "program", "script", "tool", "project",
    "app", "application", "file", "files", "function", "functions", "class", "one", "two", "three", "all", "every",
    "each", "converts", "convert", "converting", "turns", "turn", "takes", "take", "prints", "print", "reads",
    "read", "run", "runs"})


def project_name(task: str) -> str:
    """A short name for what the task is about: "Build a CLI that converts CSV to JSON, with tests" -> cli-csv-json."""
    words = [w for w in re.findall(r"[a-z0-9]+", task.lower()) if w not in _FILLER and len(w) > 1]
    return "-".join(list(dict.fromkeys(words))[:3])[:40].strip("-") or "project"


def fresh_folder(task: str) -> Path:
    """A new, empty folder for a task given without a project, named after what it builds:
    workspace/cli-csv-json, then cli-csv-json-2 and so on. Every task starts clean, so one job never
    wanders into what an earlier job left behind."""
    base = SANDBOX / project_name(task)
    path, n = base, 2
    while path.exists():
        path, n = Path(f"{base}-{n}"), n + 1
    path.mkdir(parents=True)
    return path.resolve()


PROTECTED_SUFFIXES = (".key", ".pem", ".seed")


def _protected_dirs() -> list[str]:
    """Real paths of the protected folders, lowercased (APFS ignores case)."""
    out = []
    for p in FORBIDDEN_PATHS:
        out.append(os.path.realpath(p).lower())
        out.append(os.path.abspath(p).lower())
    return out


def path_refusal(root: str, path: str) -> str | None:
    """Why `path` (relative to `root`, or absolute) may not be touched, or None.
    Decided on real paths, so symlinks are followed before checking."""
    if not isinstance(path, str) or "\x00" in path:
        return "bad path"
    if ".." in path.replace("\\", "/").split("/"):
        return "paths may not contain .."
    base = os.path.realpath(root)
    full = os.path.realpath(os.path.join(base, path))
    if not (full == base or full.startswith(base.rstrip(os.sep) + os.sep)):
        return f"outside the work folder {base}"
    low = full.lower()
    for bad in _protected_dirs():
        if low == bad or low.startswith(bad.rstrip(os.sep) + os.sep):
            return "a protected path"
    rel = full[len(base):]
    names = [n for n in rel.split(os.sep) + path.replace("\\", "/").split("/") if n]
    if any(n.lower().endswith(PROTECTED_SUFFIXES) for n in names):
        return "a key file (.key, .pem, .seed)"
    return None


GIT_PROGRAMS = ("hooks", "config")          # what git runs, or reads the names of programs from


def write_refusal(root: str, path: str) -> str | None:
    """Why the agent may not write `path`, or None. Stricter than reading: a repository's hooks and settings name
    programs that git runs later, outside the sandbox."""
    if why := path_refusal(root, path):
        return why
    base = os.path.realpath(root)
    parts = os.path.realpath(os.path.join(base, path))[len(base):].lower().split(os.sep)
    inside_git = parts[parts.index(".git") + 1:] if ".git" in parts else None
    if inside_git is not None and (not inside_git or set(GIT_PROGRAMS) & set(inside_git)):
        return "a git hook or git setting"
    return None


def path_allowed(root: str, path: str) -> bool:
    """True iff the agent's file tools may read or write `path` under `root`:
    no ".." component, realpath inside realpath(root), not inside a protected
    folder, and no path component ending in .key, .pem or .seed."""
    return path_refusal(root, path) is None


def inside_sandbox(p: str, *, writing: bool = False) -> Path:
    """The real path of `p` in the work folder. PermissionError when the agent may not read it, or write it."""
    base = root()
    why = (write_refusal if writing else path_refusal)(str(base), p)
    if why:
        raise PermissionError(f"{p} is {why}" if why.startswith(("outside", "a ")) else f"{p}: {why}")
    return Path(os.path.realpath(os.path.join(os.path.realpath(base), p)))


NET_MODES = ("off", "tor")


def seatbelt_profile(net: str = "off", folder: Path | None = None, history: Path | None = None) -> str:
    """macOS kernel sandbox for agent commands: writes only inside the work
    folder (plus temp dirs compilers need), no reads of keys or private
    folders, and no network. net="tor" opens exactly one hole: the local
    Tor SOCKS port. There is never direct outbound access. `history` is the undo history, for NØNOS LOCAL's own git
    only: agent commands can neither read nor write it."""
    def q(p) -> str:
        return '"' + str(p).replace("\\", "\\\\").replace('"', '\\"') + '"'
    if net not in NET_MODES:
        raise ValueError(f"net must be one of {NET_MODES}")
    tmp = [Path("/private/tmp"), Path("/private/var/folders"), Path("/dev")]
    work = Path(os.path.realpath(folder or root()))
    writable = " ".join(f"(subpath {q(p)})" for p in [work, *tmp, *([Path(os.path.realpath(history))] if history else [])])
    private = " ".join(f"(subpath {q(p.resolve() if p.exists() else p)})" for p in FORBIDDEN_PATHS)
    prof = ("(version 1)\n(allow default)\n"
            f"(deny file-write* (require-not (require-any {writable})))\n"
            f"(deny file-read* {private})\n"
            "(deny lsopen)\n(deny appleevent-send)\n(deny job-creation)\n"      # another app would start outside
            f"(deny file-write* (require-all (subpath {q(work)}) (regex #\"/\\.[gG][iI][tT]/(.*/)?(hooks|config)\")))\n"
            f"(deny file-write-unlink (require-all (subpath {q(work)}) (regex #\"/\\.[gG][iI][tT]$\")))\n"
            "(deny network-outbound)\n")
    if net == "tor":
        host, port = _tor_endpoint()
        if host not in ("127.0.0.1", "localhost"):
            raise ValueError("net=tor needs Tor on the loopback address")
        prof += f'(allow network-outbound (remote ip "localhost:{port}"))\n'
    if history:
        real = Path(os.path.realpath(history))
        prof += f"(allow file-read-metadata (literal {q(real.parent)}))\n(allow file-read* file-write* (subpath {q(real)}))\n"
    return prof


def jailed(script: list[str], net: str = "off", folder: Path | None = None, history: Path | None = None) -> list[str]:
    """`script` wrapped in this system's kernel sandbox. On Linux commands never get a network, whatever `net` says:
    the jail has no way to open only the Tor port, so it opens nothing. The web tool still works through Tor."""
    if net not in NET_MODES:
        raise ValueError(f"net must be one of {NET_MODES}")
    where = folder or root()
    if sys.platform.startswith("linux"):
        return bwrap_argv(where, script, FORBIDDEN_PATHS, Path.home(), SANDBOX, history=history)
    return ["/usr/bin/sandbox-exec", "-p", seatbelt_profile(net, where, history), *script]


def jail_description(net: str, folder: Path) -> str:
    """What the receipt hashes: the exact rules the commands ran under."""
    if sys.platform.startswith("linux"):
        return "\n".join(jailed(["true"], net, folder))
    return seatbelt_profile(net, folder)


SHELL = "/bin/zsh" if sys.platform == "darwin" else "/bin/bash"
