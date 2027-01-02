"""The agent's tools. Every path goes through inside_sandbox, every command
through the safety filter and sandbox-exec, every fetch through check_fetch_url."""

from __future__ import annotations

import contextlib
import os
import re
import selectors
import signal
import subprocess
import time
from html import unescape
from pathlib import Path

from config import FORBIDDEN_CMD, SANDBOX
from safety import MUTATING, FetchRefused, check_fetch_url
from context import TRIM_MARK
import codemap
import edits
import git_guard
import group_signal
import last_will
import project_files
import repo_fetch
from search import SKIP_DIRS, search
from sandbox import SHELL, _LOCAL, inside_sandbox, jailed, path_allowed, root, write_refusal
from tor import TOR, tor_proxy_for
import x_posts

READ_FILES_CHARS = 19_000        # a little under what one result may hold


def strip_html(html: str) -> str:
    html = re.sub(r"(?is)<(script|style|noscript|svg).*?</\1>", " ", html)
    text = re.sub(r"(?s)<[^>]+>", " ", html)
    return re.sub(r"\s+", " ", unescape(text)).strip()


def tree(base: Path, depth: int = 3, limit: int = 400) -> str:
    out = []
    def walk(d: Path, level: int) -> None:
        if len(out) >= limit:
            return
        try:
            items = sorted(d.iterdir(), key=lambda x: (x.is_file(), x.name))
        except OSError:
            return
        for i in items:
            if i.name in SKIP_DIRS or (i.name.startswith(".") and i.name not in (".github",)):
                continue
            rel = i.relative_to(base)
            if i.is_symlink():                # never follow links: one may point at ~/.ssh
                ok = path_allowed(str(base), str(rel))
                out.append(f"{rel}@  (link{'' if ok else ' to outside the work folder'})")
            elif i.is_dir():
                out.append(f"{rel}/")
                if level < depth:
                    walk(i, level + 1)
            else:
                out.append(f"{rel}  {i.stat().st_size}b")
            if len(out) >= limit:
                out.append("[more files not shown]")
                return
    walk(base, 1)
    return "\n".join(out) or "(empty)"


def _job_local(name: str, default):
    return getattr(_LOCAL, name, default)


def run_env(net: str, isolation: str) -> dict:
    """Environment for agent commands. HOME is the sandbox; with net=tor every
    proxy variable points at Tor with this job's isolation username."""
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(SANDBOX),
           "CARGO_HOME": str(SANDBOX / ".cargo"), "RUSTUP_HOME": os.environ.get("RUSTUP_HOME", str(Path.home() / ".rustup")),
           "LANG": "en_US.UTF-8", "TERM": "dumb",
           # a .pyc is matched by size and whole seconds: a quick same-size fix would run the old code again
           "PYTHONDONTWRITEBYTECODE": "1"}
    if cache := _job_local("cache", None):
        env["GOCACHE"] = str(cache)
    if net == "tor":
        proxy = tor_proxy_for(isolation)
        for k in ("ALL_PROXY", "HTTPS_PROXY", "HTTP_PROXY", "all_proxy", "https_proxy", "http_proxy"):
            env[k] = proxy
    else:
        # offline: fail fast instead of retrying a network the sandbox will never give
        env.update({"CARGO_NET_OFFLINE": "true", "PIP_NO_INDEX": "1", "PIP_DISABLE_PIP_VERSION_CHECK": "1"})
    return env


KEEP_OUTPUT = 80_000              # bytes of output, and of errors, kept of one command
MAX_OUTPUT = 50 << 20             # a command that prints more than this is stuck in a loop
LONGEST_RUN = 1800                # seconds the model may give one command


