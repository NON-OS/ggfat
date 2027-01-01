"""A measured speed keeps what it was measured with, and nothing that tells whose computer it was."""
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "server"), str(ROOT / "scripts")]
from project_folder import write  # first: it points the server at throwaway folders
import run_facts


class RunFacts(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = write(Path(folder.name) / "someone", {
            "bin/llama-server": "#!/bin/sh\necho 'version: 7 (1579b02)' >&2\necho 'built in /Users/someone'\n",
            "m/Big-IQ2_XS-00001-of-00002.gguf": "one", "m/Big-IQ2_XS-00002-of-00002.gguf": "two", "m/helper-Q8_0.gguf": "small"})
        (self.home / "bin/llama-server").chmod(0o755)
        self.command = [str(self.home / "bin/llama-server"), "-m", str(self.home / "m/Big-IQ2_XS-00001-of-00002.gguf"),
                        "-md", str(self.home / "m/helper-Q8_0.gguf"), "-c", "32768", "--slot-save-path", str(self.home / "slots")]

    def test_every_part_of_the_model_and_the_helper_are_kept_with_their_hashes(self):
        kept = run_facts.facts(self.command, {})
        self.assertEqual([(f["name"], f["quantization"], f["sha256"]) for f in kept["files"]],
                         [(name, quant, hashlib.sha256(text).hexdigest()) for name, quant, text in (
                             ("Big-IQ2_XS-00001-of-00002.gguf", "IQ2_XS", b"one"), ("Big-IQ2_XS-00002-of-00002.gguf", "IQ2_XS", b"two"),
                             ("helper-Q8_0.gguf", "Q8_0", b"small"))])
        self.assertEqual((kept["context"], kept["engine"]["version"]), (32768, "7 (1579b02)"))

    def test_no_folder_or_user_is_kept(self):
        text = json.dumps(run_facts.facts(self.command, {"LLAMA_MOE_CACHE_TRACE": str(self.home / "x.trace"), "HOME": str(self.home), "API_KEY": "secret"}))
        for private in ("someone", str(self.home.parent), "secret", "API_KEY", str(ROOT)):
            self.assertNotIn(private, text)
        self.assertIn('"LLAMA_MOE_CACHE_TRACE": "x.trace"', text)

    def test_a_file_the_catalogue_knows_is_not_read_again(self):
        write(self.home, {"catalog.json": json.dumps({"models": [{"files": [{"name": "Q8/helper-Q8_0.gguf", "bytes": 5, "sha256": "abc"}]}, {"id": "no files"}]})})
        with mock.patch.object(run_facts, "CATALOG", self.home / "catalog.json"):
            self.assertEqual(run_facts.model_file(self.home / "m/helper-Q8_0.gguf")["sha256"], "abc")
            write(self.home, {"m/helper-Q8_0.gguf": "other size"})
            self.assertEqual(run_facts.model_file(self.home / "m/helper-Q8_0.gguf")["sha256"], hashlib.sha256(b"other size").hexdigest())

    def test_the_catalogue_knows_the_180b(self):
        name = "Qwen3.8-Flash-Next-GSQ-RCO-abliterated-IQ2_XS-00001-of-00002.gguf"
        self.assertTrue(run_facts.known(name, 39665015072).startswith("4acc3ebb"))
        self.assertIsNone(run_facts.known(name, 1))

    def test_the_commit_says_whether_the_code_was_changed_after_it(self):
        repo = self.home / "repo"
        repo.mkdir()
        git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]
        with mock.patch.object(run_facts, "ROOT", repo):
            self.assertIsNone(run_facts.facts(self.command, {})["commit"])
            subprocess.run([*git, "init", "-q"], check=True)
            subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "x"], check=True)
            self.assertFalse(run_facts.facts(self.command, {})["changed_since_commit"])
            write(repo, {"new.py": ""})
            self.assertTrue(run_facts.facts(self.command, {})["changed_since_commit"])

    def test_the_state_of_a_mac_is_read(self):
        says = {"vm.swapusage": "total = 2048.00M  used = 512.25M  free = 1535.75M  (encrypted)", "machdep.cpu.brand_string": "Apple M5"}
        with mock.patch.object(run_facts.sys, "platform", "darwin"), mock.patch.object(run_facts, "said", lambda *c: says[c[-1]]), \
                mock.patch.object(run_facts, "memory", lambda: {"total_gb": 24.0}), mock.patch.object(run_facts.platform, "mac_ver", lambda: ("26.2", (), "")), \
                mock.patch.object(run_facts.power, "read", lambda: {"on_ac": False, "percent": 80}), \
                mock.patch.object(run_facts.power, "low_power_mode", lambda: False), mock.patch.object(run_facts.power, "thermal_level", lambda: 1):
            self.assertEqual(run_facts.machine(), {"chip": "Apple M5", "memory_gb": 24.0, "system": "macOS 26.2", "power": "battery",
                                                   "battery_percent": 80, "low_power_mode": False, "heat": 1, "swap_used_mb": 512.25})


if __name__ == "__main__":
    unittest.main()
