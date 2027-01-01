"""The agent brain: a living plan and notes that stay in view, autonomy past the step cap, the 180B brain for
the review pass, and jobs that survive a restart on disk."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import throwaway  # noqa: F401  first: it points the server at throwaway folders
import agent
import jobstore
import nonos_local as nl
import itertools


class Brain(unittest.TestCase):
    def drive(self, script, *, auto=True, brain="", max_steps=60):
        work = Path(tempfile.mkdtemp(prefix="nl-brain-", dir=nl.SANDBOX))
        self.addCleanup(shutil.rmtree, work, True)
        job = nl.AGENT.new_job("build a thing", "driver", auto, work)
        job["brain"] = brain
        self.addCleanup(nl.AGENT.jobs.pop, job["id"], None)
        seen, models = [], []

        def fake_stream(key, msgs, **kw):
            seen.append([dict(m) for m in msgs])
            models.append(key)
            i = sum(1 for m in msgs if m["role"] == "assistant")
            if i < len(script):
                name, args = script[i]
                yield "tool_calls", [{"id": f"c{i}", "name": name, "arguments": json.dumps(args)}]
            else:
                yield "text", "DONE: done"

        # a hitting-the-cap job waits for the user; a watcher declines so the test never blocks
        def watcher():
            answered = set()
            while True:
                with job["cond"]:
                    job["cond"].wait(timeout=0.05)
                    for e in job["events"]:
                        if e["kind"] in ("ask_continue", "approve") and e["id"] not in answered:
                            answered.add(e["id"])
                            job["approvals"][e["id"]] = (e["kind"] == "approve")   # run tools: yes; keep going: no
                            job["cond"].notify_all()
                    if job["done"]:
                        return
        import threading as _t
        w = _t.Thread(target=watcher, daemon=True)
        with mock.patch.object(agent.power, "cool_pause", lambda *a: 0), \
             mock.patch.object(nl.BACKEND, "stream", fake_stream), \
             mock.patch.object(nl.BACKEND, "last_net", None, create=True), \
             mock.patch.object(nl.BACKEND, "complete", lambda *a, **k: "DONE: stopped"), \
             mock.patch.object(agent, "SIGNER", None):
            w.start()
            try:
                nl.AGENT._run(job, max_steps=max_steps)
            finally:
                w.join(timeout=2)
                for k in ("root", "net", "jid", "seen"):
                    nl._LOCAL.__dict__.pop(k, None)
        return job, seen, models

    def pins(self, msgs):
        return [m["content"] for m in msgs if m["role"] == "user" and agent._is_pin(m)]

    def test_plan_and_note_are_stored_and_pinned(self):
        job, seen, _ = self.drive([("plan", {"steps": ["[ ] build", "[ ] test"]}),
                                   ("note", {"text": "entry point is main.py"})])
        self.assertEqual(job["plan"], ["[ ] build", "[ ] test"])
        self.assertIn("entry point is main.py", job["notes"])
        self.assertTrue(any(e["kind"] == "plan" for e in job["events"]))
        self.assertEqual(self.pins(seen[-1]), [])                 # both stand right above, in the calls

    def test_the_plan_comes_back_after_some_replies_and_nothing_before_it_changes(self):
        """A change in an old message makes the model read everything after it again."""
        _, seen, _ = self.drive([("plan", {"steps": ["[ ] build"]}), ("note", {"text": "entry point is main.py"})]
                                + [("run", {"command": f"echo {n}"}) for n in range(20)])
        for before, after in itertools.pairwise(seen):
            self.assertEqual(after[:len(before)], before)
        self.assertEqual(len(self.pins(seen[-1])), 2)
        self.assertIn("entry point is main.py", self.pins(seen[-1])[0])
        self.assertEqual(next(n for n, msgs in enumerate(seen) if self.pins(msgs)), 1 + agent.PIN_EVERY)

    def test_autonomous_job_extends_past_the_cap(self):
        with mock.patch.object(agent, "HARD_CAP", 6):
            job, _, _ = self.drive([("run", {"command": "true"})] * 30, auto=True, max_steps=2)
        self.assertTrue(any(e["kind"] == "extended" for e in job["events"]))
        self.assertTrue(any(e["kind"] == "final" for e in job["events"]))

    def test_non_auto_job_asks_before_continuing(self):
        job, _, _ = self.drive([("run", {"command": "true"})] * 30, auto=False, max_steps=2)
        self.assertTrue(any(e["kind"] == "ask_continue" for e in job["events"]))

    def test_review_runs_on_the_brain(self):
        _, _, models = self.drive([("write_file", {"path": "a.txt", "content": "x"})], brain="big180")
        self.assertIn("big180", models)                          # the review pass swapped to the brain
        self.assertEqual(models[0], "driver")                    # normal steps stay on the driver

    def test_no_brain_means_no_swap(self):
        _, _, models = self.drive([("write_file", {"path": "a.txt", "content": "x"})], brain="")
        self.assertEqual(set(models), {"driver"})

    def test_a_running_job_is_saved_also_during_a_long_reply(self):
        job = nl.AGENT.new_job("long", "driver", True, nl.SANDBOX)
        self.addCleanup(nl.AGENT.jobs.pop, job["id"], None)
        self.addCleanup(lambda: (jobstore.DIR / (job["id"] + ".json")).unlink(missing_ok=True))
        nl.AGENT.emit(job, "token", part="text", text="first ")
        job["saved"] -= jobstore.SAVE_SECONDS + 1
        nl.AGENT.emit(job, "token", part="text", text="second")
        self.assertEqual(jobstore.load(job["id"])["events"][-1]["text"], "first second")

    def test_jobs_survive_a_restart(self):
        job, _, _ = self.drive([("plan", {"steps": ["[x] all done"]})])
        jobstore.save(job)
        loaded = jobstore.load_all()
        self.assertIn(job["id"], loaded)
        self.assertEqual(loaded[job["id"]]["plan"], ["[x] all done"])
        self.assertTrue(any(e["kind"] == "done" for e in loaded[job["id"]]["events"]))
        (jobstore.DIR / (job["id"] + ".json")).unlink()


if __name__ == "__main__":
    unittest.main()
