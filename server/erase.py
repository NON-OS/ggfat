"""Deletes a chat or an agent session together with everything GGFAT kept about it.

A chat leaves signed receipts with the question and the answer in them. A session leaves receipts, a line in the
project's memory, and a private history of the folder for undo. All of that goes too. The files the agent made are the
user's work: they stay, unless the user asks to delete a folder GGFAT itself created."""
from __future__ import annotations

import hashlib
import shutil
import time
from pathlib import Path

import jobstore
import made_folders
import memory_store
import project_memory
import project_store
from agent import AGENT
from chats import chat_vault
from checkpoints import history_of
from config import HOME, log
from project import OPEN, PROJECTS
from signing import SIGNER, forget


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _drop_receipts(wanted) -> int:
    """Deletes the receipts for which `wanted(receipt)` holds."""
    gone = forget(wanted)
    for file in SIGNER.files() if SIGNER else []:
        receipt = SIGNER.read(file)
        if receipt and wanted(receipt):
            file.unlink(missing_ok=True)
            gone += 1
    return gone


def chat(cid: str) -> int:
    """Deletes one chat and the receipts of its answers. Returns how many receipts went."""
    vault = chat_vault()
    try:
        answers = {_digest(m["content"]) for m in vault.get(cid)["messages"] if m.get("role") == "assistant"}
    except FileNotFoundError:
        answers = set()
    vault.delete(cid)
    return _drop_receipts(lambda r: r.get("kind") == "chat" and r.get("output_sha256") in answers)


def all_chats() -> int:
    """Deletes every chat, also those that can no longer be read, and every receipt of a chat answer."""
    vault, gone = chat_vault(), 0
    for file in vault.dir.glob("*.chat"):
        file.unlink(missing_ok=True)
        gone += 1
    _drop_receipts(lambda r: r.get("kind") == "chat")
    for file in SIGNER.dir.glob("*.sealed") if SIGNER else []:       # those of chats are the only sealed ones
        file.unlink(missing_ok=True)
    return gone


def session(jid: str, *, files: bool = False) -> None:
    """Deletes one agent session. `files` also deletes its folder, if GGFAT created it and no other session uses it.
    KeyError when there is no such session, ValueError when it cannot go now."""
    job = AGENT.get(jid)
    root = Path(job["root"])
    if any(not j["done"] and Path(j["root"]) == root for j in list(AGENT.jobs.values())):
        raise ValueError("a task is running in this folder: stop it first")
    shared = any(s["id"] != jid and Path(s["folder"]) == root for s in AGENT.sessions())
    if files and not made_by_ggfat(str(root), AGENT.sessions()):
        raise ValueError("this folder was yours before the task: delete it yourself if you want it gone")
    if files and shared:
        raise ValueError("another task used this folder: delete that task first")
    AGENT.jobs.pop(jid, None)
    jobstore.delete(jid)
    _drop_receipts(lambda r: r.get("kind") == "agent" and r.get("input_sha256") == _digest(job["task"])
                   and (r.get("agent") or {}).get("sandbox") == str(root))
    memory_store.forget(root, job["task"])
    project_store.forget_job(jid)
    if not shared:                                 # the undo history holds copies of the files
        shutil.rmtree(history_of(root), ignore_errors=True)
        project_memory.forget(root)
        if files:
            shutil.rmtree(root)


def old_sessions(days: float, *, files: bool = False, only_look: bool = False) -> dict:
    """Deletes the finished sessions that ended more than `days` ago. `files` also deletes the folders GGFAT made for them,
    when no newer session uses one. A folder that was the user's always stays, and so does a project that can still be
    carried on. `only_look` says what would go."""
    limit = time.time() - days * 86400
    busy = {Path(j["root"]) for j in list(AGENT.jobs.values()) if not j["done"]}
    if (project := PROJECTS.current() or {"status": "done"})["status"] != "done":
        busy.add(Path(project["root"]))
    rows = AGENT.sessions()
    old = [s for s in rows if s["status"] != "running" and s["ended"] < limit and Path(s["folder"]) not in busy]
    kept_by = {s["folder"] for s in rows if s not in old}
    folders = sorted({s["folder"] for s in old if s["folder"] not in kept_by and made_by_ggfat(s["folder"], rows)})
    if not only_look:
        for s in old:
            session(s["id"])
        for folder in folders if files else []:
            shutil.rmtree(folder)
        log(f"deleted {len(old)} old sessions" + (f" and {len(folders)} folders" if files else ""))
    return {"sessions": len(old), "folders": [Path(f).name for f in folders]}


def all_sessions() -> int:
    """Deletes every session. The folders with the work stay. ValueError while a task is running."""
    if AGENT.current()["running"] or (PROJECTS.current() or {}).get("status") in OPEN:
        raise ValueError("a task is running: stop it first")
    gone = len(AGENT.sessions())
    AGENT.jobs.clear()
    _drop_receipts(lambda r: r.get("kind") == "agent")
    for folder in (memory_store.DIR, project_store.DIR, jobstore.DIR, project_memory.FOLDER, HOME / "checkpoints"):
        shutil.rmtree(folder, ignore_errors=True)
    log(f"deleted {gone} sessions")
    return gone


def made_by_ggfat(folder: str, rows: list[dict]) -> bool:
    """Whether GGFAT made the folder of a session. `rows` are all sessions: the first one in it counts."""
    return made_folders.made(Path(folder), min((s["started"] for s in rows if s["folder"] == folder), default=0.0))


def kept() -> dict:
    """What is on this computer now: how much of each kind, and how big."""
    def size(folder: Path) -> int:
        return sum(f.stat().st_size for f in folder.rglob("*") if f.is_file() and not f.is_symlink()) if folder.is_dir() else 0
    sessions = AGENT.sessions()
    receipts = SIGNER.files() if SIGNER else []
    return {"chats": len(list((HOME / "chats").glob("*.chat"))), "chats_bytes": size(HOME / "chats"),
            "sessions": len(sessions), "sessions_bytes": size(jobstore.DIR) + size(memory_store.DIR) + size(project_store.DIR) + size(project_memory.FOLDER),
            "receipts": len(receipts), "receipts_bytes": sum(f.stat().st_size for f in receipts),
            "undo_bytes": size(HOME / "checkpoints")}