def run_group(command: list[str], folder: Path, env: dict, timeout: float) -> tuple[int, str, str]:
    """Exit code, output and errors of a command, each cut to its last KEEP_OUTPUT bytes. Nothing it started stays behind.
    One that runs too long, prints without end or is stopped by the user is ended, and what it printed is still returned."""
    stop = _job_local("stop", None)
    code, why, printed, end, ended, watcher = None, "", 0, time.monotonic() + timeout, 0.0, None
    with subprocess.Popen(command, cwd=folder, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, start_new_session=True) as p, selectors.DefaultSelector() as ready:
        kept = {p.stdout: bytearray(), p.stderr: bytearray()}
        for pipe in kept:
            ready.register(pipe, selectors.EVENT_READ)
        try:
            watcher = last_will.watch(p.pid) if last_will.NEEDED else None
            while ready.get_map():
                for key, _ in ready.select(0.2):
                    piece = os.read(key.fd, 65536)
                    if not piece:
                        ready.unregister(key.fileobj)
                    printed += len(piece)
                    kept[key.fileobj] += piece
                    if len(kept[key.fileobj]) > 2 * KEEP_OUTPUT:
                        del kept[key.fileobj][:-KEEP_OUTPUT]
                now = time.monotonic()
                if p.poll() is not None:            # what it left running holds the pipe open: not a reason to wait
                    ended = ended or now
                    if now - ended > 1:
                        break
                elif now > end:
                    code, why = 124, f"timed out after {timeout:g} s and was ended"
                elif printed > MAX_OUTPUT:
                    code, why = 125, f"printed more than {MAX_OUTPUT >> 20} MB and was ended"
                elif stop is not None and stop.is_set():
                    code, why = 130, "stopped by the user"
                if why:
                    break
            if not why:
                try:                                # it may close its output and still run
                    p.wait(max(0.1, end - time.monotonic()))
                except subprocess.TimeoutExpired:
                    code, why = 124, f"timed out after {timeout:g} s and was ended"
        finally:
            group_signal.send(p.pid, signal.SIGKILL)
            if watcher:
                last_will.over(watcher)
    shown, errors = (bytes(b[-KEEP_OUTPUT:]).decode("utf-8", "replace") for b in kept.values())
    return (p.returncode if code is None else code), shown, errors + (f"\n[{why}]" if why else "")


def _save(real: Path | str, path: Path, before: str | None, after: str) -> None:
    """Writes the file. ValueError when it already says exactly this: that is no edit, and must not look like one."""
    if before == after:
        raise ValueError("nothing changed: the file already has exactly this text. If something still fails, the cause is "
                         "somewhere else: read the error again and the code it points at.")
    project_files.write_text(real, path, after)


def read_files(paths: list) -> str:
    """Whole files one after the other, as read_file shows them, as many as fit. It says which ones are left."""
    shown, room, left = [], READ_FILES_CHARS, []
    for path in dict.fromkeys(map(str, paths)):
        try:
            text = run_tool("read_file", {"path": path})
        except (OSError, ValueError) as e:
            text = f"{path}: {e}"
        if len(text) > room and shown:
            left.append(path)
            continue
        shown.append(text)
        room -= len(text)
    return "\n\n".join(shown) + (f"\n\n[did not fit, read them next: {', '.join(left)}]" if left else "")


def run_tool(name: str, args: dict) -> str:
    """The tool's answer. Whatever writes into the work folder is followed by the check of its git files."""
    if name not in MUTATING and name != "get_repo":
        return _run_tool(name, args)
    with git_guard.guarded(Path(os.path.realpath(root())), command=name == "run") as undone:
        said = _run_tool(name, args)
    return said + git_guard.told(undone)


