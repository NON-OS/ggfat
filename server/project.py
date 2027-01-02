"""A goal too big for one context: split into milestones, each run as its own agent job.

Every milestone starts with an empty conversation, the current map of the code and the report of the one before,
so the size of a project is not limited by the model's context. The next one starts only when the project's own
tests pass."""
from __future__ import annotations

import threading
import time
import uuid
from pathlib import Path

import handover
import project_plan
import project_store
import reasons
import review_check
from agent import AGENT
from config import log
from plan_watch import PlanWatch
from sandbox import fresh_folder, project_folder

ATTEMPTS = 3                  # how often one milestone is run before the project stops and says so
POLL_SECONDS = 1.0
OPEN = ("planning", "running")
WRITES = ("write_file", "edit_file")

BRIEF = ("{title}\n\nThis is milestone {n} of {total} of a bigger project.\nThe goal of the whole project: {goal}\n\n"
         "All milestones:\n{board}\n\nDo only milestone {n} now.\n{task}\n\nIt is done when: {check}\n"
         "Write tests that show it. Leave the later milestones alone.")
RETRY = "\n\nThe last attempt at this milestone did not finish: {why}. See what is there, then complete it."
CUT_OFF = "GGFAT was closed while it ran"
TESTS_FAIL = "the project's tests fail"
NOTHING_DONE = "it said it was done, but it changed no file and no test shows it"
FIX_FIRST = (" Run the tests first. Read the first error, read the code it points at, and fix that cause with small edits. "
             "Keep what works: do not start the files again.")


def verdict(job: dict) -> tuple[str, str]:
    """How a finished job counts for its milestone: done, untested, failed or stopped, and why."""
    events = job["events"]
    kinds = {e["kind"] for e in events}
    declined = any(e["kind"] == "ask_continue" and not job["approvals"].get(e["id"]) for e in events)
    if "stopped" in kinds or declined:
        return "stopped", "stopped by you"
    if "error" in kinds:
        return "failed", next(e["text"] for e in events if e["kind"] == "error")[:300]
    if job.get("gave_up"):
        return "failed", "the model kept repeating itself and changed nothing"
    check = next((e["verdict"] for e in reversed(events) if e["kind"] == "gate"), "")
    if check == "fail":
        return "failed", TESTS_FAIL
    if check == "pass":
        return "done", ""
    if not job.get("changed"):
        return "failed", NOTHING_DONE
    if check:
        return "untested", "no tests ran"
    if any(t.get("tool") in WRITES for t in job["trace"]):
        return "failed", "it changed files and never reported the work as done"
    return "done", ""


def brief(project: dict, index: int, why: str = "") -> str:
    """What the agent is told for one milestone."""
    stones = project["milestones"]
    board = "\n".join(f"{i}. [{'x' if m['status'] in ('done', 'untested') else ' '}] {m['title']}"
                      for i, m in enumerate(stones, 1))
    stone = stones[index]
    text = BRIEF.format(n=index + 1, total=len(stones), goal=project["goal"], board=board, title=stone["title"],
                        task=stone["task"], check=stone["check"])
    return text + (RETRY.format(why=why) if why else "") + (FIX_FIRST if why == TESTS_FAIL else "")


