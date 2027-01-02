"""Agent jobs saved to disk, so a dashboard restart does not lose the log. One JSON file per job under
~/local-ai/agent-jobs. Streamed token events are coalesced first, so the files stay small."""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

import safe_write
from config import HOME, log

DIR = Path(os.environ.get("NONOS_LOCAL_JOBS", HOME / "agent-jobs"))
SAVE_SECONDS = 20
IN_MEMORY = 50             # how many are read at the start; the others when they are opened
AT_ONCE = {"final", "done", "error", "stopped", "plan", "result", "taint"}      # a result: what a tool did to the files must not be forgotten
FIELDS = {"id": str, "task": str, "root": str, "model": str, "net": str, "events": list}      # what every saved job has
_seen: dict[str, tuple[int, dict]] = {}      # file name -> (mtime, summary), so listing sessions stays fast


def _coalesce(events: list[dict]) -> list[dict]:
    """Merge runs of streamed token events of the same part into one, so a long job is not thousands of events."""
    out: list[dict] = []
    for e in events:
        if e.get("kind") == "reading":               # only says what goes on now
            continue
        if (e.get("kind") == "token" and out and out[-1].get("kind") == "token"
                and out[-1].get("part") == e.get("part")):
            out[-1] = {**out[-1], "text": out[-1].get("text", "") + e.get("text", "")}
        else:
            out.append(dict(e))
    return out


def _read(file: Path) -> dict:
    """A saved job. ValueError when the file is damaged or holds something else, OSError when it cannot be read."""
    rec = json.loads(file.read_text())
    if not isinstance(rec, dict) or not all(isinstance(rec.get(key), kind) for key, kind in FIELDS.items()):
        raise ValueError("not a saved task")
    return rec


def save(job: dict) -> None:
    try:
        DIR.mkdir(parents=True, exist_ok=True)
        os.chmod(DIR, 0o700)
        rec = {"id": job["id"], "task": job["task"], "title": job.get("title", ""), "model": job["model"], "net": job["net"],
               "root": str(job["root"]), "done": job["done"], "plan": job.get("plan", []),
               "notes": job.get("notes", []), "tainted": bool(job.get("tainted")), "snaps": job.get("snaps", []),
               "events": _coalesce(job["events"])}
        f = DIR / (job["id"] + ".json")
        safe_write.write(f, json.dumps(rec))
    except Exception as e:  # persistence is best effort; never break a run over it
        log(f"jobstore save failed: {e}")


def summarize(rec: dict) -> dict:
    """One line of the session list. status: running, verified, failed, stopped, error or done."""
    ev = rec.get("events") or []
    kinds = {e.get("kind") for e in ev}
    gate = next((e.get("verdict") for e in reversed(ev) if e.get("kind") == "gate"), "")
    status = ("running" if not rec.get("done") else "error" if "error" in kinds else "stopped" if "stopped" in kinds
              else "verified" if gate == "pass" else "failed" if gate == "fail" else "done" if "final" in kinds else "stopped")
    return {"id": rec["id"], "task": rec["task"][:300], "title": rec.get("title", ""), "folder": str(rec["root"]), "net": rec.get("net", "off"),
            "model": rec.get("model", ""), "started": ev[0]["t"] if ev else 0, "ended": ev[-1]["t"] if ev else 0,
            "steps": sum(e.get("kind") == "step" for e in ev), "status": status}


def load(jid: str) -> dict | None:
    """A job from disk by its id. None when there is none, or its file is damaged."""
    if not re.fullmatch(r"[0-9a-f]{12}", jid):       # it becomes a file name
        return None
    try:
        return _read(DIR / f"{jid}.json")
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        log(f"jobstore: {jid} not readable: {type(e).__name__}")
        return None


def delete(jid: str) -> None:
    """Removes a job from disk. OSError when the disk refuses it."""
    if re.fullmatch(r"[0-9a-f]{12}", jid):
        (DIR / f"{jid}.json").unlink(missing_ok=True)
        (DIR / f"{jid}.tmp").unlink(missing_ok=True)        # left by a save that was killed
        _seen.pop(f"{jid}.json", None)


def summaries() -> list[dict]:
    out, files = [], list(DIR.glob("*.json")) if DIR.is_dir() else []
    for f in files:
        try:
            m = f.stat().st_mtime_ns
            if (kept := _seen.get(f.name, (0, {})))[0] != m:
                _seen[f.name] = kept = (m, summarize({**_read(f), "done": True}))
            out.append(kept[1])
        except (OSError, ValueError, KeyError) as e:
            log(f"jobstore: {f.name} skipped: {e}")
    for gone in set(_seen) - {f.name for f in files}:       # removed by hand or by another program
        _seen.pop(gone, None)
    return out


def should_save(kind: str, last_saved: float) -> bool:
    """Save after every tool call and at the end, and every SAVE_SECONDS in between, so a crash costs part of one reply.
    That it read untrusted text is saved at once: a task that is carried on after a crash has to ask for approval too."""
    return kind in AT_ONCE or time.time() - last_saved > SAVE_SECONDS


def load_all() -> dict[str, dict]:
    """The newest saved jobs, newest first. Nothing is ever deleted here: that is for the user to do."""
    jobs: dict[str, dict] = {}
    if not DIR.is_dir():
        return jobs
    files = sorted(DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for f in files[:IN_MEMORY]:
        try:
            rec = _read(f)
            jobs[rec["id"]] = rec
        except Exception as e:
            log(f"jobstore load {f.name} failed: {e}")
    return jobs
