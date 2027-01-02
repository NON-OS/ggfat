"""The agent loop: one job per task, tools with approval, checkpoints so every
step can be undone, and a signed receipt at the end."""

from __future__ import annotations

import hashlib
import json
import re
import threading
import time
import uuid
from pathlib import Path

import agent_checks
import circles
import cut_write
import fresh_start
import gate
import handover
import leftovers
import memory_store
import naming
import old_tests
import parking
import power
import project_memory
import repo_fetch
import review_check
import same_reply
import second_look
import several_calls
import skills
from backend import BACKEND, ContextOverflow, ModelDied
from checkpoints import Checkpoints
from context import calibrated, cut_result, fit, model_ctx, result_cap, shrink_budget
from config import BACKEND_PORT, MODELS, SANDBOX, log, receipt
from prompts import (AGENT_SYSTEM, BACK_AGAIN, BAD_ARGUMENTS, CUT_OFF, GATE_BEFORE, GATE_FAILED, GAVE_UP, GOING_ROUND, LEFTOVERS, SAME_EDIT, SAME_FAILURE,
                     EMPTY_FOLDER, FEWER_TESTS, FEWER_TESTS_STAY, KEEP_GOING, LAST_STEPS, NAMED_LINES, NOTHING_FOUND, NO_PROGRESS, NO_PYTEST, NOT_READ, NO_REPORT, NO_TICKS, NUDGE, OLD_TESTS, OLD_TESTS_STAY,
                     NOTE_AGAIN, OUT_OF_STEPS, PIN, PLAN_HELD, RAN_NO_TESTS, REPORT_DUE, REPORT_MADE, REVIEW, REVIEW_CHANGE, SAME_CALL, SAME_LOOK, SAY_AGAIN, SECOND_LOOK, WRITE_AGAIN, LOOK_HELD, NEXT_STEP, ONE_BY_ONE, ONLY_FIRST, SAY_WHAT_YOU_FOUND,
                     SMALL_TALK, SMALL_TALK_REPLY, STALLED, STALLED_LOOKING, STILL_PASSING, TESTS_PASS, THINK_ALOUD, TOOLS,
                     USER_SAID, calls_in_text)
import build_cache
import jobstore
import reading
import reasons
from git_guard import NotChecked, after_a_kill, last_look
from safety import FROM_THE_WEB, MUTATING, NEEDS_APPROVAL, fence, injection_reason, is_tainting, needs_approval, redact
from sandbox import _LOCAL, NET_MODES, fresh_folder, inside_sandbox, jail_description, project_folder
from signing import SIGNER, model_record, sign_receipt
from tools import run_tool



HARD_CAP = 300   # an autonomous job extends itself up to here, then always asks before going on


PLAN_REPEATS = 2                # the same plan sent again this often switches the plan tool off until a file changes
EMPTY_SEARCHES = 4              # searches in a row that find nothing before GGFAT suggests another way
DONE_STEP = re.compile(r"^\s*(?:[-*]\s*)?\[[xX]\]")
LOOKING = frozenset({"search", "find_symbol", "outline", "read_file", "read_files", "tree", "list_dir"})      # tools that only look
SEARCHING = LOOKING - {"read_file", "read_files"}     # in an empty folder these have nothing to look at
SAME_LOOKS = 2                  # old looks repeated this often switch that tool off
LOOKS_BACK = 2                  # new results from other tools that switch it on again, the first time
THINK = {"stuck": 700}          # tokens it may think in this kind of hard moment. Thinking ran at 5 tok/s on a hot MacBook Air
PIN_START = PIN.split(" (", 1)[0]
READING_SECONDS = 2             # between two notes about how much of the prompt is read
PIN_EVERY = 8                   # replies after which the plan and notes are shown again
LONG_EDIT = 400                 # characters. Writing 2,545 of them twice took the 180B over three minutes
THINK_ELSE = 1500               # and in the others: the review and tests that fail again
CRASHES = 2                     # times in a row the model is started again after it ended in the middle of a reply
CRASH_REST = 5                  # seconds before that: what took its memory may need a moment to let go
STALL = 5                       # repeated calls without a file change before GGFAT steps in
REPORTED = 2                    # the same in a review whose report is written: what comes next are GGFAT's own checks, so it need not wait


def _is_pin(m: dict) -> bool:
    return m["role"] == "user" and str(m.get("content") or "").startswith(PIN_START)


def _shows_plan(m: dict) -> bool:
    return _is_pin(m) or any(c["function"]["name"] == "plan" and c["function"]["arguments"] != "{}" for c in m.get("tool_calls") or [])


def wrote_files(job: dict) -> bool:
    return any(t.get("tool") in ("write_file", "edit_file") for t in job["trace"])


def still_there(msgs: list[dict], result: str) -> bool:
    """Whether the model still has this result: an old one may have been trimmed to make room, and then it may look again."""
    return any(m["role"] == "tool" and result in str(m["content"]) for m in msgs)


def file_state(args: dict) -> str:
    """Which file an edit touched and what it says now, "" when that cannot be read."""
    try:
        path = inside_sandbox(str(args.get("path", "")))
        return f"{path}:{hashlib.sha256(path.read_bytes()).hexdigest()}"
    except OSError:
        return ""


def read_arguments(text: str) -> tuple[dict, str]:
    """A tool call's arguments, and why they cannot be used, or an empty string."""
    try:
        args = json.loads(text or "{}")
    except ValueError as e:
        return {}, str(e)
    return (args, "") if isinstance(args, dict) else ({}, "it is not an object")



