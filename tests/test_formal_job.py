"""Nothing is lost when a job is saved and read back: server/jobstore.py against formal/NonosFormal/Job.lean.

The real `save` and the real way back, `AGENT._from_disk`, with jobs of random content, and a program that is killed while it saves.
"""

import contextlib
import itertools
import os
import random
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import throwaway  # noqa: F401  first: it points the server at throwaway folders
import agent
import jobstore
from lean_model import verdicts

# What a job only has while it runs. The mark that it read something from outside is kept, and the reason for it is only shown.
WHILE_IT_RUNS = {"auto", "trace", "nets", "seen", "stop", "approvals", "cond", "inbox", "brain", "phase", "taint_reason"}
LETTERS = "ab é\"\\{日"


class SavedJob(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for where, name, value in ((jobstore, "DIR", Path(folder.name) / "jobs"), (jobstore, "log", lambda _: None)):
            changed = mock.patch.object(where, name, value)
            changed.start()
            self.addCleanup(changed.stop)
        self.rng = random.Random(20270110)

    def text(self, most=6):
        return "".join(self.rng.choices(LETTERS, k=self.rng.randint(0, most)))

    def log(self, most=14):
        return [{"kind": "token", "part": self.rng.choice([0, 0, 1]), "text": self.text(), "t": n} if self.rng.random() < 0.8 else
                {"kind": "result", "text": self.text(), "t": n} for n in range(self.rng.randint(1, most))]

    def job(self):
        made = agent.AGENT.new_job(self.text(), "driver", self.rng.random() < 0.5, Path("/work") / self.text().replace("/", ""), "tor")
        agent.AGENT.jobs.pop(made["id"])
        made.update(title=self.text(), done=True, plan=[self.text() for _ in range(3)], notes=[self.text()], tainted=self.rng.random() < 0.5,
                    snaps=[(n, f"{n:040x}") for n in range(self.rng.randrange(4))], events=[*self.log(), {"kind": "done", "t": 99}])
        return made

    def test_the_log_on_disk_says_what_the_log_in_memory_said(self):
        cases, real = [], []
        for _ in range(800):
            log = self.log()
            cases.append("J " + ",".join(f"{e['part']}:{e['text'].encode().hex() or '-'}" if e["kind"] == "token" else str(e["t"]) for e in log))
            real.append(",".join(f"{e['part']}:{e['text']}" if e["kind"] == "token" else str(e["t"]) for e in jobstore._coalesce(log)))
        for case, got, lean in zip(cases, real, verdicts(cases), strict=True):
            self.assertEqual(got, lean, case)

    def test_every_field_comes_back(self):
        for _ in range(60):
            job = self.job()
            jobstore.save(job)
            for back in (agent.AGENT._from_disk(jobstore.load(job["id"])), agent.AGENT._from_disk(jobstore.load_all()[job["id"]])):
                for field in job.keys() - WHILE_IT_RUNS - {"events"}:
                    self.assertEqual(back[field], job[field], f"{field} is lost: save it, or say above that it only counts while the job runs")
                self.assertEqual(back["events"], jobstore._coalesce(job["events"]))

    @unittest.skipUnless(hasattr(os, "fork"), "needs fork")
    def test_a_program_killed_while_it_saves_leaves_the_job_as_it_was_or_as_it_is(self):
        kept, self.lines = {"before": 0, "after": 0}, self.lines_of_a_save()
        for _ in range(150):
            job = self.job()
            job["events"] = job["events"][-3:]
            jobstore.save(job)
            before = (jobstore.DIR / f"{job['id']}.json").read_bytes()
            job["notes"] = [*job["notes"], "one more"]
            self.killed_while_saving(job, self.rng.randrange(self.lines))
            now = jobstore.load(job["id"])
            self.assertIsNotNone(now, "the job does not open any more")
            self.assertIn(now["notes"], (job["notes"], job["notes"][:-1]))
            self.assertEqual({**now, "notes": []}, {**jobstore.json.loads(before), "notes": []})
            kept["after" if now["notes"] == job["notes"] else "before"] += 1
        self.assertGreater(min(kept.values()), 10, kept)

    def lines_of_a_save(self):
        count = itertools.count()

        def trace(_, event, __):
            if event == "line":
                next(count)
            return trace
        job, old = self.job(), sys.gettrace()
        sys.settrace(trace)
        try:
            jobstore.save(job)
        finally:
            sys.settrace(old)
        return next(count)

    def killed_while_saving(self, job, line):
        pid = os.fork()
        if pid == 0:
            left = itertools.count(line, -1)

            def trace(_, event, __):        # every line counts, those of the library that writes the file too
                if event == "line" and next(left) == 0:
                    os._exit(0)
                return trace
            with contextlib.suppress(BaseException):
                sys.settrace(trace)
                jobstore.save(job)
            os._exit(0)
        self.assertEqual(os.waitpid(pid, 0)[1], 0)


if __name__ == "__main__":
    unittest.main()
