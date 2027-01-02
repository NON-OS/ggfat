"""What a user keeps when they update: a chat, their models.json and the Tor-only lock, all written by an older release.
The chat below was sealed by release 0.6.5 and is kept here as fixed bytes, so this test needs no old version and no network."""
import base64
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

from cryptography.exceptions import InvalidTag

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import throwaway  # noqa: F401  first: it points the server at throwaway folders
import config
import vault

# made up, and never anyone's key: 0.6.5 found it in chats.key and sealed the example under it
MADE_UP_KEY = bytes(range(32))
OLD_CID = "3d07f00d7e99cee6"
OLD_CHAT = base64.b64decode(
    "+uSNHuru8atlBSw5T03J5lBvMBPqqdLYQvx3gbum8VHVYzwFRr4KYPk89GvG8RrjJSqmNhcPFnmRUrJXBrMS6A5UH+yDaszW5x"
    "VsGdFknDD4PdC/sY0YlsF6/As/K1NMVjMGFHlWODoxOTIIBnriDtnbCBIel0sysyjE3MBKO5vBDpsrIKQZt8GkdQIWa1q7NaP+Y"
    "L0bfd+ZQNIfHnq8SJdrP4RnKlHSu72yu3h7JP+VgbuuBBUn2mBJdSUIGXA0LPP/Pcyl/CGocZUagvBLOqQ+UmqbtDl+Y58gmGfG"
    "UCaizRLd2mHdtBjXh+IDSTF9iVEoKnqVT19aRdPAqdjZOSgzZjlsoxGAZZQqdwf29xIlieNcBWSpPA50VmM0iQ6bWeRHg5WpOzz"
    "GzZjffu+8EHLcfVCAq0QF1g==")


class ChatFromOldRelease(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        (self.home / "chats").mkdir()
        (self.home / "chats.key").write_text(MADE_UP_KEY.hex())
        (self.home / "chats" / f"{OLD_CID}.chat").write_bytes(OLD_CHAT)

    def test_a_chat_written_by_0_6_5_lists_and_opens_on_this_version(self):
        key, where = vault.load_key(self.home, use_keychain=False)
        self.assertEqual(where, "file")                      # Linux keeps the key in the file, not a keychain
        self.assertEqual(key, MADE_UP_KEY)                   # the old key is read as it is, not replaced
        v = vault.Vault(self.home / "chats", key)
        listed = v.list()
        self.assertEqual([c["id"] for c in listed], [OLD_CID])
        chat = v.get(OLD_CID)
        self.assertEqual(chat["title"], "fixture chat 0.6.5")
        self.assertIn("PELICAN-42", " ".join(m["content"] for m in chat["messages"]))

    def test_the_old_chat_needs_its_own_key(self):
        # the example is really sealed, so the test above shows that the key and the chat both survived
        v = vault.Vault(self.home / "chats", bytes(32))
        with self.assertRaises(InvalidTag):
            v.get(OLD_CID)


class SettingsSurvive(unittest.TestCase):
    def test_a_users_models_json_keeps_its_custom_model_and_its_order(self):
        with tempfile.TemporaryDirectory() as d:
            mine = Path(d) / "models.json"
            # a built-in put first to set the order, and one model of the user's own
            mine.write_text(json.dumps({"qwen38fn": {}, "my-gguf": {"path": "models/mine.gguf",
                                        "label": "My Local", "args": ["-c", "4096"], "kind": "llama"}}))
            reg = config.registry(mine=mine)
            self.assertEqual(next(iter(reg)), "qwen38fn")     # the user's order is kept
            self.assertIn("my-gguf", reg)                     # the user's own model is kept
            self.assertEqual(reg["my-gguf"]["label"], "My Local")
            self.assertIn("qwen4u", reg)                      # the models it ships with are still there

    def test_a_broken_models_json_falls_back_without_losing_the_built_ins(self):
        with tempfile.TemporaryDirectory() as d:
            mine = Path(d) / "models.json"
            mine.write_text("{ not json")
            reg = config.registry(mine=mine)
            self.assertIn("qwen4u", reg)                      # the shipped models still load
            self.assertNotIn("my-gguf", reg)

    def test_the_tor_only_lock_is_read_from_its_file(self):
        was = os.environ.pop("NONOS_LOCAL_TOR_ONLY", None)    # the file, not the environment, is what we test
        self.addCleanup(lambda: os.environ.__setitem__("NONOS_LOCAL_TOR_ONLY", was) if was is not None else None)
        f = config.TOR_ONLY_FILE
        f.parent.mkdir(parents=True, exist_ok=True)
        existed = f.exists()
        try:
            f.write_text("")
            self.assertTrue(config.tor_only())
            f.unlink()
            self.assertFalse(config.tor_only())
        finally:
            if existed:
                f.write_text("")


if __name__ == "__main__":
    unittest.main()