class Agent:
    def __init__(self) -> None:
        self.jobs: dict[str, dict] = {}
        for rec in jobstore.load_all().values():     # a restart keeps the agent history
            self.jobs[rec["id"]] = self._from_disk(rec)

    @staticmethod
    def _from_disk(rec: dict) -> dict:
        events = rec.get("events", [])
        if not any(e["kind"] == "done" for e in events):       # the page waits for an end, so it gets one
            at = events[-1]["t"] if events else rec.get("started", 0)
            left = after_a_kill(Path(rec["root"]))
            events = [*events, {"kind": "error", "t": at, "text": left or "GGFAT was closed while this task ran. Start a follow-up to go on."},
                      {"kind": "done", "t": at}]
        return {**rec, "root": Path(rec["root"]), "done": True, "events": events,
                "cond": threading.Condition(), "stop": threading.Event(), "inbox": [],
                "approvals": {}, "snaps": [tuple(s) for s in rec.get("snaps", [])], "trace": [], "nets": [], "seen": "",
                "tainted": bool(rec.get("tainted")), "taint_reason": "", "plan": rec.get("plan", []),
                "notes": rec.get("notes", []), "brain": "", "phase": None}

    def get(self, jid: str) -> dict:
        """A job by id: from memory, or an older session back from disk. KeyError when there is none."""
        if jid not in self.jobs:
            rec = jobstore.load(jid)
            if rec is None:
                raise KeyError(jid)
            self.jobs[jid] = self._from_disk(rec)
        return self.jobs[jid]

    def sessions(self) -> list[dict]:
        """Every session still kept, newest first, without its log."""
        rows = {r["id"]: r for r in jobstore.summaries()}
        for j in list(self.jobs.values()):
            if j["events"]:
                rows[j["id"]] = jobstore.summarize({**j, "root": str(j["root"])})
        return sorted(rows.values(), key=lambda r: -r["started"])

    def rename(self, jid: str, title: str) -> None:
        """Gives a session a name of its own. An empty one brings back the first line of its task."""
        job = self.get(jid)
        job["title"] = title.strip()[:120]
        jobstore.save(job)

    def new_job(self, task: str, model: str, auto: bool, work: Path, net: str = "off") -> dict:
        if net not in NET_MODES:
            raise ValueError(f"net must be one of {NET_MODES}")
        jid = uuid.uuid4().hex[:12]
        job = {"id": jid, "task": task, "model": model, "auto": auto, "net": net, "events": [], "done": False,
               "trace": [], "nets": [], "root": work, "snaps": [], "tainted": False, "taint_reason": "", "seen": "",
               "stop": threading.Event(), "approvals": {}, "cond": threading.Condition(), "inbox": [],
               "plan": [], "notes": [], "brain": "", "phase": None}
        self.jobs[jid] = job
        return job

    def summary(self, job: dict) -> dict:
        """What the page needs to show a job again after a reload, or to offer a follow-up."""
        final = next((e.get("text", "") for e in reversed(job["events"]) if e["kind"] == "final"), "")
        return {"id": job["id"], "task": job["task"], "title": job.get("title", ""), "folder": str(job["root"]), "net": job["net"],
                "model": job["model"], "started": job["events"][0]["t"] if job["events"] else time.time(),
                "ended": job["events"][-1]["t"] if job["events"] else time.time(),
                "done": job["done"], "final": final}

    def current(self) -> dict:
        """The running job, if any, and the last finished one that worked in a project folder."""
        jobs = sorted(self.jobs.values(), key=lambda j: j["events"][0]["t"] if j["events"] else 0)
        running = next((j for j in reversed(jobs) if not j["done"]), None)
        last = next((j for j in reversed(jobs) if j["done"] and j["root"] != SANDBOX), None)
        return {"running": self.summary(running) if running else None, "last": self.summary(last) if last else None}

    def start(self, task: str, model: str, *, auto: bool = False, max_steps: int = 60, folder: str = "",
              net: str = "off", follow: str = "", brain: str = "", work: Path | None = None, milestone: bool = False, again: bool = False) -> str:
        """Starts a job and returns its id. `work` is a folder already checked by the caller, in place of `folder`.
        A `milestone` of a project is always tested at the end, whatever tools it used. `again` carries on with the task of
        `follow`, which was cut off, in its folder and with its internet setting."""
        if work is None and SMALL_TALK.match(task):        # "hey" is not a job: answer, no folder, no model, no tools
            SANDBOX.mkdir(parents=True, exist_ok=True)
            job = self.new_job(task, model, auto, SANDBOX, net)
            self.emit(job, "final", text=SMALL_TALK_REPLY)
            root = job["root"]
            if job.get("fresh") and root.parent == SANDBOX and root.is_dir() and not any(root.iterdir()):
                root.rmdir()      # a fresh folder the job never wrote to: nothing to keep
            job["done"] = True
            self.emit(job, "done")
            return job["id"]
        try:
            prev = self.get(follow) if follow else None
        except KeyError:
            prev = None
        if prev and (not prev["done"] or prev["root"] == SANDBOX
                     or (folder and project_folder(folder) != prev["root"]) or (work and work != prev["root"])):
            prev = None                   # a follow-up continues a finished job's project, nothing else
        if again:
            if not prev:
                raise ValueError("this task cannot be carried on: it is still running, or it was deleted")
            task, net = prev["task"], prev["net"]
        if prev:
            work, fresh = prev["root"], False
        elif work:
            fresh = False
        else:
            work = project_folder(folder) if folder else fresh_folder(task)
            fresh = not folder
        cutoff = time.time() - 3600
        for jid in [j for j, v in self.jobs.items() if v["done"] and v["events"] and v["events"][-1]["t"] < cutoff]:
            del self.jobs[jid]   # out of memory after an hour; get() reads it back from disk if you open it again
        job = self.new_job(task, model, auto, work, net)
        # a task that is carried on may find everything done, and its work is tested all the same
        job["fresh"], job["milestone"], job["title"] = fresh, milestone or again, naming.title(task)
        job["brain"] = brain if brain and brain in MODELS and brain != model else ""
        if prev:
            job["prior"] = {**self.summary(prev), "again": again}
            job["prior"]["facts"] = handover.facts(prev["events"], steps=again or not job["prior"]["final"])
            job["plan"] = list(prev["plan"]) if again else []
            if prev["tainted"]:                         # its report is in the new task, so the caution carries on
                job["tainted"], job["taint_reason"] = True, f"continues a task that {prev['taint_reason']}"
            else:
                job["notes"] = list(prev["notes"])      # what it learned stays in view; a tainted job's notes do not carry
        threading.Thread(target=self._run, args=(job, max_steps), daemon=True).start()
        return job["id"]

    def emit(self, job: dict, kind: str, **data) -> None:
        with job["cond"]:
            job["events"].append({"kind": kind, "t": time.time(), **data})
            job["cond"].notify_all()
        if jobstore.should_save(kind, job.get("saved", 0.0)):
            job["saved"] = time.time()
            jobstore.save(job)

    def _reading(self, job: dict):
        """Tells the page how far the model is with its prompt, every two seconds at most."""
        last = [time.monotonic()]

        def told(done: int, total: int, _seconds: float) -> None:
            if total > 0 and time.monotonic() - last[0] >= READING_SECONDS:
                last[0] = time.monotonic()
                self.emit(job, "reading", done=done, total=total)
        return told

    def approve(self, jid: str, aid: str, ok: bool) -> None:
        job = self.jobs[jid]
        with job["cond"]:
            job["approvals"][aid] = ok
            job["cond"].notify_all()
        self.emit(job, "answered", id=aid, ok=ok)

    def say(self, jid: str, text: str) -> None:
        """A message from the user to a running job. The agent reads it at the start of its next step."""
        job = self.get(jid)
        text = text.strip()
        if not text:
            raise ValueError("empty message")
        if job["done"]:
            raise ValueError("this job has finished: start a follow-up instead")
        with job["cond"]:
            job["inbox"].append(text)
        self.emit(job, "said", text=text)

    def _read_inbox(self, job: dict, msgs: list) -> bool:
        """Moves the user's messages into the conversation; True when there were any."""
        with job["cond"]:
            said, job["inbox"] = job["inbox"], []
        for text in said:
            msgs.append({"role": "user", "content": USER_SAID.format(text=text)})
        return bool(said)

    def _wait_approval(self, job: dict, aid: str) -> bool:
        with job["cond"]:
            while aid not in job["approvals"] and not job["stop"].is_set():
                job["cond"].wait(timeout=1)
            return job["approvals"].get(aid, False)

    def undo(self, jid: str) -> str:
        job = self.get(jid)
        if not job["done"]:
            raise ValueError("stop the job first, then undo")
        if not job["snaps"]:
            raise ValueError("nothing to undo")
        cps = Checkpoints(job["root"])
        try:
            cps.snap("before undo")
        except RuntimeError as e:                    # going back must work also when the present state cannot be kept
            log(f"no copy of the state before undo: {e}")
        step, commit = job["snaps"].pop()
        while job["snaps"] and not cps.diff(commit):       # that step changed no file, as a test run: take back the one before
            step, commit = job["snaps"].pop()
        cps.restore(commit)
        self.emit(job, "undo", step=step)
        jobstore.save(job)
        return f"restored the folder to before step {step}"

    def _tests_failed(self, job: dict, step: int, cps: Checkpoints, room: int, may_retry: bool) -> str:
        """Runs the project's tests. What to tell the model when it must go on, else ""."""
        verdict, cmd, out = agent_checks.run_tests(job, step, cps, self.emit)
        retry = verdict == "fail" and may_retry and job["gates"] < gate.ROUNDS
        job["gates"] += retry
        job["verified"] = {"pass": "passed", "fail": "failed"}.get(verdict, "not run")
        self.emit(job, "gate", verdict=verdict, command=cmd, text=out[-4000:], round=job["gates"])
        now, before = gate.how_many(out), job.get("tests_before")
        job["fewer"] = {"now": now, "before": before} if verdict == "pass" and None not in (now, before) and now < before else {}
        if job["fewer"] and may_retry and not job.get("told_fewer"):
            job["told_fewer"] = True
            return FEWER_TESTS.format(cmd=cmd, **job["fewer"])
        if not retry:
            return ""
        job["phase"] = "stuck" if job["gates"] > 1 else None    # a second failure goes to the brain
        told = GATE_FAILED.format(cmd=cmd, n=job["gates"], most=gate.ROUNDS, before=GATE_BEFORE[job.get("baseline", "none")])
        return fence("run", f"command={cmd}", out[-room:]) + "\n" + told

    def _old_tests(self, job: dict, cps: Checkpoints, start_commit: str) -> str:
        """Once in a job: what to tell the model when it changed tests that were there before it, else ""."""
        if job.get("old_tests") or not (found := self._changed_tests(job, cps, start_commit)):
            return ""
        job["old_tests"], job["phase"] = True, "stuck"
        told = OLD_TESTS.format(lines=fence("diff", "", redact(old_tests.shown(found))[0]))
        self.emit(job, "stalled", text=told[-600:])
        return told

    def _late_report(self, job: dict, cps: Checkpoints, start_commit: str) -> str:
        """The report of a job whose model never ends it, or the plain word that there is none."""
        changes = self._changes(job, cps, start_commit)
        room = result_cap(model_ctx(MODELS.get(job["model"], {})))
        try:
            said = BACKEND.complete(job["model"], fresh_start.report_request(job["task"], cut_result("run", changes, room), job["verified"]), max_tokens=1024,
                                    temperature=0.2, stop_flag=job["stop"], think=False).split("DONE:", 1)[-1].strip() if changes else ""
        except (ModelDied, ContextOverflow) as e:       # the work is done: a missing report does not make the job fail
            log(f"agent {job['id']}: no late report: {e}")
            said = ""
        return REPORT_MADE.format(text=said) if said and not job["stop"].is_set() else NO_PROGRESS

    def _doubts(self, job: dict, cps: Checkpoints, start_commit: str) -> str:
        """What the user should know before trusting tests that pass."""
        left = self._changed_tests(job, cps, start_commit)
        return (OLD_TESTS_STAY.format(files=", ".join(left)) if left else "") + (FEWER_TESTS_STAY.format(**job["fewer"]) if job.get("fewer") else "")

    def _changes(self, job: dict, cps: Checkpoints, start_commit: str) -> str:
        try:
            return cps.lines(job.get("code_from") or start_commit)
        except RuntimeError as e:
            log(f"the changes cannot be read: {e}")
            return ""

    def _changed_tests(self, job: dict, cps: Checkpoints, start_commit: str) -> dict[str, list[str]]:
        return old_tests.changed(self._changes(job, cps, start_commit))

    def _ran_changes(self, job: dict, cps: Checkpoints, start_commit: str) -> bool:
        """Whether commands changed files: work done with `run` is tested like work done with the file tools."""
        if not any(t.get("tool") == "run" for t in job["trace"]):
            return False
        try:
            cps.snap("before the last check")
            return bool(cps.diff(start_commit).strip())
        except RuntimeError as e:
            log(f"changes cannot be read: {e}")
            return True

    def _receipt(self, job: dict, final: str) -> None:
        if not SIGNER:
            return
        nets = job["nets"]
        offline = all(n.get("offline") is True for n in nets) if nets else None
        r = sign_receipt({"kind": "agent", "model": model_record(job["model"]), "input": job["task"],
                          "input_sha256": receipt.sha256_text(job["task"]),
                          "output": final, "output_sha256": receipt.sha256_text(final),
                          "agent": {"auto": job["auto"], "steps": job["trace"], "sandbox": str(job["root"]),
                                    "net": job["net"], "tainted": job["tainted"], "taint_reason": job["taint_reason"],
                                    "sandbox_profile_sha256": receipt.sha256_text(jail_description(job["net"], job["root"]))},
                          "inference_network": {"offline": offline, "snapshots": len(nets),
                                                "sockets": sorted({s for n in nets for s in n.get("sockets", [])})}})
        if r:
            self.emit(job, "receipt", id=r["id"], model=r["model"]["fingerprint"][:12], offline=offline,
                      steps=len(job["trace"]))

    def _pin(self, job: dict) -> str:
        plan = "\n".join(job["plan"]) if job["plan"] else "(no plan yet; call plan to make one on a multi-step task)"
        notes = "\n".join(f"- {n}" for n in job["notes"]) if job["notes"] else "(none yet)"
        return PIN.format(plan=plan, notes=notes)

    def _one_by_one(self, job: dict, name: str, args: dict) -> str:
        """Refuses one more file of a repository on the web when it should take the whole repository."""
        url = str(args.get("url", ""))
        if name != "web_fetch" or not repo_fetch.is_single_file(url) or not (where := repo_fetch.locate(url)):
            return ""
        fetched, key = job.setdefault("single_files", {}), "/".join(where[:3]).lower()
        fetched[key] = fetched.get(key, 0) + 1
        return ONE_BY_ONE.format(n=repo_fetch.SINGLE_FILES, owner=where[1], name=where[2]) if fetched[key] > repo_fetch.SINGLE_FILES else ""

    def _only_reports(self, job: dict, cps: Checkpoints, start_commit: str) -> bool:
        """Whether a review left nothing but its report: the other review is for code. What is on the disk decides, not what was written:
        a script that proved a finding may be deleted again, or have got another name."""
        if not review_check.asked(job["task"]):
            return False
        try:
            return review_check.only_reports(job, Path(job["root"]), cps.left(job.get("code_from") or start_commit))
        except RuntimeError as e:
            log(f"the changes cannot be read for the review: {e}")
            return False

    def _leftovers(self, job: dict, cps: Checkpoints, start_commit: str) -> str:
        """What GGFAT itself found in the lines this job added, for the review."""
        try:
            rows = leftovers.note(cps.lines(start_commit), Path(job["root"]))
        except RuntimeError as e:
            log(f"the changes cannot be read for the review: {e}")
            return ""
        if not rows:
            return ""
        self.emit(job, "leftovers", text=rows)
        return LEFTOVERS + fence("review", "", redact(rows)[0])

    def _part_of_a_file(self, call: dict) -> dict:
        """The finished lines of a new file whose write was cut off. A file that exists is not replaced by half of one."""
        part = cut_write.finished_lines(call["arguments"]) if call["name"] == "write_file" else {}
        try:
            return {} if part and inside_sandbox(part["path"]).exists() else part
        except (OSError, ValueError):
            return {}

    def _review_gaps(self, job: dict, reply: str, msgs: list) -> str:
        """For a task that asks for a review: what it has not read, then what stands on the lines it names. "" when it may end."""
        if not review_check.asked(job["task"]):
            return ""
        root = Path(job["root"]).resolve()
        left = review_check.not_read(job, root)
        before = job.get("not_read")
        if left and len(before or []) < review_check.ROUNDS and (not before or len(left) < before[-1]):
            job["not_read"] = [*(before or []), len(left)]
            rows = "\n".join(left[:review_check.MOST_FILES])
            more = len(left) - review_check.MOST_FILES
            self.emit(job, "review", why="files", text=rows, count=len(left))
            return NOT_READ.format(files=fence("review", "", rows) + (f"\n... and {more} more files" if more > 0 else ""))
        if job.get("lines_checked"):
            return "" if job.get("looked_again") else self._second_look(job, root, reply, msgs)
        job["lines_checked"] = True
        rows = review_check.quoted(root, review_check.places(review_check.reports(job, root, reply)))
        if not rows:
            return ""
        self.emit(job, "review", why="lines")
        return NAMED_LINES + fence("review", "", redact(rows)[0])

    def _second_look(self, job: dict, root: Path, reply: str, msgs: list) -> str:
        """What a fresh reader would take out of the report. It only advises: the model that did the work decides."""
        job["looked_again"] = True
        in_files = review_check.reports(job, root, "").strip()
        ask, rows = second_look.question(job["task"], root, in_files or reply)
        if not ask:
            return ""
        self.emit(job, "review", why="second", count=len(rows))
        try:
            answer = self._aside(job, ask, 60 * len(rows) + 200, msgs)
        except (RuntimeError, OSError) as e:          # advice only: the review ends without it
            log(f"no second look at the findings: {e}")
            return ""
        out = redact(second_look.doubted(answer, rows))[0]
        self.emit(job, "review", why="doubted", text=out, count=out.count(second_look.REASON), answer=redact(answer)[0][:4000])      # why it kept one, too
        return SECOND_LOOK.format(end=WRITE_AGAIN if in_files else SAY_AGAIN) + fence("review", "", out) if out else ""

    def _aside(self, job: dict, ask: list, answer: int, msgs: list) -> str:
        """A question next to the job's own conversation. The engine holds both, unless they are too long for it: then it would
        throw the long one out and read it again, so that one waits on the disk."""
        spec = MODELS.get(job["model"], {})
        tight = spec.get("kind") == "llama" and len(json.dumps([msgs, ask])) // 3 + answer > model_ctx(spec)
        if tight:
            parking.save(BACKEND_PORT, job["model"])
        try:
            return BACKEND.complete(job["model"], ask, max_tokens=answer, temperature=0.2, stop_flag=job["stop"], think=False)
        finally:
            if tight:
                parking.restore(BACKEND_PORT, job["model"])

    def _next_step(self, job: dict) -> str:
        """The first step of the plan that is not ticked, in words for the model. One that never ticks is told what it has made:
        on 1 January the 35B had its report ready, was told to start with step one again, and went round for five minutes."""
        made = dict.fromkeys(str(t["args"].get("path", "")) for t in job["trace"] if t.get("tool") in ("write_file", "edit_file"))
        made = [name for name in made if (Path(job["root"]) / name).is_file()]
        if made and job["plan"] and not any(DONE_STEP.match(text) for text in job["plan"]):
            return NO_TICKS.format(files=", ".join(made[-5:]))
        step = next((text for text in job["plan"] if not DONE_STEP.match(text)), "")
        return NEXT_STEP.format(step=re.sub(r"^\s*(?:[-*]\s*)?\[ ?\]\s*", "", step)[:200]) if step else ""

    def _repin(self, job: dict, msgs: list) -> None:
        """Shows the plan and notes again when the model last saw them PIN_EVERY replies ago.

        They are added at the end and what stands before stays as it is. Moving them along at every step made the model read
        its own last reply again each time, whole files included: on 31 December that was most of the 26 minutes the 180B
        spent on reading in a run of 45."""
        if not (job["plan"] or job["notes"]):
            return
        since = 0
        for m in reversed(msgs):
            if _shows_plan(m):
                return
            since += m["role"] == "assistant"
            if since >= PIN_EVERY:
                break
        else:
            if not job.get("prior"):
                return                     # a short conversation: the calls that made the plan are in it
        msgs.append({"role": "user", "content": self._pin(job)})

    def _active_model(self, job: dict) -> str:
        """The 180B brain for the hard moments, the fast driver otherwise."""
        return job["brain"] if job["brain"] and job["phase"] else job["model"]

    def _known_project(self, job: dict, msgs: list, tools: list) -> int:
        """Puts what the model already read of this project before the task. How many messages that added."""
        root, model = Path(job["root"]).resolve(), job["model"]
        if job["net"] == "tor" or MODELS.get(model, {}).get("kind") != "llama":
            return 0
        known, news, marker = project_memory.recall(root, project_memory.Reader(model, BACKEND, BACKEND_PORT, msgs[0]["content"], tools))
        if not known:
            return 0
        if marker and not job["tainted"]:
            job["tainted"], job["taint_reason"] = True, f"the project contains an instruction-like phrase: {marker!r}"
            self.emit(job, "taint", reason=job["taint_reason"], step=0, tool="memory")
        if news:
            msgs[-1]["content"] = f"{news}\n\n{msgs[-1]['content']}"
        msgs[1:1] = known
        return len(known)

    def learn(self, folder: str, model: str, tell) -> int:
        """Has `model` read a project ahead of any task. How many files it then knows."""
        root = project_folder(folder).resolve()
        system = AGENT_SYSTEM.format(sandbox=root, skills=skills.catalog())
        tools = [t for t in TOOLS if t["function"]["name"] not in FROM_THE_WEB]
        return project_memory.learn(root, project_memory.Reader(model, BACKEND, BACKEND_PORT, system, tools), model_ctx(MODELS[model]), tell)

    def _run(self, job: dict, max_steps: int) -> None:
        try:
            SANDBOX.mkdir(parents=True, exist_ok=True)
            _LOCAL.root, _LOCAL.net, _LOCAL.jid, _LOCAL.seen, _LOCAL.stop = job["root"], job["net"], job["id"], "", job["stop"]
            _LOCAL.cache = build_cache.make()
            cps = Checkpoints(job["root"])
            job["start_commit"] = start_commit = cps.snap("agent start: " + job["task"][:60])
            new_project = agent_checks.is_empty(job["root"])
            ctx = model_ctx(MODELS.get(job["model"], {}))
            budget_ctx = ctx   # lowered when the server counts more tokens than fit() estimated
            msgs = [{"role": "system", "content": AGENT_SYSTEM.format(sandbox=job["root"], skills=skills.catalog())},
                    {"role": "user", "content": handover.followup(job["task"], job.get("prior"))
                     + agent_checks.briefing(job, ctx, self.emit)}]
            job["gates"], job["verified"] = 0, "not run"
            nudges = 0
            # with the internet off the web tool is not even offered; run_tool refuses it as well
            # the list stays the same for the whole job: it stands at the top of the prompt, and after a change the model reads all of it again
            tools = TOOLS if job["net"] == "tor" else [t for t in TOOLS if t["function"]["name"] not in FROM_THE_WEB]
            offered = {t["function"]["name"] for t in tools}
            keep = 2 + self._known_project(job, msgs, tools)
            failed: dict[str, int] = {}
            green = ""                        # the project's last state in which the model saw all its tests pass
            since_edit: dict[str, str] = {}   # calls made since the last file change, and what they returned
            rested = time.monotonic()
            repeats, empty, told_pytest = 0, 0, False      # empty: searches in a row without a match
            in_a_row = 0                      # the same call again and again, with nothing new in between
            left_out: list[str] = []          # calls of the last reply that were not carried out
            plans: set[str] = set()           # plans sent since the last file change
            states: set[str] = set()          # every text the edited files have had in this job
            again = 0                         # how many of them it had sent before
            off, looks, fresh, times_off = "", 0, 0, 0      # the looking tool that is off, repeats and new results that count for it
            idle, stalled = 0, False          # repeated calls since then, and whether the model was already told
            cap = max_steps
            step = 0
            while True:
                step += 1
                if step > cap:
                    if job["auto"] and cap < HARD_CAP:
                        cap = min(cap + max_steps, HARD_CAP)
                        self.emit(job, "extended", cap=cap)
                        msgs.append({"role": "user", "content": KEEP_GOING.format(n=step - 1)})
                    else:
                        aid = uuid.uuid4().hex[:8]
                        self.emit(job, "ask_continue", id=aid, steps=step - 1)
                        if self._wait_approval(job, aid):
                            cap = step - 1 + max_steps
                            msgs.append({"role": "user", "content": KEEP_GOING.format(n=step - 1)})
                        else:
                            msgs.append({"role": "user", "content": OUT_OF_STEPS})
                            last = BACKEND.complete(job["model"], msgs, max_tokens=1024, temperature=0.2,
                                                    stop_flag=job["stop"], think=False)
                            self.emit(job, "final",
                                      text=f"stopped after {step - 1} steps. " + last.split("DONE:", 1)[-1].strip())
                            break
                if job["stop"].is_set():
                    self.emit(job, "stopped")
                    break
                many = REPORTED if not stalled and review_check.has_report(job, Path(job["root"])) else STALL
                if idle >= many:
                    idle, rounds = 0, job["gates"]
                    same_reply.forget(msgs, STALL)
                    told = ((self._review_gaps(job, "", msgs) or      # its report is written: what it skips by never ending is done here
                             self._tests_failed(job, step, cps, result_cap(model_ctx(MODELS.get(job["model"], {}))) // 2, step < cap))
                            if wrote_files(job) else "")
                    if not told and stalled:
                        if not wrote_files(job):
                            looked = any(t["tool"] not in ("plan", "note", "skill") for t in job["trace"])
                            msgs.append({"role": "user", "content": SAY_WHAT_YOU_FOUND})
                            said = BACKEND.complete(job["model"], msgs, max_tokens=1024, temperature=0.2, stop_flag=job["stop"],
                                                    think=False).split("DONE:", 1)[-1].strip() if looked else ""
                            if not said or job["stop"].is_set():
                                raise RuntimeError("the model kept repeating itself and changed nothing")
                            job["gave_up"] = True
                            self.emit(job, "final", text=GAVE_UP.format(text=said))
                            break
                        self.emit(job, "final", text=self._late_report(job, cps, start_commit) + self._doubts(job, cps, start_commit))
                        break
                    if not told:
                        stalled = True
                        told = (STALLED.format(n=many, tests=TESTS_PASS if job["verified"] == "passed" else "") if wrote_files(job)
                                else STALLED_LOOKING.format(n=many))
                    self.emit(job, "stalled", text=told[-600:])
                    # a fresh start only together with what fails: else it would have nothing to go on from
                    if job["gates"] > rounds and (changes := self._changes(job, cps, start_commit)):
                        fresh_start.begin(msgs, keep, cut_result("run", changes, result_cap(ctx)), f"{self._pin(job)}\n\n{told}" if job["plan"] or job["notes"] else told)
                        job["phase"] = "stuck"
                        for remembered in (failed, since_edit, plans):      # it does not see those calls any more
                            remembered.clear()
                        again, off, looks = 0, "", 0
                    else:
                        msgs.append({"role": "user", "content": told})
                if step > 1 and (rest := power.cool_pause(power.cached_status()["thermal"], time.monotonic() - rested)):
                    self.emit(job, "cool", seconds=rest)
                    if job["stop"].wait(rest):
                        continue
                    rested = time.monotonic()
                self.emit(job, "step", n=step)
                if left_out:
                    msgs.append({"role": "user", "content": ONLY_FIRST.format(names=", ".join(left_out))})
                    left_out = []
                self._read_inbox(job, msgs)
                if step == cap - 2:
                    msgs.append({"role": "user", "content": LAST_STEPS})
                self._repin(job, msgs)
                active = self._active_model(job)
                if active != job["model"]:
                    self.emit(job, "escalate", to=active, phase=job["phase"])
                ctx = model_ctx(MODELS.get(active, {}))
                aloud = job["phase"] and MODELS.get(active, {}).get("steady_effort") == "off"
                if aloud:                   # thinking would change the first line of its prompt, and it would read everything again
                    msgs.append({"role": "user", "content": THINK_ALOUD})
                reply, thought, native, sent, same_again = "", "", [], "", False
                # the token count in fit() is an estimate; the server counts exactly. If it refuses the request as too
                # long, budget against what it counted and ask again, instead of ending the job
                for attempt in range(4):
                    shrunk = fit(msgs, calibrated(msgs, budget_ctx, lambda m, k=active, t=tools: BACKEND.count_tokens(k, m, t)), keep=keep)
                    if shrunk and any(_is_pin(m) for m in msgs):      # it reads from the change on anyway: one pin is enough
                        msgs[:] = [m for m in msgs if not _is_pin(m)] + [{"role": "user", "content": self._pin(job)}]
                    try:
                        # the hard moments (stuck, reviewing, tests failing again) get reasoning; plain steps stay fast
                        hard = bool(job["phase"]) and not aloud and THINK.get(job["phase"], THINK_ELSE)
                        for kind, piece in BACKEND.stream(active, msgs if active == job["model"] else [msgs[0], *msgs[keep - 1:]], max_tokens=8192 if hard else max(4096, min(8192, ctx // 8)), temperature=0.2,
                                                          stop_flag=job["stop"], tools=tools, think=hard,
                                                          purpose="agent", on_read=self._reading(job)):
                            if kind == "tool_calls":
                                native = piece
                                continue
                            if kind == "text":
                                reply += piece
                            elif kind == "think":
                                thought += piece
                            self.emit(job, "token", part="tool" if kind == "tool_delta" else kind, text=piece)
                            if kind == "tool_delta" and job.get("empty_edit"):
                                sent += piece
                                if same_again := job["empty_edit"] in sent:
                                    break
                        if not BACKEND.full or attempt == 3:
                            break
                        # the conversation left no room to answer: that is not the model's doing, so make room and ask again
                        reply, thought, native = "", "", []
                        budget_ctx = shrink_budget(budget_ctx, ContextOverflow("context full"), ctx)
                        log(f"agent {job['id']}: no room to answer in the context; trimming to {budget_ctx}")
                        self.emit(job, "trim", tokens=0, context=ctx)
                    except ModelDied as died:
                        job["crashes"] = job.get("crashes", 0) + 1
                        if job["crashes"] > CRASHES or attempt == 3 or job["stop"].is_set():
                            raise
                        reply, thought, native, sent = "", "", [], ""      # nothing of a half reply was carried out
                        log(f"agent {job['id']}: {died}")
                        self.emit(job, "restarted", text=str(died))
                        job["stop"].wait(CRASH_REST)
                    except ContextOverflow as over:
                        if attempt == 3 or reply or native:
                            raise
                        budget_ctx = shrink_budget(budget_ctx, over, ctx)
                        log(f"agent {job['id']}: {over.n_prompt} tokens over a {over.n_ctx} context; trimming to {budget_ctx}")
                        self.emit(job, "trim", tokens=over.n_prompt, context=over.n_ctx)
                job["crashes"] = 0
                if BACKEND.last_net:
                    job["nets"].append(BACKEND.last_net)
                job["phase"] = None
                if same_again:
                    job["empty_edit"], idle = "", idle + 1
                    told = SAME_EDIT.format(next=self._next_step(job))
                    self.emit(job, "stalled", text=told)
                    msgs.append({"role": "user", "content": told})
                    continue
                # the engine remembers the reply with its thinking: sent back without it, the next prompt would differ from there on
                kept = {"reasoning_content": thought} if thought and active == job["model"] and MODELS.get(active, {}).get("steady_effort") else {}
                calls = native or calls_in_text(reply)
                if calls:
                    c0, left_out = several_calls.as_one(calls)
                    c0["id"] = c0["id"] or f"call_{step}"
                    args, refused = read_arguments(c0["arguments"])
                    part = self._part_of_a_file(c0) if refused and BACKEND.cut else {}
                    if part:
                        args, refused, c0["arguments"] = part, "", json.dumps(part)
                    # the server parses every call in the conversation again: one it cannot read makes it refuse all
                    # later requests, so a broken call is kept without its arguments
                    msgs.append({"role": "assistant", "content": reply, **kept,
                                 "tool_calls": [{"id": c0["id"], "type": "function",
                                                 "function": {"name": c0["name"], "arguments": "{}" if refused else c0["arguments"]}}]})
                else:
                    msgs.append({"role": "assistant", "content": reply, **kept})
                if not calls:
                    wrote = wrote_files(job)
                    tested = wrote or job.get("milestone") or self._ran_changes(job, cps, start_commit)
                    if "DONE:" in reply and step <= max_steps - 4 and (told := self._review_gaps(job, reply, msgs)):
                        job["phase"] = "review"
                        msgs.append({"role": "user", "content": told})
                        continue
                    if "DONE:" in reply and tested and step <= max_steps - 4 and (told := self._old_tests(job, cps, start_commit)):
                        msgs.append({"role": "user", "content": told})
                        continue
                    if "DONE:" in reply and wrote and not job.get("reviewed") and step <= max_steps - 4 and not self._only_reports(job, cps, start_commit):
                        job["reviewed"] = True          # one review pass before handing over, on the brain if set
                        job["phase"] = "review"
                        self.emit(job, "review")
                        msgs.append({"role": "user", "content": (REVIEW if new_project else REVIEW_CHANGE) + self._leftovers(job, cps, job.get("code_from") or start_commit)})
                        continue
                    if self._read_inbox(job, msgs):     # the user wrote while it was finishing: answer that first
                        continue
                    ending = "DONE:" in reply or nudges >= 3      # a model that stops without saying so is checked too
                    if ending and tested and (told := self._tests_failed(job, step, cps, result_cap(ctx) // 2, step < cap)):
                        msgs.append({"role": "user", "content": told})
                        continue
                    if ending:
                        said = reply.split("DONE:", 1)[-1].strip() or NO_REPORT
                        self.emit(job, "final", text=said + (self._doubts(job, cps, start_commit) if tested else ""))
                        break
                    nudges += 1
                    msgs.append({"role": "user", "content": CUT_OFF if BACKEND.cut else NUDGE})
                    continue
                name = c0["name"]
                if refused:
                    told = CUT_OFF if BACKEND.cut else BAD_ARGUMENTS.format(why=refused)
                    log(f"agent {job['id']}: step {step}, {name} not run: {'cut off' if BACKEND.cut else refused}")
                    self.emit(job, "result", name=name, text=told)
                    msgs.append({"role": "tool", "tool_call_id": c0["id"], "content": told})
                    continue
                if name == "plan" and again >= PLAN_REPEATS:      # switched off, and called all the same
                    idle += 1
                    msgs.append({"role": "tool", "tool_call_id": c0["id"], "content": PLAN_HELD.format(n=again + 1)})
                    continue
                if name == off:
                    idle += 1
                    msgs.append({"role": "tool", "tool_call_id": c0["id"], "content": LOOK_HELD.format(name=name)})
                    continue
                if name not in offered:
                    msgs.append({"role": "tool", "tool_call_id": c0["id"],
                                 "content": f"ERROR: there is no such tool. The tools are: {', '.join(sorted(offered))}."})
                    continue
                self.emit(job, "tool", name=name, args=args)
                if name == "skill":
                    # the user's and GGFAT's own instructions: given as instructions, never fenced or tainting
                    text = skills.get(str(args.get("name", "")))
                    self.emit(job, "result", name=name, text=text[:400])
                    job["trace"].append({"step": step, "tool": name, "args": args, "decision": "no approval needed",
                                         "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "tainted": job["tainted"],
                                         "output_sha256": receipt.sha256_text(text) if receipt else ""})
                    msgs.append({"role": "tool", "tool_call_id": c0["id"], "content": text})
                    continue
                if name in ("plan", "note"):
                    if name == "plan":
                        before = job["plan"]
                        repeated = str(args) in plans
                        idle += repeated
                        again += repeated
                        plans.add(str(args))
                        job["plan"] = [str(x) for x in (args.get("steps") or [])][:40]
                        self.emit(job, "plan", steps=job["plan"])
                        ack = ("Plan saved. Work it top to bottom; call plan again to tick items off." if job["plan"] != before else
                               "This is the plan you already had. Do not send it again. If its first open step is already "
                               "done, tick it with [x]; if not, do it now, with a tool. If all is done, reply DONE: with the report."
                               + (self._next_step(job) if wrote_files(job) else ""))
                    else:
                        note = str(args.get("text", "")).strip()
                        known = note[:500] in job["notes"]
                        idle += known
                        if note and not known:
                            job["notes"].append(note[:500])
                            job["notes"] = job["notes"][-40:]
                        self.emit(job, "note", text=note[:500])
                        ack = NOTE_AGAIN if known else "Noted. It stays in view for the rest of the task."
                    job["trace"].append({"step": step, "tool": name, "args": args, "decision": "no approval needed",
                                         "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                         "tainted": job["tainted"], "output_sha256": ""})
                    if name == "plan" and again >= PLAN_REPEATS:
                        ack = PLAN_HELD.format(n=again + 1)
                        self.emit(job, "stalled", text=ack)
                    msgs.append({"role": "tool", "tool_call_id": c0["id"], "content": ack})
                    continue
                stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                decision = "no approval needed"
                if name in NEEDS_APPROVAL:
                    decision = "auto mode"
                if needs_approval(name, job["auto"], job["tainted"]):
                    aid = uuid.uuid4().hex[:8]
                    why = "tainted" if job["auto"] else "manual"
                    self.emit(job, "approve", id=aid, name=name, args=args, why=why,
                              taint=job["taint_reason"] if job["tainted"] else "")
                    if not self._wait_approval(job, aid):
                        msgs.append({"role": "tool", "tool_call_id": c0["id"], "content": "The user refused this action. Try another way or finish."})
                        self.emit(job, "result", name=name, text="refused by you")
                        job["trace"].append({"step": step, "tool": name, "args": args, "decision": "refused by user",
                                             "tainted": job["tainted"], "at": stamp, "output_sha256": ""})
                        continue
                    decision = "approved by user" + (" (job tainted)" if job["tainted"] else "")
                if name in MUTATING:
                    try:
                        file = inside_sandbox(str(args.get("path", ""))) if name in ("write_file", "edit_file") else None
                        job["snaps"].append((step, cps.snap(f"before step {step}: {name}", file)))
                    except PermissionError:
                        pass                         # the tool refuses the same path in a moment, and says why
                    except Exception as e:
                        log(f"checkpoint failed: {e}")
                        self.emit(job, "noundo", step=step, why=str(e)[:200])
                if name in ("write_file", "edit_file") and "baseline" not in job:
                    job["baseline"] = agent_checks.baseline(job, self.emit)
                key = name + json.dumps(args, sort_keys=True)
                if failed.get(key, 0) >= 2:
                    result = "ERROR: this exact call already failed twice. Do not repeat it: try something else, or finish with DONE:."
                    job["phase"] = "stuck"      # next turn runs on the brain if one is set
                    if name in ("write_file", "edit_file") and not stalled:
                        idle = STALL            # a third time is a circle: no need to wait for more of them
                else:
                    try:
                        bare = name in SEARCHING and agent_checks.is_empty(job["root"])
                        result = EMPTY_FOLDER if bare else self._one_by_one(job, name, args) or run_tool(name, args)
                    except Exception as e:
                        result = f"ERROR: {e}"
                if name == "get_repo" and not result.startswith("ERROR"):
                    job["code_from"] = cps.snap(f"step {step}: got a repository")      # its lines are not this job's own
                if result.startswith("ERROR") or (name == "web_fetch" and result[:4].strip().isdigit()):
                    failed[key] = failed.get(key, 0) + 1
                elif name in MUTATING:
                    failed.clear()      # the folder changed: an old failure may pass now
                if name in ("write_file", "edit_file"):
                    if result.startswith("ERROR"):
                        idle += failed[key] > 1 or result.startswith("ERROR: nothing changed")
                        if result.startswith("ERROR: nothing changed"):
                            if len(old := str(args.get("old", ""))) >= LONG_EDIT:
                                job["empty_edit"] = json.dumps(old, ensure_ascii=False)[1:-1]
                            # it has no next step in mind, so it gets one
                            result += agent_checks.tests_next(job, inside_sandbox(str(args.get("path", "")))) or self._next_step(job)
                    elif (state := file_state(args)) and state in states:
                        since_edit.clear()
                        idle += 1
                        result += BACK_AGAIN
                        job["phase"] = "stuck"
                    else:
                        states.add(state)
                        since_edit.clear()
                        plans.clear()
                        idle, stalled, again = 0, False, 0
                        off, looks, times_off = "", 0, 0
                    if part and not result.startswith("ERROR"):
                        result = cut_write.told(args)           # half a file neither compiles nor passes a test
                    elif not result.startswith("ERROR"):
                        result += agent_checks.after_edit(job, step, inside_sandbox(str(args.get("path", ""))), self.emit)
                elif since_edit.get(key) == (steady := circles.lasting(result)):
                    # the same call, the same answer, nothing edited in between: it is going round in circles
                    repeats += 1
                    idle += 1
                    if name in LOOKING and still_there(msgs, cut_result(name, redact(result)[0], result_cap(ctx))):
                        # the same text again would only invite the same call again
                        looks += 1
                        result = SAME_LOOK
                        if looks >= SAME_LOOKS and not off:
                            off, looks, fresh, times_off = name, 0, 0, times_off + 1
                            result = LOOK_HELD.format(name=name)
                            self.emit(job, "stalled", text=result)
                    else:
                        # without a next step it makes the same call again, on 31 December eight times in a row
                        error = circles.last_error(result)
                        result = (SAME_FAILURE.format(error=error) if error else SAME_CALL.format(next=self._next_step(job))) + result
                        in_a_row += 1
                        if in_a_row > 1:
                            job["phase"] = "stuck"
                else:
                    since_edit[key], in_a_row = steady, 0
                    fresh += not result.startswith("ERROR")
                    if off and fresh >= LOOKS_BACK and times_off == 1:
                        off = ""
                if name == "run":
                    if gate.RAN_NONE.search(result):
                        result += RAN_NO_TESTS
                    elif gate.all_passed(result) and job["snaps"] and job["snaps"][-1][0] == step:
                        state = job["snaps"][-1][1]         # as it was right before this run
                        result += STILL_PASSING if green and not cps.diff(green, state).strip() else ""
                        green = state
                result, hidden = redact(result)
                if hidden:
                    self.emit(job, "redacted", name=name, count=hidden)
                if name not in FROM_THE_WEB:
                    job["seen"] = (job["seen"] + "\n" + result)[-2_000_000:]
                    _LOCAL.seen = job["seen"]
                if not job["tainted"]:
                    marker = injection_reason(result)
                    reason = (f"{'got a repository' if name == 'get_repo' else 'read a web page'} ({str(args.get('url', ''))[:200]})" if is_tainting(name)
                              else f"{name} output contains an instruction-like phrase: {marker!r}" if marker else "")
                    if reason:
                        job["tainted"], job["taint_reason"] = True, reason
                        self.emit(job, "taint", reason=reason, step=step, tool=name)
                job["trace"].append({"step": step, "tool": name, "args": args, "decision": decision, "at": stamp,
                                     "tainted": job["tainted"], "output": result[:4000],
                                     "output_sha256": receipt.sha256_text(result) if receipt else ""})
                self.emit(job, "result", name=name, text=result[:4000])
                label = {"read_file": "path", "read_files": "paths", "write_file": "path", "edit_file": "path", "tree": "path", "list_dir": "path",
                         "search": "pattern", "run": "command", "web_fetch": "url", "get_repo": "url"}.get(name, "")
                lab = f"{label}={str(args.get(label, ''))[:160]}" if label and args.get(label) is not None else ""
                shown = cut_result(name, result, result_cap(ctx))
                if name in ("read_file", "read_files"):
                    review_check.saw(job, shown)
                msgs.append({"role": "tool", "tool_call_id": c0["id"], "content": fence(name, lab, shown)})
                if name == "read_file" and (said := reading.told(job, Path(job["root"]))):
                    msgs.append({"role": "user", "content": said})
                if name == "run" and not told_pytest and agent_checks.NO_PYTEST_HERE.search(result):
                    told_pytest = True
                    msgs.append({"role": "user", "content": NO_PYTEST})
                if name == "run" and (report := review_check.report_due(job, Path(job["root"]))):
                    msgs.append({"role": "user", "content": REPORT_DUE.format(n=sum(t["tool"] == "run" for t in job["trace"]), file=report)})
                if name == "search":
                    empty = empty + 1 if result.endswith("(no matches)") else 0
                    if empty >= EMPTY_SEARCHES:
                        msgs.append({"role": "user", "content": NOTHING_FOUND.format(n=empty)})
                        empty = 0
                if repeats >= 3:
                    repeats = 0
                    msgs.append({"role": "user", "content": GOING_ROUND})
            try:
                cps.snap("agent end")
                job["changed"] = changed = cps.diff(start_commit, "HEAD").strip()
                if changed:
                    self.emit(job, "changes", text=changed)
            except Exception as e:
                log(f"diff failed: {e}")
        except (Exception, NotChecked) as e:
            self.emit(job, "error", text=reasons.why(e))
        finally:
            try:
                if late := last_look(Path(job["root"]).resolve()):
                    self.emit(job, "late", text=late)
            except (Exception, NotChecked) as e:
                self.emit(job, "error", text=reasons.why(e))
            finals = [e["text"] for e in job["events"] if e["kind"] == "final"]
            if finals and not job["tainted"] and job["trace"]:
                memory_store.remember(job["root"], job["task"], finals[-1], job["notes"], job["verified"])
            try:
                self._receipt(job, finals[-1] if finals else "")
            except Exception as e:          # a job must always end, receipt or not
                log(f"agent receipt failed: {e}")
            parking.clear()
            job["done"] = True
            self.emit(job, "done")
            if cache := getattr(_LOCAL, "cache", None):
                build_cache.drop(cache)
            for k in ("root", "net", "jid", "seen", "stop", "cache", "held", "made", "git"):
                _LOCAL.__dict__.pop(k, None)


AGENT = Agent()
