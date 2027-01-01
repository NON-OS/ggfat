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
import made_folders
import memory_store
import nonos_local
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
        self.signer.vault = lambda: self.vault
        for patch in (mock.patch.object(erase, "SIGNER", self.signer), mock.patch.object(erase, "HOME", self.home),
                      mock.patch.object(checkpoints, "HOME", self.home), mock.patch.object(erase, "chat_vault", lambda: self.vault),
                      mock.patch.object(jobstore, "DIR", self.home / "jobs"), mock.patch.object(memory_store, "DIR", self.home / "memory"),
                      mock.patch.object(made_folders, "FILE", self.home / "made-folders.json"),
                      mock.patch.object(project_store, "DIR", self.home / "projects"), mock.patch.dict(agent.AGENT.jobs, clear=True)):
            patch.start()
            self.addCleanup(patch.stop)

    def sign(self, kind, question, answer, **more):
        return self.signer.sign({"kind": kind, "input": question, "input_sha256": receipt.sha256_text(question),
                                 "output": answer, "output_sha256": receipt.sha256_text(answer), **more})["id"]

    def test_starting_ggfat_deletes_no_old_undo_history(self):
        old = self.home / "checkpoints" / "0123456789abcdef.git"
        old.mkdir(parents=True)
        os.utime(old, (0, 0))
        with (mock.patch.object(nonos_local, "HOME", self.home), mock.patch.object(nonos_local, "SANDBOX", self.home / "workspace"),
              mock.patch.object(nonos_local, "FINGERPRINTS", None), mock.patch.object(nonos_local, "log"),
              mock.patch.object(nonos_local.signing, "seal_old_receipts"), mock.patch.object(nonos_local.threading, "Thread"),
              mock.patch.object(nonos_local.signal, "signal"),
              mock.patch.object(nonos_local, "ThreadingHTTPServer") as server):
            server.return_value.serve_forever.side_effect = KeyboardInterrupt
            with self.assertRaises(KeyboardInterrupt):
                nonos_local.main()
        server.assert_called_once()
        self.assertTrue(old.is_dir())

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
        self.assertEqual(self.left(SECRET), [])                  # readable nowhere, even before it is deleted
        self.assertEqual(erase.kept()["receipts"], 2)
        self.assertEqual(erase.chat(cid), 1)
        self.assertEqual(erase.kept()["receipts"], 1)
        self.assertIsNotNone(self.signer.load(other))

    def test_old_readable_receipts_of_chats_are_encrypted_and_still_valid(self):
        self.signer.vault = None                                 # how earlier versions wrote them
        old, task = self.sign("chat", SECRET, "answer"), self.sign("agent", "a task", "done")
        before = self.signer.load(old)
        self.assertTrue(self.left(SECRET))
        self.assertEqual(self.signer.seal_old(), 0)              # without the chat store nothing is touched
        self.signer.vault = lambda: self.vault
        self.assertEqual((self.signer.seal_old(), self.signer.seal_old()), (1, 0))
        self.assertEqual(self.left(SECRET), [])
        self.assertEqual(self.signer.load(old), before)
        self.assertTrue(all(passed for _, passed, _ in receipt.verify(self.signer.load(old))))
        self.assertTrue((self.home / "receipts" / f"{task}.json").exists())

    def test_a_receipt_of_another_key_or_name_does_not_open_but_still_goes(self):
        a, b = self.sign("chat", SECRET, "a"), self.sign("chat", "b", "b")
        folder = self.home / "receipts"
        (folder / f"{a}.sealed").write_bytes((folder / f"{b}.sealed").read_bytes())
        self.assertIsNone(self.signer.load(a))
        erase.all_chats()
        self.assertEqual(list(folder.glob("*.sealed")), [])

    def test_the_hashes_of_the_models_are_not_counted_as_a_receipt(self):
        (self.home / "receipts" / receipt.HASHES).write_text("{}")
        self.assertEqual(erase.kept()["receipts"], 0)
        erase.all_chats()
        self.assertTrue((self.home / "receipts" / receipt.HASHES).exists())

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
        made_folders.record(self.dir)
        erase.session(self.session("y"), files=True)
        self.assertFalse(self.dir.exists())

    def test_a_project_the_user_put_in_the_workspace_never_goes(self):
        write(self.dir, {"work.txt": "mine"})
        jid = self.session("x")
        self.assertEqual(erase.old_sessions(1, only_look=True)["folders"], [])
        with self.assertRaises(ValueError):
            erase.session(jid, files=True)
        erase.old_sessions(1, files=True)
        self.assertTrue((self.dir / "work.txt").exists())

    def test_a_new_folder_under_the_name_of_a_made_one_is_the_users(self):
        made_folders.record(self.dir)
        self.dir.rename(other := self.dir.with_name(self.dir.name + "-moved"))
        self.addCleanup(erase.shutil.rmtree, other, True)
        self.dir.mkdir()
        self.assertFalse(made_folders.made(self.dir, 0))

    def test_a_folder_from_before_they_were_recorded_counts_by_its_birth(self):
        class Found:
            st_birthtime, st_ino = 1000.0, 1
        with mock.patch.object(Path, "stat", return_value=Found()), mock.patch.object(Path, "is_dir", return_value=True), \
                mock.patch.object(Path, "is_symlink", return_value=False):
            self.assertEqual([made_folders.made(self.dir, t) for t in (999.0, 1003.0, 9000.0)], [False, True, False])

    def test_a_running_task_is_never_deleted(self):
        jid = self.session("x")
        agent.AGENT.jobs[jid]["done"] = False
        for attempt in (lambda: erase.session(jid), erase.all_sessions):
            with self.assertRaises(ValueError):
                attempt()
        self.assertIn(jid, agent.AGENT.jobs)

    def test_cleaning_up_takes_only_what_is_old(self):
        made = {name: Path(tempfile.mkdtemp(prefix=f"nl-{name}-", dir=made_folders.SANDBOX)) for name in ("old", "shared", "busy")}
        mine = self.home / "mine"
        mine.mkdir()
        for folder in (*made.values(), mine):
            self.addCleanup(erase.shutil.rmtree, folder, True)
            write(folder, {"work.txt": "work"})
        for folder in made.values():
            made_folders.record(folder)
        for name, root in (*made.items(), ("mine", mine)):
            self.session(name, root)
        new = agent.AGENT.jobs[self.session("new one", made["shared"])]
        new["events"][0]["t"] = erase.time.time()
        running = agent.AGENT.new_job("still going", "m", True, made["busy"])
        running["events"] = [{"kind": "step", "t": 1.0}]
        seen = erase.old_sessions(1, only_look=True)
        self.assertEqual(seen, {"sessions": 3, "folders": [made["old"].name]})
        self.assertEqual(len(agent.AGENT.sessions()), 6)
        erase.old_sessions(1, files=True)
        self.assertEqual({s["task"] for s in agent.AGENT.sessions()}, {"new one", "busy", "still going"})
        self.assertEqual([f.exists() for f in (made["old"], made["shared"], made["busy"], mine / "work.txt")], [False, True, True, True])

    def test_cleaning_up_keeps_the_folders_unless_asked(self):
        folder = Path(tempfile.mkdtemp(prefix="nl-old-", dir=made_folders.SANDBOX))
        self.addCleanup(erase.shutil.rmtree, folder, True)
        made_folders.record(folder)
        self.session("old", folder)
        erase.old_sessions(1)
        self.assertEqual((agent.AGENT.sessions(), folder.is_dir()), ([], True))

    def test_a_session_takes_along_the_copy_a_killed_save_left(self):
        jid = self.session(SECRET)
        (jobstore.DIR / f"{jid}.tmp").write_text((jobstore.DIR / f"{jid}.json").read_text())
        erase.session(jid)
        self.assertEqual(self.left(SECRET), [])

    def test_cleaning_up_keeps_a_project_that_can_still_be_carried_on(self):
        project = {"id": "d" * 12, "goal": "a shop", "root": str(self.dir), "status": "failed", "milestones": [{"job": self.session("one")}]}
        project_store.save(project)
        self.assertEqual(erase.old_sessions(1)["sessions"], 0)
        self.assertTrue(project_store.load(project["id"]))
        project_store.save({**project, "status": "done"})
        self.assertEqual(erase.old_sessions(1)["sessions"], 1)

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