class Projects:
    def __init__(self) -> None:
        self._stops: dict[str, threading.Event] = {}
        self._lock = threading.Lock()
        self._watches: dict[str, PlanWatch] = {}

    def start(self, goal: str, model: str, *, auto: bool, folder: str, net: str, brain: str) -> dict:
        """Starts a project and returns it. ValueError for an empty goal or when one is already running."""
        goal = goal.strip()
        if not goal:
            raise ValueError("a project needs a goal")
        if review_check.only_a_review(goal):
            raise ValueError("A review is one task. Turn off Big project and start it again: a big project builds something, "
                             "and a milestone that only reads counts as not done")
        with self._lock:
            self._refuse_second()
            root = project_folder(folder) if folder else fresh_folder(goal)
            project = {"id": uuid.uuid4().hex[:12], "goal": goal, "root": str(root), "model": model, "brain": brain,
                       "auto": auto, "net": net, "status": "planning", "why": "", "milestones": [], "job": "",
                       "started": time.time()}
            self._launch(project)
        return project

    def resume(self, pid: str) -> dict:
        """Carries on from the first milestone that is not finished. KeyError when there is no such project."""
        with self._lock:
            self._refuse_second()
            project = project_store.load(pid)
            if project is None:
                raise KeyError(pid)
            if project["status"] == "done":
                raise ValueError("this project is finished")
            project.update(status="running" if project["milestones"] else "planning", why="")
            self._launch(project)
        return project

    def stop(self, pid: str) -> None:
        """Stops the project and the job it is running. KeyError when it is not running."""
        self._stops[pid].set()

    def current(self) -> dict | None:
        """The newest project, or None. One left open by a restart reads as stopped."""
        project = project_store.newest()
        if project and project["status"] in OPEN and project["id"] not in self._stops:
            project.update(status="stopped", why="GGFAT was restarted")
        if project and project["status"] == "planning" and (watch := self._watches.get(project["id"])):
            project["now"] = watch.shown()
        return project

    def _refuse_second(self) -> None:
        if self._stops or AGENT.current()["running"]:
            raise ValueError("the agent is already working: stop it or let it finish first")

    def _launch(self, project: dict) -> None:
        project_store.save(project)
        self._stops[project["id"]] = threading.Event()
        threading.Thread(target=self._run, args=(project,), daemon=True).start()

    def _run(self, project: dict) -> None:
        stop = self._stops[project["id"]]
        try:
            if not project["milestones"]:
                stones, tainted = project_plan.make(project["goal"], Path(project["root"]),
                                                    project["brain"] or project["model"], stop,
                                                    self._watches.setdefault(project["id"], PlanWatch()))
                project["milestones"] = stones
                project["auto"] = project["auto"] and not tainted
                project["status"] = "running"
                project_store.save(project)
            self._work(project, stop)
        except Exception as e:                       # shown on the board: a project never ends without a reason
            log(f"project {project['id']}: {e}")
            project.update(status="stopped" if stop.is_set() else "failed", why=reasons.why(e)[:300])
        finally:
            self._watches.pop(project["id"], None)
            try:
                project_store.save(project)
            finally:
                self._stops.pop(project["id"], None)

    def _work(self, project: dict, stop: threading.Event) -> None:
        for index, stone in enumerate(project["milestones"]):
            if stone["status"] in ("done", "untested"):
                continue
            why = CUT_OFF if stone["status"] == "running" else stone["why"]
            touched = self._changed_before(stone)        # whether an earlier attempt already changed files
            for _ in range(ATTEMPTS):
                if stop.is_set():
                    stone["status"], why = "stopped", "stopped by you"
                    break
                job = self._run_job(project, stone, brief(project, index, why), stop)
                stone["status"], why = verdict(job)
                if why == NOTHING_DONE and touched:      # the attempt before did the work, and this one found it complete
                    stone["status"], why = "untested", "no tests ran"
                touched = touched or bool(job.get("changed"))
                # text the agent read may have steered its report, and the report starts the next job
                project["auto"] = project["auto"] and not job["tainted"]
                if stone["status"] != "failed":
                    break
            stone["why"] = why
            if stone["status"] in ("failed", "stopped"):
                project.update(status=stone["status"], why=f"milestone {index + 1}: {why}")
                return
            project_store.save(project)
        project["status"] = "done"

    @staticmethod
    def _changed_before(stone: dict) -> bool:
        """Whether the job that last worked on this milestone wrote files, also when GGFAT was closed before it ended."""
        try:
            return bool(stone.get("job")) and bool(handover.wrote(AGENT.get(stone["job"])["events"]))
        except KeyError:                                 # its session was deleted
            return False

    def _run_job(self, project: dict, stone: dict, task: str, stop: threading.Event) -> dict:
        """One milestone as an ordinary agent job, from start to end."""
        jid = AGENT.start(task, project["model"], auto=project["auto"], net=project["net"], brain=project["brain"],
                          follow=project["job"], work=Path(project["root"]), milestone=True)
        job = AGENT.get(jid)
        project["job"] = jid
        stone.update(status="running", job=jid)
        project_store.save(project)
        while not job["done"]:
            if stop.is_set():
                job["stop"].set()
            with job["cond"]:
                job["cond"].wait(timeout=POLL_SECONDS)
        return job


PROJECTS = Projects()
