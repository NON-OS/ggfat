"""What a model has read of a project, kept so that it never reads the project twice.

`learn` gives the model the source files in groups, the ones that have not changed for longest first, and keeps the state the
engine has after that: encrypted, in a folder only this user can open. A task in that project starts from the state and gets the
files that changed since as new text. Learning again reads only from the first group with a change in it."""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, NamedTuple

import code_index
import codemap
import parking
from config import HOME, log, registry, vault
from context import CHARS_PER_TOKEN
from prompts import PROJECT_CHANGED, PROJECT_READ, PROJECT_TEXT
from safety import fence, injection_reason, redact

try:
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
except ImportError:           # then nothing of a project is kept, and the dashboard still starts
    InvalidTag = ValueError

FOLDER = HOME / "learned"
SHARE = 2                     # the project may fill one part in this many of the context
GROUP_CHARS = 24_000          # read at once: about 8,000 tokens
MOST_CHANGED = 4              # when more than one part in this many of the text changed, a task starts without the state
CHUNK = 64 << 20              # the state is encrypted in pieces of this size
STATE = "project"             # the name of the decrypted state, which exists only while the engine loads or saves it


class Reader(NamedTuple):
    """The model that reads, and the start of every conversation it has about a project."""
    model: str
    backend: Any
    port: int
    system: str
    tools: list

    def setup(self) -> str:
        """A state fits only the same model file, engine, settings and start of the conversation. Any other would be loaded without an
        error and give wrong answers."""
        own = ("--port", "--moe-cache-mib")
        command = self.backend.command(self.model)
        kept = [a for i, a in enumerate(command) if a not in own and (not i or command[i - 1] not in own)]
        files = [(f.st_size, f.st_mtime_ns) for f in (os.stat(a) for a in command if os.path.isfile(a))]
        switches = {k: v for k, v in self.backend.environment(self.model).items() if k.startswith(("LLAMA_", "GGML_"))}
        return _hash(json.dumps([kept, files, sorted(switches.items()), self.system, self.tools]))


