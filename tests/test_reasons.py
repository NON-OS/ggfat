"""An error says in plain words what happened and what to do."""
import errno
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import throwaway  # noqa: F401  first: it points the server at throwaway folders
import backend
import reasons
import tor

# what the engine really wrote on 1 January 2027 for a model file that was cut off
CUT = ("0.00.160.459 E llama_model_load: error loading model: tensor 'output.weight' data is not within the file bounds, model is corrupted or incomplete\n"
       "0.00.161.033 E srv  server_run_i: exiting due to model loading error\n")


class Reasons(unittest.TestCase):
    def test_a_full_disk_is_named_wherever_it_shows(self):
        for error in (OSError(errno.ENOSPC, os.strerror(errno.ENOSPC)), OSError(errno.EDQUOT, os.strerror(errno.EDQUOT)),
                      RuntimeError("fatal: cannot copy 'x': No space left on device"), OSError("[Errno 69] Disc quota exceeded")):
            with self.subTest(error):
                self.assertIn("the disk is full", reasons.why(error))
        self.assertEqual(reasons.why(ValueError("empty task")), "empty task")

    def test_memory_an_old_engine_and_the_unknown_are_told_apart(self):
        for code, said, expected in ((-9, "", "not enough free memory"), (1, "error: invalid argument: --lazy-mode", "older than GGFAT"),
                                     (1, "ggml: failed to allocate buffer", "not enough free memory"), (3, "", "backend.log")):
            with self.subTest(said or code):
                self.assertIn(expected, reasons.start_failed("m", code, said))

    def test_the_way_to_start_tor_is_the_one_of_this_system(self):
        for system, command in (("linux", "systemctl"), ("darwin", "brew")):
            with self.subTest(system), mock.patch.object(tor.sys, "platform", system), mock.patch.object(tor.TOR, "running", return_value=False), \
                    self.assertRaisesRegex(RuntimeError, command):
                tor.TOR.fetch("https://example.org/", via_tor=True)

    def failed_start(self, engine_says):
        one = backend.Backend()
        command = [sys.executable, "-c", f"print({engine_says!r}); raise SystemExit(1)"]
        with mock.patch.object(one, "command", return_value=command), mock.patch.object(one, "_port_busy", return_value=False), \
                mock.patch.object(backend, "other_model_servers", return_value=[]), mock.patch.object(backend, "too_big", return_value=""), \
                mock.patch.dict(backend.MODELS, {"m": {"kind": "llama"}}), mock.patch.object(one, "alive", return_value=False), \
                self.assertRaises(RuntimeError) as failed:
            one.ensure("m")
        self.assertEqual(one.error, str(failed.exception))
        return one.error

    def test_a_damaged_model_file_is_named_and_the_way_out(self):
        self.assertIn("scripts/setup.sh", self.failed_start(CUT))
        self.assertIn("backend.log", self.failed_start("something new"))         # not the reason of the start before


if __name__ == "__main__":
    unittest.main()
