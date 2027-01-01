"""The key of the chats is made once. An error of the Keychain never leads to another key: every chat would be lost with the first."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import throwaway  # noqa: F401  first: it points the server at throwaway folders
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
        for self.fails in (36, 51, 128):
            with self.subTest(self.fails), self.assertRaisesRegex(RuntimeError, "Unlock it"):
                vault.load_key(self.home, use_keychain=True)
        self.fails = 0
        self.assertEqual((vault.load_key(self.home, use_keychain=True), where), ((key, "keychain"), "keychain"))

    def test_a_mac_without_a_keychain_keeps_the_key_in_a_file(self):
        self.fails = 37
        key, where = vault.load_key(self.home, use_keychain=True)
        self.assertEqual((where, vault.load_key(self.home, use_keychain=True)), ("file", (key, "file")))

    def test_a_key_kept_in_a_file_stays_the_key(self):
        key, _ = vault.load_key(self.home, use_keychain=False)
        self.assertEqual(vault.load_key(self.home, use_keychain=True), (key, "file"))


if __name__ == "__main__":
    unittest.main()