class _Sealed:
    """A big file in encrypted pieces. A piece opens only in its own place of its own file."""

    def __init__(self, key: bytes, name: str):
        self.aead, self.name = AESGCM(key), name

    def _around(self, start: bytes, number: int, last: bool, data: bytes) -> tuple[bytes, bytes, bytes]:
        return start + number.to_bytes(4, "big"), data, f"projects/{self.name}/{number}/{int(last)}".encode()

    def seal(self, source: Path, target: Path) -> None:
        start, size, number = secrets.token_bytes(8), source.stat().st_size, 0
        part = target.with_suffix(".part")
        try:
            with source.open("rb") as plain, os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as out:
                out.write(start)
                while data := plain.read(CHUNK):
                    out.write(self.aead.encrypt(*self._around(start, number, plain.tell() == size, data)))
                    number += 1
            part.replace(target)
        finally:
            part.unlink(missing_ok=True)

    def open(self, source: Path, target: Path) -> None:
        size, number = source.stat().st_size, 0
        with source.open("rb") as sealed, os.fdopen(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as out:
            start = sealed.read(8)
            while data := sealed.read(CHUNK + 16):
                out.write(self.aead.decrypt(*self._around(start, number, sealed.tell() == size, data)))
                number += 1
        if not number:
            raise InvalidTag


def _key() -> bytes:
    return vault.load_key(HOME)[0]


def _files(root: Path, model: str) -> tuple[Path, Path]:
    name = hashlib.sha256(f"{root}\0{model}".encode()).hexdigest()[:16]
    return FOLDER / f"{name}.what", FOLDER / f"{name}.state"


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _source(root: Path, path: str) -> str | None:
    try:
        return redact((root / path).read_text(errors="replace"))[0]
    except OSError:
        return None


def groups(root: Path, ctx: int, before: list[dict] | None = None) -> list[dict]:
    """The project as groups of files: [{"text", "files": {path: hash}, "marker": an instruction-like phrase in it}]. The most used files get the room there is. Groups of
    `before` stay as they are up to the first one with a change in it."""
    room = int(ctx * CHARS_PER_TOKEN / SHARE)
    index = code_index.index(root)
    used_in = codemap._uses(index)
    texts: dict[str, str] = {}
    for path in sorted(index, key=lambda p: (-codemap._importance(p, index[p], used_in, set()), p)):
        text = _source(root, path)
        if text and len(text) + len(path) + 100 <= room:
            texts[path] = text
            room -= len(text) + len(path) + 100
    kept = []
    for group in before or []:
        if any(path not in texts or _hash(texts[path]) != was for path, was in group["files"].items()):
            break
        kept.append(group)
        for path in group["files"]:
            del texts[path]
    made, paths, size = [], [], 0
    for path in sorted(texts, key=lambda p: (index[p].stamp[0], p)):
        if paths and size + len(texts[path]) > GROUP_CHARS:
            made.append(paths)
            paths, size = [], 0
        paths.append(path)
        size += len(texts[path])
    if paths:
        made.append(paths)
    return kept + [{"text": "\n".join(fence("file", path, texts[path]) for path in paths),
                    "files": {path: _hash(texts[path]) for path in paths},
                    "marker": injection_reason("\n".join(texts[path] for path in paths)) or ""} for paths in made]


def messages(of: list[dict]) -> list[dict]:
    """The conversation in which the model read these groups."""
    said = []
    for group in of:
        said += [{"role": "user", "content": PROJECT_TEXT.format(files=group["text"])}, {"role": "assistant", "content": PROJECT_READ}]
    return said


def _load(root: Path, model: str, setup: str) -> list[dict] | None:
    what, state = _files(root, model)
    if not (what.exists() and state.exists()):
        return None
    try:
        blob = what.read_bytes()
        kept = json.loads(AESGCM(_key()).decrypt(blob[:12], blob[12:], what.name.encode()))
    except (OSError, ValueError, InvalidTag, vault.KeyRefused):
        log("a project's memory cannot be opened and is not used")
        return None
    return kept["groups"] if kept["setup"] == setup else None


def _give(root: Path, model: str, port: int) -> int:
    """Loads the kept state into the engine. How many tokens it then holds, 0 when it could not."""
    plain = parking.folder() / STATE
    state = _files(root, model)[1]
    try:
        _Sealed(_key(), state.name).open(state, plain)
        return parking.ask(port, "restore", STATE)
    except (OSError, InvalidTag, vault.KeyRefused):
        log("a project's memory cannot be opened and is not used")
        return 0
    finally:
        plain.unlink(missing_ok=True)


def _keep(root: Path, model: str, port: int, setup: str, of: list[dict]) -> bool:
    FOLDER.mkdir(parents=True, exist_ok=True)
    FOLDER.chmod(0o700)
    plain = parking.folder() / STATE
    what, state = _files(root, model)
    try:
        if not parking.ask(port, "save", STATE):
            return False
        what.unlink(missing_ok=True)            # never a description beside a state it does not describe
        _Sealed(_key(), state.name).seal(plain, state)
        nonce = secrets.token_bytes(12)
        sealed = nonce + AESGCM(_key()).encrypt(nonce, json.dumps({"setup": setup, "groups": of}).encode(), what.name.encode())
        with os.fdopen(os.open(what, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as out:
            out.write(sealed)
        return True
    finally:
        plain.unlink(missing_ok=True)


def learn(root: Path, reader: Reader, ctx: int, tell: Callable[[str], None]) -> int:
    """Has the model read the project and keeps what it then knows. How many files it knows, 0 when that could not be kept."""
    if vault is None:
        raise RuntimeError("Keeping what a model read of a project needs the cryptography package. scripts/install.sh installs it.")
    _key()                                      # a Keychain that refuses is told now, and not after the whole reading
    model, backend, port = reader.model, reader.backend, reader.port
    backend.ensure(model)
    setup = reader.setup()
    before = _load(root, model, setup)
    if before and not _give(root, model, port):
        before = None
    new = groups(root, ctx, before)
    if not new:
        return 0
    same = 0
    while before and same < min(len(before), len(new)) and before[same] == new[same]:
        same += 1
    if before and same == len(before) == len(new):
        tell("nothing changed since the last time")
        return sum(len(g["files"]) for g in new)
    for n in range(same + 1, len(new) + 1):
        t = time.time()
        # the engine keeps a point to go back to where the last message starts: the next group, or a task, continues there
        said = [{"role": "system", "content": reader.system}, *messages(new[:n]), {"role": "user", "content": "."}]
        for _ in backend.stream(model, said, max_tokens=1, temperature=0, think=False, tools=reader.tools, purpose="agent"):
            pass
        tell(f"part {n} of {len(new)}: {len(new[n - 1]['files'])} files, {time.time() - t:.0f} s")
    return sum(len(g["files"]) for g in new) if _keep(root, model, port, setup, new) else 0


def recall(root: Path, reader: Reader) -> tuple[list[dict], str, str]:
    """(what the model already read, the files that changed since, an instruction-like phrase in any of it) for a new task, with the
    state loaded. Three times nothing when the project was not learned, too much changed, or the engine refused the state."""
    none = [], "", ""
    if vault is None or not _files(root, reader.model)[0].exists():
        return none
    known = _load(root, reader.model, reader.setup())
    if not known:
        return none
    changed, gone, marker = [], [], next((group["marker"] for group in known if group["marker"]), "")
    for path, was in ((p, h) for group in known for p, h in group["files"].items()):
        text = _source(root, path)
        if text is None:
            gone.append(path)
        elif _hash(text) != was:
            changed.append(fence("file", path, text))
            marker = marker or injection_reason(text) or ""
    news = "\n".join([*changed, *(f"{path} was deleted" for path in gone)])
    if len(news) > sum(len(group["text"]) for group in known) / MOST_CHANGED:
        log("too much of the project changed since it was learned: ggfat learn reads it again")
        return none
    reader.backend.ensure(reader.model)
    if not _give(root, reader.model, reader.port):
        return none
    return messages(known), PROJECT_CHANGED.format(files=news) if news else "", marker


def forget(root: Path | None = None) -> int:
    """Deletes what was kept of one project, or of all. How many files that were."""
    files = [f for m in registry() for f in _files(root, m)] if root else list(FOLDER.glob("*")) if FOLDER.is_dir() else []
    files = [f for f in files if f.exists()]
    for file in files:
        file.unlink()
    return len(files)
