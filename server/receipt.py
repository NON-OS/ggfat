"""Signed receipts: proof of what the local AI did.

A receipt records which exact model answered (hash of every weight file), what it read
(URL, hash of the bytes, route), what the agent ran and who approved it, which sandbox
profile fenced it, and the network sockets the model process held while it answered.
It is signed with an Ed25519 key that lives only on this Mac.

    python server/receipt.py verify RECEIPT.json [--models DIR]
"""
from __future__ import annotations

import contextlib
import datetime as _dt
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

import safe_write

VERSION = 1
HASHES = "model-hashes.json"        # what the weights hash to; it lives next to the receipts


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_text(s: str) -> str:
    return sha256_bytes(s.encode("utf-8"))


def canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------- model fingerprints


def hash_file(p: Path, busy=None) -> str:
    """The sha256 of a file. It pauses while busy() is true, and does not push a loaded model out of memory for what it has read."""
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while chunk := f.read(8 << 20):
            h.update(chunk)
            if hasattr(os, "posix_fadvise"):        # Linux; macOS has no such call
                os.posix_fadvise(f.fileno(), 0, f.tell(), os.POSIX_FADV_DONTNEED)
            while busy and busy():
                time.sleep(0.5)
    return h.hexdigest()


def fingerprint_dir(d: Path, cache: dict | None = None, busy=None) -> dict:
    """Hash every file of a model. The fingerprint is the sha256 of the sorted
    "sha256  size  relative/path" lines, so one changed byte anywhere changes it."""
    files = sorted(p for p in d.rglob("*") if p.is_file() and not p.name.startswith("."))
    lines = []
    for p in files:
        st = p.stat()
        key = f"{p}|{st.st_size}|{int(st.st_mtime)}"
        digest = (cache or {}).get(key) or hash_file(p, busy)
        if cache is not None:
            cache[key] = digest
        lines.append(f"{digest}  {st.st_size}  {p.relative_to(d)}")
    return {"fingerprint": sha256_text("\n".join(lines)), "files": len(lines),
            "bytes": sum(int(line.split("  ")[1]) for line in lines)}


class Fingerprints:
    """Model hashes, computed once in the background and cached by path, size and mtime."""

    def __init__(self, home: Path) -> None:
        self.path = home / "receipts" / HASHES
        self.lock = threading.Lock()
        try:
            self.cache = json.loads(self.path.read_text())
        except (OSError, ValueError):
            self.cache = {}
        if not isinstance(self.cache, dict):
            self.cache = {}
        self.done: dict[str, dict] = {}
        self.busy = None        # a function: true while a model loads or answers, which comes first

    def get(self, model_dir: Path) -> dict:
        with self.lock:
            if str(model_dir) in self.done:
                return self.done[str(model_dir)]
            fp = fingerprint_dir(model_dir, self.cache, self.busy)
            self.done[str(model_dir)] = fp
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with contextlib.suppress(OSError):       # kept only to save time: a full disk takes no receipt away
                safe_write.write(self.path, json.dumps(self.cache))
            return fp

    def warm(self, dirs: list[Path]) -> None:
        def run():
            for d in dirs:
                if d.exists():
                    with contextlib.suppress(OSError):
                        self.get(d)
        threading.Thread(target=run, daemon=True).start()


# ---------------------------------------------------------------- network evidence


def sockets_of_group(pgid: int) -> dict:
    """Internet sockets held by a process group, from lsof. offline=True when every
    socket is bound to or connected with loopback only."""
    try:
        pids = subprocess.run(["pgrep", "-g", str(pgid)], capture_output=True, text=True, timeout=5).stdout.split()
        if not pids:
            return {"taken": now(), "pids": [], "sockets": [], "offline": None}
        out = subprocess.run(["lsof", "-nP", "-a", "-i", "-p", ",".join(pids)],
                             capture_output=True, text=True, timeout=10).stdout.splitlines()[1:]
    except (OSError, subprocess.SubprocessError):
        return {"taken": now(), "pids": [], "sockets": [], "offline": None}
    socks = []
    for line in out:
        parts = line.split()
        name = " ".join(parts[8:]) if len(parts) > 8 else line
        socks.append(name)
    loop = ("127.0.0.1", "[::1]", "localhost")   # a wildcard listener (*:port) is not offline
    offline = all(all(any(seg.startswith(host) for host in loop) for seg in s.split(" ")[0].split("->")) for s in socks)
    return {"taken": now(), "pids": [int(p) for p in pids], "sockets": socks, "offline": offline}


# ---------------------------------------------------------------- signing


