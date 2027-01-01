"""A disk that is full costs the new text and never the old one."""
import contextlib
import os
import resource
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from project_folder import ProjectFolder  # first: it points the server at throwaway folders
import jobstore
import memory_store
import project_files
import project_store
import receipt
import safe_write
import speeds
import tuned
import vault

LONG = "x" * 100_000


@contextlib.contextmanager
def full_disk(room=1000):
    """No file can grow beyond `room` bytes: like a full disk, a write ends with an error after a part of it."""
    soft, hard = resource.getrlimit(resource.RLIMIT_FSIZE)
    resource.setrlimit(resource.RLIMIT_FSIZE, (room, hard))
    try:
        yield
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, (soft, hard))


class TheProject(ProjectFolder):
    def test_a_file_the_agent_changes_keeps_its_old_text(self):
        file = self.dir / "work.py"
        file.write_text("precious")
        with full_disk(), self.assertRaises(OSError):
            project_files.write_text(self.dir, file, LONG)
        self.assertEqual([(f.name, f.read_text()) for f in self.dir.iterdir()], [("work.py", "precious")])

    def test_a_changed_script_can_still_be_run(self):
        file = self.dir / "run.sh"
        file.write_text("old")
        file.chmod(0o750)
        project_files.write_text(self.dir, file, "new")
        self.assertEqual((file.read_text(), file.stat().st_mode & 0o777), ("new", 0o750))

    @unittest.skipIf(os.geteuid() == 0, "root may write to every file")
    def test_a_file_locked_against_writing_stays_as_it_is(self):
        file = self.dir / "locked"
        file.write_text("old")
        file.chmod(0o444)
        with self.assertRaises(PermissionError):
            project_files.write_text(self.dir, file, "new")
        self.assertEqual(file.read_text(), "old")

    def test_a_link_is_not_written_through(self):
        (self.dir / "real").write_text("old")
        (self.dir / "link").symlink_to("real")
        with self.assertRaises(OSError):
            project_files.write_text(self.dir, self.dir / "link", "new")
        self.assertEqual((self.dir / "real").read_text(), "old")


class WhatGgfatKeeps(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)

    def test_nothing_it_keeps_is_lost(self):
        chats = vault.Vault(self.home / "chats", bytes(32))
        cid = chats.save([{"role": "user", "content": "old"}])["id"]
        job = {"id": "a" * 12, "task": "old", "model": "m", "net": "off", "root": "/x", "done": True, "events": []}
        project = {"id": "b" * 12, "goal": "old"}
        folder = Path("/some/folder")
        patches = [mock.patch.object(module, name, self.home / to) for module, name, to in (
            (jobstore, "DIR", "jobs"), (project_store, "DIR", "projects"), (memory_store, "DIR", "memory"),
            (speeds, "FILE", "speeds.json"), (tuned, "FILE", "tuned.json"))]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        jobstore.save(job)
        project_store.save(project)
        memory_store.remember(folder, "old", "done", [], "pass")
        memory_store.remember(folder, "other", "done", [], "pass")
        speeds.note("m", {"predicted_n": 50, "predicted_per_second": 7.0})
        tuned.keep("m", 7, 5, args=["--old"])
        before = {f: f.read_bytes() for f in self.home.rglob("*") if f.is_file()}
        self.assertEqual(len(before), 6)
        with full_disk(20):
            for save in (lambda: chats.save([{"role": "user", "content": LONG}], cid), lambda: jobstore.save({**job, "task": LONG}),
                         lambda: project_store.save({**project, "goal": LONG}), lambda: memory_store.remember(folder, LONG, LONG, [], "pass"),
                         lambda: memory_store.forget(folder, "other"), lambda: speeds.note("n" * 99, {"predicted_n": 50, "predicted_per_second": 9.0}),
                         lambda: tuned.keep("m", 9, 7, args=[LONG])):
                with contextlib.suppress(OSError):
                    save()
        self.assertEqual({f: f.read_bytes() for f in self.home.rglob("*") if f.is_file()}, before)

    def test_a_key_is_whole_or_not_there(self):
        for make in (lambda: vault.load_key(self.home, use_keychain=False), lambda: receipt.Signer(self.home)):
            with full_disk(20), self.assertRaises(OSError):
                make()
            self.assertEqual([f for f in self.home.rglob("*") if f.is_file()], [])

    def test_an_empty_key_from_a_full_disk_is_made_again(self):
        (self.home / "receipts").mkdir()
        for name in ("chats.key", "receipts/device.key"):
            (self.home / name).touch()
        self.assertEqual(len(vault.load_key(self.home, use_keychain=False)[0]), 32)
        self.assertTrue(receipt.Signer(self.home).sign({"kind": "agent"})["signature"])

    def test_a_key_that_is_there_is_never_written_over(self):
        safe_write.write(self.home / "k", "first", new=True)
        with self.assertRaises(FileExistsError):
            safe_write.write(self.home / "k", "second", new=True)
        self.assertEqual((self.home / "k").read_text(), "first")


if __name__ == "__main__":
    unittest.main()
