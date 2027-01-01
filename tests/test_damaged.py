"""A power cut or a bad disk can leave any file of GGFAT's own empty, full of zeros or with something else in it.
GGFAT starts all the same, says what it cannot use, and never puts a new key in the place of the one that opens the chats."""
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from project_folder import ProjectFolder  # first: it points the server at throwaway folders
import config
import http_api
import jobstore
import project_files
import project_store
import receipt
import setup_models
import vault

DAMAGED = (bytes(300), b"[]", b"{}", b"7", b'{"id": 1, "events": 7}', b"\xff\xfe\x00")


class Damaged(ProjectFolder):
    def setUp(self):
        super().setUp()
        keep = tempfile.TemporaryDirectory()
        self.addCleanup(keep.cleanup)
        self.home = Path(keep.name)

    def each(self, path):
        for data in DAMAGED:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            yield data

    def test_the_key_of_the_chats_is_never_replaced(self):
        path = self.home / "chats.key"
        for data in self.each(path):
            with self.assertRaisesRegex(RuntimeError, "key of your chats, is damaged"):
                vault.load_key(self.home, use_keychain=False)
            self.assertEqual(path.read_bytes(), data)

    def test_a_damaged_signing_key_is_kept_and_a_new_one_signs(self):
        folder = self.home / "receipts"
        for data in self.each(folder / "device.key"):
            with mock.patch("sys.stderr"):
                signer = receipt.Signer(self.home)
            self.assertTrue(signer.sign({"kind": "agent"})["signature"])
            self.assertIn(data, [f.read_bytes() for f in folder.glob("device.key.damaged-*")])
            self.assertEqual(receipt.Signer(self.home).pub_hex, signer.pub_hex)

    def test_a_damaged_list_of_models_means_the_ones_ggfat_comes_with(self):
        for _ in self.each(self.home / "models.json"):
            self.assertEqual(config.registry(mine=self.home / "models.json"), config.registry(mine=self.home / "none.json"))

    def test_setup_keeps_a_damaged_list_as_a_backup_and_writes_a_new_one(self):
        catalog, path = json.loads((config.ROOT / "server" / "catalog.json").read_text()), self.home / "models.json"
        first = next(iter(setup_models.by_id(catalog)))
        for data in self.each(path):
            if data in (b"{}", DAMAGED[4]):                 # a list of its own, if an odd one
                continue
            said = []
            setup_models.register([first], catalog, default=first, path=path, log=said.append)
            self.assertEqual(next(iter(json.loads(path.read_text()))), first)
            self.assertEqual((self.home / "models.json.bak").read_bytes(), data)
            self.assertIn("damaged", said[0])

    def test_a_damaged_task_or_project_is_left_out(self):
        with mock.patch.object(jobstore, "DIR", self.home / "jobs"), mock.patch.object(project_store, "DIR", self.home / "projects"):
            for _ in self.each(jobstore.DIR / f"{'a' * 12}.json"):
                self.assertEqual((jobstore.load("a" * 12), jobstore.load_all(), jobstore.summaries()), (None, {}, []))
            for _ in self.each(project_store.DIR / f"{'a' * 12}.json"):
                self.assertIsNone(project_store.newest())

    def test_the_page_hears_why_the_chats_cannot_be_opened(self):
        def damaged():
            raise RuntimeError("the key is damaged")
        server = ThreadingHTTPServer(("127.0.0.1", 0), http_api.Handler)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        with mock.patch.object(http_api, "chat_vault", damaged), \
                self.assertRaises(urllib.error.HTTPError) as raised:
            urllib.request.urlopen(f"http://127.0.0.1:{server.server_port}/api/chats", timeout=10)
        self.addCleanup(raised.exception.close)
        self.assertEqual(json.loads(raised.exception.read()), {"error": "the key is damaged"})

    def test_a_file_is_on_the_disk_before_it_takes_the_old_ones_place(self):
        order = []
        sync, replace = os.fsync, os.replace
        with mock.patch.object(os, "fsync", lambda fd: (order.append("sync"), sync(fd))), \
                mock.patch.object(os, "replace", lambda *a, **kw: (order.append("replace"), replace(*a, **kw))):
            project_files.write_text(self.dir, self.dir / "a.py", "x = 1\n")
        self.assertEqual(order, ["sync", "replace"])


if __name__ == "__main__":
    unittest.main()
