"""Deleting means deleting: a chat or a session goes with everything GGFAT kept about it, and nothing else does."""
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from project_folder import ProjectFolder, write  # first: it points the server at throwaway folders
import tempfile
import agent
import checkpoints
import erase
import jobstore
import memory_store
import project_store
import receipt
import vault

SECRET = "the-secret-plan"


class Erase(ProjectFolder):
    def setUp(self):
        super().setUp()
        keep = tempfile.TemporaryDirectory()
        self.addCleanup(keep.cleanup)
        self.home = Path(keep.name)
        self.signer = receipt.Signer(self.home)
        self.vault = vault.Vault(self.home / "chats", b"k" * 32)
        for patch in (mock.patch.object(erase, "RECEIPTS", self.home / "receipts"), mock.patch.object(erase, "HOME", self.home),
                      mock.patch.object(checkpoints, "HOME", self.home), mock.patch.object(erase, "chat_vault", lambda: self.vault),
                      mock.patch.object(jobstore, "DIR", self.home / "jobs"), mock.patch.object(memory_store, "DIR", self.home / "memory"),
                      mock.patch.object(project_store, "DIR", self.home / "projects"), mock.patch.dict(agent.AGENT.jobs, clear=True)):
            patch.start()
            self.addCleanup(patch.stop)

    def sign(self, kind, question, answer, **more):
        return self.signer.sign({"kind": kind, "input": question, "input_sha256": receipt.sha256_text(question),
                                 "output": answer, "output_sha256": receipt.sha256_text(answer), **more})["id"]

    def session(self, task, root=None):
        root = root or self.dir
        job = agent.AGENT.new_job(task, "m", True, root)
        job.update(done=True, title="")
        job["events"] = [{"kind": "final", "t": 1.0, "text": task + " done"}]
        jobstore.save(job)
        memory_store.remember(root, task, task + " done", [], "passed")
        self.sign("agent", task, "x", agent={"sandbox": str(root)})
        return job["id"]

    def left(self, text):
        return [f for f in self.home.rglob("*") if f.is_file() and text.encode() in f.read_bytes()]

    def test_a_chat_takes_its_receipts_along_and_leaves_the_others(self):
        self.sign("chat", SECRET, "answer one")
        other = self.sign("chat", "hello", "answer two")
        cid = self.vault.save([{"role": "user", "content": SECRET}, {"role": "assistant", "content": "answer one"}])["id"]
        self.assertTrue(self.left(SECRET))
        self.assertEqual(erase.chat(cid), 1)
        self.assertEqual(self.left(SECRET), [])
        self.assertIsNotNone(self.signer.load(other))

    def test_all_chats_also_takes_receipts_of_chats_deleted_long_ago(self):
        self.sign("chat", SECRET, "orphan")
        self.vault.save([{"role": "user", "content": "hi"}])
        self.assertEqual(erase.all_chats(), 1)
        self.assertEqual((self.left(SECRET), self.vault.list()), ([], []))

    def test_a_session_goes_with_its_traces_and_its_work_stays(self):
        write(self.dir, {"app.py": SECRET})
        jid = self.session(SECRET)
        checkpoints.Checkpoints(self.dir).snap("x")
        erase.session(jid)
        self.assertEqual(self.left(SECRET), [])
        self.assertFalse(checkpoints.history_of(self.dir).exists())
        self.assertTrue((self.dir / "app.py").exists())
        with self.assertRaises(KeyError):
            erase.session(jid)

    def test_another_session_in_the_folder_keeps_its_history(self):
        first, second = self.session(SECRET), self.session("other work")
        checkpoints.Checkpoints(self.dir).snap("x")
        with self.assertRaises(ValueError):
            erase.session(first, files=True)
        erase.session(first)
        self.assertEqual(self.left(SECRET), [])
        self.assertTrue(checkpoints.history_of(self.dir).exists())
        self.assertEqual([s["id"] for s in agent.AGENT.sessions()], [second])
        self.assertEqual([s["task"] for s in memory_store.recall(self.dir)], ["other work"])

    def test_only_a_folder_ggfat_made_can_go_too(self):
        with tempfile.TemporaryDirectory() as mine:
            jid = self.session("x", Path(mine))
            with self.assertRaises(ValueError):
                erase.session(jid, files=True)
            self.assertTrue(Path(mine).is_dir())
        erase.session(self.session("y"), files=True)
        self.assertFalse(self.dir.exists())

    def test_a_running_task_is_never_deleted(self):
        jid = self.session("x")
        agent.AGENT.jobs[jid]["done"] = False
        for attempt in (lambda: erase.session(jid), erase.all_sessions):
            with self.assertRaises(ValueError):
                attempt()
        self.assertIn(jid, agent.AGENT.jobs)

    def test_all_sessions(self):
        self.session(SECRET)
        project_store.save({"id": "a" * 12, "goal": SECRET, "status": "done", "milestones": []})
        self.assertEqual(erase.all_sessions(), 1)
        self.assertEqual((self.left(SECRET), agent.AGENT.sessions()), ([], []))
        self.assertTrue(self.dir.exists())

    def test_a_project_goes_with_its_last_session(self):
        one, two = self.session("one"), self.session("two")
        project_store.save({"id": "b" * 12, "goal": SECRET, "status": "done", "job": two,
                            "milestones": [{"job": one, "title": "a"}, {"job": two, "title": "b"}]})
        erase.session(one)
        self.assertTrue(self.left(SECRET))
        erase.session(two)
        self.assertEqual(self.left(SECRET), [])

    def test_nothing_is_deleted_on_its_own_and_a_name_lasts(self):
        jid = self.session("x")
        agent.AGENT.rename(jid, "My bot")
        old = jobstore.DIR / f"{jid}.json"
        os.utime(old, (1, 1))
        self.assertEqual(jobstore.load_all()[jid]["title"], "My bot")
        self.assertEqual(json.loads(old.read_text())["title"], "My bot")
        self.assertEqual(old.stat().st_mode & 0o077, 0)


if __name__ == "__main__":
    unittest.main()
