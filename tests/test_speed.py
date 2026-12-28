"""ggfat speed: what it compares, which helper it takes, and that an engine that refuses one setup does not end the rest."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "server"), str(ROOT / "scripts")]
from project_folder import write  # first: it points the server at throwaway folders
import speed

NOW = ["engine", "-m", "big.gguf", "-md", "mtp.gguf", "--spec-type", "draft-mtp", "--spec-draft-n-max", "6", "-ub", "1024", "--port", "8801"]


class Speed(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)

    def test_only_the_drafting_differs(self):
        with mock.patch.object(speed.BACKEND, "command", lambda key: list(NOW)):
            ways = speed.setups("qwen38fn", Path("helper.gguf"))
            self.assertEqual(list(speed.setups("qwen38fn", None)), ["no drafting", "as it is now"])
        plain = ["engine", "-m", "big.gguf", "-ub", "1024", "--port", str(speed.PORT)]
        self.assertEqual(ways["no drafting"], plain)
        self.assertEqual(ways["helper, 5 ahead"], [*plain, "-md", "helper.gguf", "--spec-type", "draft-dflash", "--spec-draft-n-max", "5"])
        self.assertEqual(ways["as it is now"][:-1], NOW[:-1])

    def test_the_helper_belongs_to_the_model_and_the_smallest_is_taken(self):
        write(self.home, {"Qwen4-35B-A3B-Dflash2/helper.gguf": "x" * 9, "a/Qwen3.8-Flash-Next-DFlash2-BF16.gguf": "x" * 9,
                          "a/Qwen3.8-Flash-Next-DFlash2-Q4_K_M.gguf": "x", "a/Qwen3.8-Flash-Next-IQ2_XS.gguf": ""})
        with mock.patch.object(speed, "LOOK_IN", (self.home,)):
            self.assertEqual(speed.find_helper("qwen38fn").name, "Qwen3.8-Flash-Next-DFlash2-Q4_K_M.gguf")
            self.assertEqual(speed.find_helper("qwen4u").parent.name, "Qwen4-35B-A3B-Dflash2")

    def test_a_setup_the_engine_refuses_is_said_and_the_others_run(self):
        def measure(key, command, extra, tokens, log):
            if "-md" in command and "helper.gguf" in command:
                raise RuntimeError("unknown architecture")
            return [{"prompt": p, "tok_s": 20.0, "per_pass": 2.0} for p in speed.PROMPTS]
        with mock.patch.object(speed, "measure", measure), mock.patch.object(speed, "HOME", self.home), \
                mock.patch.object(speed, "cool_down", lambda: None), mock.patch.object(speed, "running", None), \
                mock.patch.object(speed, "other_model_servers", lambda port: []), mock.patch.object(speed, "model_server_on", lambda port: False), \
                mock.patch.object(speed.BACKEND, "command", lambda key: list(NOW)), \
                mock.patch.object(speed, "find_helper", lambda key: Path("helper.gguf")), mock.patch.object(sys, "argv", ["speed", "qwen38fn"]), \
                mock.patch("builtins.print"):
            speed.main()
        text = next(self.home.rglob("table.txt")).read_text()
        self.assertIn("as it is now          20.0    20.0    20.0    20.0   2.00", text)
        self.assertEqual(text.count("did not run"), 3)
        kept = json.loads(next(self.home.rglob("results.json")).read_text())
        self.assertEqual(len(kept["rows"]["as it is now"]), 6)


if __name__ == "__main__":
    unittest.main()
