"""Shared by the agent tests: a throwaway project folder, and the agent loop driven by a scripted model."""
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("NONOS_LOCAL_SANDBOX", tempfile.mkdtemp(prefix="nl-sandbox-"))
os.environ.setdefault("NONOS_LOCAL_JOBS", tempfile.mkdtemp(prefix="nl-jobs-"))
os.environ.setdefault("NONOS_LOCAL_MEMORY", tempfile.mkdtemp(prefix="nl-memory-"))
os.environ.setdefault("NONOS_LOCAL_PROJECTS", tempfile.mkdtemp(prefix="nl-projects-"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import agent
import jobstore
import nonos_local as nl


def write(base: Path, files: dict) -> Path:
    for name, text in files.items():
        (base / name).parent.mkdir(parents=True, exist_ok=True)
        (base / name).write_text(text)
    return base


class ProjectFolder(unittest.TestCase):
    def setUp(self):
        nl.SANDBOX.mkdir(parents=True, exist_ok=True)
        self.dir = Path(tempfile.mkdtemp(prefix="nl-project-", dir=nl.SANDBOX)).resolve()
        self.addCleanup(shutil.rmtree, self.dir, True)


class ScriptedAgent(ProjectFolder):
    BAD, GOOD = "def add(a, b):\n    return a - b\n", "def add(a, b):\n    return a + b\n"
    TEST = ("import unittest\nfrom calc import add\nclass T(unittest.TestCase):\n    def test_add(self):\n"
            "        self.assertEqual(add(2, 2), 4)\n")

    def drive(self, replies, *, auto=True, task="fix add"):
        """Runs one job. A reply is text or (tool, arguments). Returns the job and the messages of every request."""
        job = nl.AGENT.new_job(task, "driver", auto, self.dir)
        self.addCleanup(nl.AGENT.jobs.pop, job["id"], None)
        self.addCleanup(lambda: (jobstore.DIR / (job["id"] + ".json")).unlink(missing_ok=True))
        seen, it = [], iter(replies)
        self.offered = []                   # the tool names of every request

        def fake_stream(key, msgs, **kw):
            seen.append([dict(m) for m in msgs])
            self.offered.append({t["function"]["name"] for t in kw["tools"]})
            r = next(it, "DONE: done")
            if isinstance(r, tuple):
                yield "tool_calls", [{"id": f"c{len(seen)}", "name": r[0], "arguments": json.dumps(r[1])}]
            else:
                yield "text", r

        def click():                        # the user allows everything
            while not job["done"]:
                with job["cond"]:
                    for e in job["events"]:
                        if e["kind"] == "approve":
                            job["approvals"].setdefault(e["id"], True)
                    job["cond"].notify_all()
                    job["cond"].wait(timeout=0.05)
        t = threading.Thread(target=click, daemon=True)
        t.start()
        with mock.patch.object(agent.power, "cool_pause", lambda *a: 0), mock.patch.object(nl.BACKEND, "stream", fake_stream), \
                mock.patch.object(nl.BACKEND, "last_net", None, create=True), mock.patch.object(agent, "SIGNER", None):
            nl.AGENT._run(job, max_steps=60)
        t.join(timeout=2)
        return job, seen