def _run_tool(name: str, args: dict) -> str:
    base = root()
    real = Path(os.path.realpath(base))
    if name == "list_dir":
        path = inside_sandbox(args.get("path", "."))
        items = sorted(path.iterdir())[:300]
        return "\n".join(("l " if i.is_symlink() else "d " if i.is_dir() else "f ") + str(i.relative_to(os.path.realpath(base)))
                         for i in items) or "(empty)"
    if name == "tree":
        return tree(inside_sandbox(args.get("path", ".")), int(args.get("depth", 3)))
    if name == "read_file":
        path = inside_sandbox(args["path"])
        lines = project_files.read_text(real, path).splitlines()
        a = max(1, int(args.get("start", 1)))
        b = min(len(lines), int(args.get("end", a + 799)))
        body = "\n".join(f"{n:5d}  {lines[n - 1]}" for n in range(a, b + 1))
        more = f"\n[lines {b + 1}-{len(lines)} not shown; read again with start/end]" if b < len(lines) else ""
        return f"{path.relative_to(os.path.realpath(base))}  ({len(lines)} lines)\n{body}{more}"
    if name == "read_files":
        if not isinstance(paths := args.get("paths"), list) or not paths:
            raise ValueError('read_files takes a list: {"paths": ["a.py", "b.py"]}')
        return read_files(paths)
    if name in ("write_file", "edit_file") and TRIM_MARK.search(str(args.get("content", "")) + str(args.get("new", ""))):
        raise ValueError("this text holds a note that something was trimmed to fit your context, not the real lines. "
                         "read_file the file, then write the real text")
    if name == "write_file":
        path = inside_sandbox(args["path"], writing=True)
        before = None
        if path.is_file():
            with contextlib.suppress(OSError, ValueError):      # a file that cannot be read as text is simply replaced
                before = project_files.read_text(real, path)
        text, how = args.get("content", ""), "wrote"
        if args.get("append") is True and path.is_file():
            if before is None:
                raise ValueError("this file is not text, so nothing can be added to it")
            text, how = before + ("" if before.endswith("\n") or not before else "\n") + text, "added"
        _save(real, path, before, text)
        return f"{how} {len(args.get('content', ''))} bytes to {path.relative_to(os.path.realpath(base))}" + edits.syntax_note(path, text)
    if name == "edit_file":
        path = inside_sandbox(args["path"], writing=True)
        text = project_files.read_text(real, path)
        old, new = args["old"], args.get("new", "")
        count = text.count(old)
        if count < 2 and edits.already_added(text, old, new):
            raise ValueError("nothing changed: the lines this edit adds already stand there. Do not add them again: go on with the next "
                             "thing, or if the task is done, reply DONE: with the report.")
        if count == 0:
            near = edits.indent_match(text, old, new)
            if near:                         # right lines, wrong indentation or trailing spaces: put them where they belong
                _save(real, path, text, near[0])
                return (f"edited {path.relative_to(os.path.realpath(base))} at line {near[1]}, indentation adjusted to the file's"
                        + edits.syntax_note(path, near[0]))
            if "[REDACTED" in old:
                raise ValueError("old text includes a secret that was hidden from you; edit lines around it instead")
            if like := edits.closest(text, old):
                raise ValueError(f"old text not found. The closest lines in the file are, exactly:\n{like}\nCopy those into old and try again.")
            raise ValueError("old text not found; read_file the exact lines and copy them exactly, including indentation")
        if count > 1 and not args.get("all"):
            raise ValueError(f"old text appears {count} times; include more surrounding lines to make it unique, or pass \"all\": true")
        after = text.replace(old, new) if args.get("all") else text.replace(old, new, 1)
        _save(real, path, text, after)
        line = text[: text.find(old)].count("\n") + 1
        return f"edited {path.relative_to(os.path.realpath(base))} at line {line}: -{old.count(chr(10)) + 1} +{new.count(chr(10)) + 1} lines" + (f" ({count} places)" if count > 1 else "") + edits.syntax_note(path, after)
    if name == "search":
        return search(real, Path(os.path.realpath(inside_sandbox(args.get("path") or "."))), args["pattern"])
    if name == "outline":
        return codemap.outline(Path(os.path.realpath(base)), inside_sandbox(args["path"]))
    if name == "find_symbol":
        return codemap.find_symbol(Path(os.path.realpath(base)), str(args["name"]))
    if name == "run":
        cmd = args["command"]
        if FORBIDDEN_CMD.search(cmd):
            raise PermissionError("command refused by the safety filter")
        net = _job_local("net", "off")
        env = run_env(net, "nonos-" + _job_local("jid", "run"))
        code, shown, errors = run_group(jailed([SHELL, "-c", cmd], net), base, env, min(max(1, int(args.get("timeout", 300))), LONGEST_RUN))
        out = (shown + ("\n" + errors if errors else ""))[-20000:]
        return f"exit {code}\n{out}"
    if name in ("web_fetch", "get_repo"):
        if _job_local("net", "off") != "tor":
            raise FetchRefused("fetch refused: the internet is off for this task. Work from the files in the folder, "
                               "or ask the user to pick tor under INTERNET.")
        url = str(args["url"]).strip()
        why = check_fetch_url(url, _job_local("seen", ""))
        if why:
            raise FetchRefused(f"fetch refused: {why}")
        if name == "get_repo":
            stop, jid = _job_local("stop", None), _job_local("jid", "fetch")      # read here: a route has a thread of its own
            return repo_fetch.get(url, real, lambda address, route, over: TOR.fetch(
                address, timeout=repo_fetch.SECONDS, isolation=f"nonos-{jid}-{route}", via_tor=True,
                max_bytes=repo_fetch.MAX_DOWNLOAD, connect=repo_fetch.CONNECT_SECONDS, over=over), write_refusal, lambda: bool(stop and stop.is_set()))
        raw = TOR.fetch(x_posts.address(url), isolation="nonos-" + _job_local("jid", "fetch"), via_tor=True)
        return x_posts.text_of(url, raw, strip_html)[:15000]
    raise ValueError(f"unknown tool {name}")
