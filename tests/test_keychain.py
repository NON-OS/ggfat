"""The key of the chats is made once. An error of the Keychain never leads to another key: every chat would be lost with the first."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import throwaway  # noqa: F401  first: it points the server at throwaway folders
import chats
import http_api
import project_memory
import vault


class TheKeychain(unittest.TestCase):
    """The program `security` of a Mac, played by this test."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home, self.entry, self.fails = Path(tmp.name), None, 0
        patch = mock.patch.object(vault.subprocess, "run", self.security)
        patch.start()
        self.addCleanup(patch.stop)

    def security(self, argv, input="", **kw):
        if self.fails == "nobody answers":
            raise subprocess.TimeoutExpired(argv, 20)
        if self.fails:
            return subprocess.CompletedProcess(argv, self.fails, "", "refused")
        if argv[1] == "-i":
            if self.entry and " -U " not in input:
                return subprocess.CompletedProcess(argv, 45, "", "already there")
            self.entry = input.split(" -w ")[1].strip()
            return subprocess.CompletedProcess(argv, 0, "", "")
        return subprocess.CompletedProcess(argv, 0 if self.entry else 44, self.entry or "", "")

    def test_a_locked_keychain_never_costs_the_key(self):
        key, where = vault.load_key(self.home, use_keychain=True)
        for self.fails in (36, 51, 128, "nobody answers"):
            with self.subTest(self.fails), self.assertRaisesRegex(vault.KeyRefused, "Unlock it"):
                vault.load_key(self.home, use_keychain=True)
        self.fails = 0
        self.assertEqual((vault.load_key(self.home, use_keychain=True), where), ((key, "keychain"), "keychain"))

    def test_the_page_is_told_why_it_gets_no_chats(self):
        self.fails, answers = 36, []
        page = http_api.Handler.__new__(http_api.Handler)
        page.path, page._local_only, page._json = "/api/chats", lambda: True, lambda *answer: answers.append(answer)
        with mock.patch.object(chats.STORE, "vault", None), mock.patch.object(vault.shutil, "which", return_value="security"):
            page.do_GET()
        self.assertEqual(answers[0][1], 500)
        self.assertIn("Unlock it", answers[0][0]["error"])

    def test_a_task_in_a_learned_project_goes_on_without_what_was_learned(self):
        self.fails = 36
        reader = mock.Mock(model="m", port=1)
        with mock.patch.object(project_memory, "FOLDER", self.home), mock.patch.object(vault.shutil, "which", return_value="security"):
            for file in project_memory._files(self.home, "m"):
                file.write_bytes(b"sealed")
            self.assertEqual(project_memory.recall(self.home, reader), ([], "", ""))
            with self.assertRaises(vault.KeyRefused):
                project_memory.learn(self.home, reader, 4096, print)
        reader.backend.stream.assert_not_called()

    def test_a_mac_without_a_keychain_keeps_the_key_in_a_file(self):
        self.fails = 37
        key, where = vault.load_key(self.home, use_keychain=True)
        self.assertEqual((where, vault.load_key(self.home, use_keychain=True)), ("file", (key, "file")))

    def test_a_key_kept_in_a_file_stays_the_key(self):
        key, _ = vault.load_key(self.home, use_keychain=False)
        self.assertEqual(vault.load_key(self.home, use_keychain=True), (key, "file"))


if __name__ == "__main__":
    unittest.main()
