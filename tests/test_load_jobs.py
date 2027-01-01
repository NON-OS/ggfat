"""A server left running for hours does not grow in memory: every finished job is released once it ages out.

The hour-eviction in Agent.start removes a done job from Agent.jobs after an hour; get() reads it back from disk if
the user opens it again. This drives the real Agent._run over many jobs with a stand-in model, ages each one out the
way the server does, and shows nothing (a thread, a global, a receipt, the memory store) still holds it."""

import gc
import sys
import threading
import time
import unittest
import weakref
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import throwaway  # noqa: F401  first: it points the server at throwaway folders
import agent
import jobstore
import nonos_local as nl
from project_folder import ProjectFolder


class Probe:
    """A job is a plain dict and cannot be weak-referenced, so a job carries one of these to watch it be collected."""


def rss_mib() -> float:
    """What this process holds now. Only Linux says it without another program, so elsewhere the released jobs alone are the proof."""
    status = Path("/proc/self/status")
    return int(status.read_text().split("VmRSS:")[1].split()[0]) / 1024 if status.exists() else 0.0


class LoadJobs(ProjectFolder):
    def run_job(self) -> weakref.ref:
        """Runs one whole job with a stand-in model that finishes at once, then ages it out as the server does."""
        job = nl.AGENT.new_job("look at the code", "driver", True, self.dir, "off")
        job["probe"], jid = Probe(), job["id"]
        watch = weakref.ref(job["probe"])

        def stand_in(key, msgs, **kw):
            yield "text", "DONE: looked"

        with mock.patch.object(agent.power, "cool_pause", lambda *a: 0), \
                mock.patch.object(nl.BACKEND, "stream", stand_in), \
                mock.patch.object(nl.BACKEND, "last_net", None, create=True), \
                mock.patch.object(agent, "SIGNER", None), \
                mock.patch.object(jobstore, "save", lambda *a, **k: None):
            nl.AGENT._run(job, max_steps=60)
        self.assertTrue(job["done"])
        nl.AGENT.jobs.pop(jid, None)                      # the hour-eviction in start() does exactly this
        (jobstore.DIR / (jid + ".json")).unlink(missing_ok=True)
        del job
        return watch

    def test_every_finished_job_is_released_and_memory_stays_flat(self):
        self.run_job()                                    # warm up caches and imports before the baseline
        gc.collect()
        before, base, watches = rss_mib(), len(nl.AGENT.jobs), []
        for _ in range(150):
            watches.append(self.run_job())
        gc.collect()
        alive = [w for w in watches if w() is not None]
        self.assertEqual(alive, [], f"{len(alive)} finished jobs were never released")
        self.assertEqual(len(nl.AGENT.jobs), base, "jobs piled up in memory")
        self.assertLess(rss_mib() - before, 40, "memory grew over 150 jobs")

    def seed(self, jid: str, done: bool, age: float) -> None:
        nl.AGENT.jobs[jid] = {"id": jid, "done": done, "root": self.dir, "events": [{"kind": "x", "t": time.time() - age}],
                              "task": "t", "model": "driver", "auto": True, "net": "off", "trace": [], "snaps": [],
                              "notes": [], "tainted": False, "title": "t", "stop": threading.Event()}
        self.addCleanup(nl.AGENT.jobs.pop, jid, None)

    def test_starting_a_job_drops_done_jobs_past_the_hour_and_keeps_the_rest(self):
        self.seed("old_done", True, 4000)        # done and over an hour old: evicted
        self.seed("new_done", True, 10)          # done but recent: kept
        self.seed("running", False, 4000)        # not done, however old: kept
        held = type("T", (), {"start": lambda s: None})
        with mock.patch.object(agent, "fresh_folder", lambda t: self.dir), \
                mock.patch.object(agent.naming, "title", lambda t: "t"), \
                mock.patch.object(agent.Agent, "_run", lambda *a, **k: None), \
                mock.patch.object(agent.threading, "Thread", lambda *a, **k: held()):
            jid = nl.AGENT.start("fix the parser", "driver")
        self.addCleanup(nl.AGENT.jobs.pop, jid, None)
        self.assertNotIn("old_done", nl.AGENT.jobs)
        self.assertIn("new_done", nl.AGENT.jobs)
        self.assertIn("running", nl.AGENT.jobs)
        self.assertIn(jid, nl.AGENT.jobs)


if __name__ == "__main__":
    unittest.main()