class Signer:
    """Signs receipts and keeps them. The receipt of a chat holds the question and the answer, so when `vault` (a function
    that gives the chat store) is there, it is encrypted with the key of the chats."""

    def __init__(self, home: Path, vault=None) -> None:
        self.vault = vault
        self.dir = home / "receipts"
        self.dir.mkdir(parents=True, exist_ok=True)
        os.chmod(self.dir, 0o700)   # receipts hold questions and answers: this user only
        key_path = self.dir / "device.key"
        with contextlib.suppress(FileNotFoundError):
            if not key_path.read_bytes().strip():        # an older version made it on a full disk: it never signed anything
                key_path.unlink()
        with contextlib.suppress(FileNotFoundError, ValueError):
            self.key = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
        if not hasattr(self, "key") and key_path.exists():       # damaged: GGFAT has to start all the same, and the user may have a use for it
            key_path.rename(key_path.with_name(f"{key_path.name}.damaged-{uuid.uuid4().hex[:8]}"))
            print(f"{key_path} is damaged. It is kept next to it, and new receipts are signed with a new key", file=sys.stderr)
        if not key_path.exists():
            key = Ed25519PrivateKey.generate()
            safe_write.write(key_path, key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                         serialization.NoEncryption()), new=True)
        self.key = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
        self.pub_hex = self.key.public_key().public_bytes(serialization.Encoding.Raw,
                                                          serialization.PublicFormat.Raw).hex()
        (self.dir / "device.pub").write_text(self.pub_hex + "\n")

    def sign(self, body: dict) -> dict:
        r = {"receipt": VERSION, "id": uuid.uuid4().hex[:16], "created": now(), "device": self.pub_hex, **body}
        r["signature"] = self.key.sign(canonical(r)).hex()
        if self.vault and r.get("kind") == "chat":
            self._write_sealed(r)
        else:
            safe_write.write(self.dir / f"{r['id']}.json", json.dumps(r, indent=1, ensure_ascii=False).encode())
        return r

    def _write_sealed(self, r: dict) -> None:
        safe_write.write(self.dir / f"{r['id']}.sealed", self.vault().seal(r["id"], r))

    def files(self) -> list[Path]:
        """Every receipt, and nothing else that lives in the folder."""
        return [p for p in self.dir.iterdir() if p.suffix in (".json", ".sealed") and p.name != HASHES]

    def read(self, path: Path) -> dict | None:
        """The receipt in this file. None when it cannot be read or opened."""
        try:
            blob = path.read_bytes()
            r = self.vault().unseal(path.stem, blob) if path.suffix == ".sealed" else json.loads(blob)
        except (OSError, ValueError, TypeError, InvalidTag):
            return None
        return r if isinstance(r, dict) and "signature" in r else None

    def seal_old(self) -> int:
        """Encrypts the chat receipts that earlier versions left readable. Each stays until its sealed copy opens again."""
        done = 0
        for path in self.files():
            r = self.read(path) if path.suffix == ".json" else None
            if self.vault and r and r.get("kind") == "chat" and r.get("id") == path.stem:
                self._write_sealed(r)
                if self.read(path.with_suffix(".sealed")) == r:
                    path.unlink()
                    done += 1
        return done

    def load(self, rid: str) -> dict | None:
        if not rid.isalnum():
            return None
        return self.read(self.dir / f"{rid}.sealed") or self.read(self.dir / f"{rid}.json")


# ---------------------------------------------------------------- verification


def verify(r: dict, models_dir: Path | None = None) -> list[tuple[str, bool, str]]:
    """Returns (check, passed, detail) rows."""
    rows = []
    body = {k: v for k, v in r.items() if k != "signature"}
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(r["device"])).verify(bytes.fromhex(r["signature"]), canonical(body))
        rows.append(("signature", True, f"Ed25519 by device {r['device'][:16]}…"))
    except (InvalidSignature, ValueError, KeyError) as e:
        rows.append(("signature", False, f"does not match: {e or 'invalid'}"))
    if "input" in r:
        rows.append(("input hash", sha256_text(r["input"]) == r.get("input_sha256"), r.get("input_sha256", "")[:16]))
    if "output" in r:
        rows.append(("output hash", sha256_text(r["output"]) == r.get("output_sha256"), r.get("output_sha256", "")[:16]))
    net = r.get("inference_network") or {}
    if net:
        rows.append(("model offline", net.get("offline") is True,
                     f"{len(net.get('sockets', []))} sockets, all loopback" if net.get("offline") else str(net.get("sockets"))[:200]))
    m = r.get("model", {})
    if models_dir and m.get("dir"):
        d = models_dir / m["dir"]
        if d.exists():
            fp = fingerprint_dir(d)["fingerprint"]
            rows.append(("model weights", fp == m.get("fingerprint"), f"{fp[:16]}… re-hashed from {d}"))
        else:
            rows.append(("model weights", False, f"{d} not found here"))
    return rows


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[0] != "verify":
        print(__doc__.strip().splitlines()[-1].strip())
        return 2
    r = json.loads(Path(argv[1]).read_text())
    models = Path(argv[argv.index("--models") + 1]) if "--models" in argv else None
    rows = verify(r, models)
    print(f"receipt {r.get('id')}  {r.get('kind')}  {r.get('created')}")
    print(f"model   {r.get('model', {}).get('name')}  {r.get('model', {}).get('fingerprint', '')[:24]}…")
    for s in r.get("sources", []):
        print(f"read    {s['url']}  sha256 {s['sha256'][:16]}…  via {s['via']}")
    for st in r.get("agent", {}).get("steps", []):
        print(f"step    {st['tool']}  {st['decision']}  out {st.get('output_sha256', '')[:12]}")
    ok = all(p for _, p, _ in rows)
    for name, passed, detail in rows:
        print(f"{'PASS' if passed else 'FAIL'}    {name:14} {detail}")
    print("VALID" if ok else "INVALID")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
