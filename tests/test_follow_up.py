"""A follow-up task continues the last job's project and carries what was done; a reload finds the running job."""
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import throwaway  # noqa: F401  first: it points the server at throwaway folders
import nonos_local as nl
import agent
import handover
from handover import followup


class FollowUp(unittest.TestCase):
    def setUp(self):
        self.work = Path(tempfile.mkdtemp(prefix="nl-follow-", dir=nl.SANDBOX))
        self.addCleanup(shutil.rmtree, self.work, True)
        self.prev = nl.AGENT.new_job("build csv2json", "fake", True, self.work)
        nl.AGENT.emit(self.prev, "final", text="csv2json with 27 tests")
        self.prev["done"] = True
        self.addCleanup(lambda: [nl.AGENT.jobs.pop(j, None) for j in list(nl.AGENT.jobs)])

    def start(self, **kw):
        with mock.patch.object(nl.AGENT, "_run"):
            return nl.AGENT.jobs[nl.AGENT.start("now add a --pretty flag", "fake", auto=True, **kw)]

    def test_continues_in_the_same_folder_with_the_report(self):
        job = self.start(follow=self.prev["id"])
        self.assertEqual(job["root"], self.work)
        msg = followup(job["task"], job["prior"])
        self.assertIn("build csv2json", msg)
        self.assertIn("csv2json with 27 tests", msg)
        self.assertIn("now add a --pretty flag", msg)

    def test_a_task_carried_on_after_a_crash_still_asks_when_it_had_read_the_web(self):
        job = nl.AGENT.new_job("read a page", "fake", True, self.work)
        nl.AGENT.emit(job, "step", n=1)
        job["tainted"], job["taint_reason"] = True, "read a web page"
        nl.AGENT.emit(job, "taint", reason="read a web page")
        nl.AGENT.jobs = {}                            # GGFAT was killed here: only what is on the disk is left
        self.assertTrue(self.start(follow=job["id"], again=True)["tainted"])

    def test_a_different_folder_is_a_new_job(self):
        other = Path(tempfile.mkdtemp(prefix="nl-other-", dir=nl.SANDBOX))
        self.addCleanup(shutil.rmtree, other, True)
        with mock.patch.object(agent, "project_folder", lambda f: Path(f).resolve()):
            job = self.start(follow=self.prev["id"], folder=str(other))
        self.assertEqual(job["root"], other.resolve())
        self.assertNotIn("prior", job)

    def test_unknown_or_running_job_is_not_followed(self):
        self.prev["done"] = False
        job = self.start(follow=self.prev["id"])
        self.assertNotEqual(job["root"], self.work)
        self.assertNotIn("prior", job)
        shutil.rmtree(job["root"], True)
        job = self.start(follow="nope")
        self.assertNotIn("prior", job)
        shutil.rmtree(job["root"], True)

    def cut_off(self, *events):
        """The job before, closed in the middle of its work and read back from disk."""
        self.prev["events"] = [{"t": 1.0, **e} for e in events]
        self.prev["done"] = True

    WORK = ({"kind": "plan", "steps": ["[x] parser", "[ ] writer"]},
            {"kind": "tool", "name": "write_file", "args": {"path": "parser.py", "content": "x"}}, {"kind": "result", "name": "write_file", "text": "wrote"},
            {"kind": "tool", "name": "edit_file", "args": {"path": "gone.py"}}, {"kind": "result", "name": "edit_file", "text": "ERROR: no such file"},
            {"kind": "gate", "verdict": "fail", "command": "python3 -m unittest", "text": "exit 1\nFAIL: test_quotes"},
            {"kind": "tool", "name": "run", "args": {"command": "python3 parser.py"}}, {"kind": "result", "name": "run", "text": "exit 1\nValueError: quote"})

    def test_a_cut_off_task_goes_on_from_what_was_recorded(self):
        self.cut_off(*self.WORK, {"kind": "error", "text": "GGFAT was closed while this task ran"}, {"kind": "done"})
        self.prev["plan"] = ["[x] parser", "[ ] writer"]
        with mock.patch.object(nl.AGENT, "_run"):
            job = nl.AGENT.jobs[nl.AGENT.start("", "fake", auto=True, follow=self.prev["id"], again=True)]
        self.assertEqual((job["task"], job["root"], job["plan"]), ("build csv2json", self.work, ["[x] parser", "[ ] writer"]))
        message = followup(job["task"], job["prior"])
        for fact in ("build csv2json", "[ ] writer", "parser.py", "test_quotes", "ValueError: quote", "Do not begin again"):
            self.assertIn(fact, message)
        self.assertNotIn("gone.py,", message)

    def test_a_task_that_runs_or_is_gone_is_not_carried_on(self):
        self.prev["done"] = False
        for jid in (self.prev["id"], "0" * 12):
            with self.subTest(jid), self.assertRaises(ValueError):
                nl.AGENT.start("", "fake", auto=True, follow=jid, again=True)

    def test_a_follow_up_hears_of_failed_tests_whatever_the_report_says(self):
        self.cut_off(*self.WORK, {"kind": "final", "text": "All done, everything passes"}, {"kind": "done"})
        message = followup("go on", self.start(follow=self.prev["id"])["prior"])
        self.assertIn("All done", message)
        self.assertIn("FAILED", message)
        self.assertNotIn("Its last steps", message)

    def test_text_from_files_stays_fenced_in_a_handover(self):
        facts = handover.facts([{"t": 1.0, **e} for e in self.WORK], steps=True)
        self.assertLess(facts.index("<<<UNTRUSTED tool=steps"), facts.index("ValueError: quote"))

    def test_plain_task_is_unchanged(self):
        self.assertEqual(followup("fix it", None), "fix it")

    def test_current_finds_running_and_last(self):
        cur = nl.AGENT.current()
        self.assertIsNone(cur["running"])
        self.assertEqual(cur["last"]["id"], self.prev["id"])
        running = nl.AGENT.new_job("long job", "fake", True, self.work)
        nl.AGENT.emit(running, "step", n=1)
        time.sleep(0.01)
        self.assertEqual(nl.AGENT.current()["running"]["id"], running["id"])


if __name__ == "__main__":
    unittest.main()
