"""Encrypted chat history.

Each chat is one file in ~/local-ai/chats, sealed with AES-256-GCM. The key is 32 random bytes kept in the
macOS Keychain (service "nonos-local-chats"), so the files are unreadable on their own and other apps need
your permission to get the key. Where there is no Keychain (Linux, CI) the key lives in a 0600 file instead.

Nothing here talks to the network.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

import safe_write

SERVICE, ACCOUNT = "nonos-local-chats", "vault"
NOT_THERE = (44, 37)           # how `security` ends when the Keychain has no such entry, and when there is no Keychain
ID_RE = re.compile(r"^[a-f0-9]{16}$")


class KeyRefused(RuntimeError):
    """The Keychain is locked, its question was denied or nobody answered it. The key is there all the same."""


def _keychain_get() -> bytes | None:
    try:
        r = subprocess.run(["security", "find-generic-password", "-s", SERVICE, "-a", ACCOUNT, "-w"],
                           capture_output=True, text=True, timeout=20)
    except subprocess.TimeoutExpired:
        r = None
    if r and r.returncode in NOT_THERE:
        return None
    if not r or r.returncode or not r.stdout.strip():
        raise KeyRefused("the Keychain did not give out the key of your chats. Unlock it, allow GGFAT to read the entry "
                           f"{SERVICE}, and try again. Nothing was changed")
    return bytes.fromhex(r.stdout.strip())


def _keychain_put(key: bytes) -> bool:
    # `security -i` reads the command from stdin, so the key never appears in the process list.
    # Without -U, so an entry that is there is never replaced: every chat would be lost with its key.
    cmd = f"add-generic-password -s {SERVICE} -a {ACCOUNT} -l \"GGFAT chat history\" -w {key.hex()}\n"
    r = subprocess.run(["security", "-i"], input=cmd, capture_output=True, text=True, timeout=20)
    return r.returncode == 0 and _keychain_get() == key


def _as_key(text: str, path: Path) -> bytes:
    """A damaged key is never replaced by a new one: a copy from a backup opens the chats again."""
    try:
        key = bytes.fromhex(text)
    except ValueError:
        key = b""
    if len(key) != 32:
        raise RuntimeError(f"{path}, the key of your chats, is damaged, so they cannot be opened. Put a copy from a backup in its place. "
                           "Without one, move the file away: GGFAT then starts a new history. Nothing was changed")
    return key


def load_key(home: Path, use_keychain: bool | None = None) -> tuple[bytes, str]:
    """Return (key, where it is kept). Creates the key on first use."""
    if use_keychain is None:
        use_keychain = shutil.which("security") is not None
    if use_keychain:
        key = _keychain_get()
        if key:
            return key, "keychain"
    path = home / "chats.key"
    if path.exists() and (kept := path.read_text(errors="replace").strip()):       # empty: made on a full disk, and it never sealed anything
        return _as_key(kept, path), "file"
    path.unlink(missing_ok=True)
    key = secrets.token_bytes(32)
    if use_keychain and _keychain_put(key):
        return key, "keychain"
    safe_write.write(path, key.hex(), new=True)
    return key, "file"


class Changed(RuntimeError):
    """The chat on disk is not the one the page has in front of it."""
    changed = True

    def __init__(self, gone: bool):
        super().__init__("this chat was deleted" if gone else "this chat was changed in another window")
        self.gone = gone


class Vault:
    def __init__(self, folder: Path, key: bytes):
        self.dir = folder
        self.dir.mkdir(parents=True, exist_ok=True)
        os.chmod(self.dir, 0o700)
        self.aead = AESGCM(key)
        self._one = threading.RLock()            # looking at the chat on disk and replacing it is one step, also for two windows

    def _path(self, cid: str) -> Path:
        if not ID_RE.match(cid):
            raise ValueError("bad chat id")
        return self.dir / f"{cid}.chat"

    def _seal(self, cid: str, obj: dict) -> bytes:
        nonce = secrets.token_bytes(12)
        return nonce + self.aead.encrypt(nonce, json.dumps(obj).encode(), cid.encode())

    def _open(self, cid: str, blob: bytes) -> dict:
        return json.loads(self.aead.decrypt(blob[:12], blob[12:], cid.encode()))

    def seal(self, name: str, obj: dict) -> bytes:
        """Encrypts something that belongs to a chat, such as the receipt of an answer. It opens under the same name only."""
        return self._seal(f"with-chats/{name}", obj)

    def unseal(self, name: str, blob: bytes) -> dict:
        return self._open(f"with-chats/{name}", blob)

    def save(self, messages: list[dict], cid: str | None = None, title: str | None = None, *,
             seen: float | None = None, when: float | None = None) -> dict:
        """Writes a chat. `seen` is the "updated" of the version the writer knows: Changed when the chat on disk is gone
        or another one, so two windows never overwrite each other."""
        cid = cid or secrets.token_hex(8)
        path = self._path(cid)
        with self._one:
            old = self.get(cid) if path.exists() else {}
            if seen is not None and old.get("updated") != seen:
                raise Changed(gone=not old)
            first = next((m["content"] for m in messages if m.get("role") == "user"), "")
            chat = {"id": cid, "title": (title or old.get("title") or _title(first))[:80],
                    "created": old.get("created", time.time()), "updated": time.time() if when is None else when,
                    "messages": [{k: m[k] for k in ("role", "content", "model") if k in m} for m in messages]}
            safe_write.write(path, self._seal(cid, chat))
        return {k: chat[k] for k in ("id", "title", "updated")}

    def get(self, cid: str) -> dict:
        return self._open(cid, self._path(cid).read_bytes())

    def rename(self, cid: str, title: str) -> None:
        with self._one:
            chat = self.get(cid)
            self.save(chat["messages"], cid, title.strip() or chat["title"], when=chat["updated"])

    def delete(self, cid: str) -> None:
        with self._one:
            self._path(cid).unlink(missing_ok=True)

    def list(self) -> list[dict]:
        out = []
        for p in self.dir.glob("*.chat"):
            try:
                c = self.get(p.stem)
            except Exception:  # unreadable or tampered: skip it rather than break the list
                continue
            out.append({"id": c["id"], "title": c["title"], "updated": c["updated"], "count": len(c["messages"])})
        return sorted(out, key=lambda c: -c["updated"])


def _title(text: str) -> str:
    words = text.strip().split()
    t = " ".join(words[:8])
    return (t + "…") if len(words) > 8 else (t or "New chat")
