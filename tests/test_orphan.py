"""The model of a GGFAT that was killed is ended by the next one, and no other process ever is."""
import contextlib
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import throwaway  # noqa: F401  first: it points the server at throwaway folders
import orphan


class Orphan(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patch = mock.patch.object(orphan, "FILE", Path(folder.name) / "engine.json")
        patch.start()
        self.addCleanup(patch.stop)

    def process(self, code="import time; time.sleep(60)", **kw):
        started = subprocess.Popen([sys.executable, "-c", code], start_new_session=True, **kw)
        self.addCleanup(started.wait)
        self.addCleanup(started.kill)
        return started

    def left_by(self, ggfat, engine):
        with mock.patch.object(orphan.os, "getpid", return_value=ggfat.pid):
            orphan.note(engine.pid)

    def test_a_model_without_its_ggfat_is_ended(self):
        ggfat, engine = self.process(), self.process()
        self.left_by(ggfat, engine)
        ggfat.kill()
        ggfat.wait()
        began = time.monotonic()
        with contextlib.ExitStack() if sys.platform.startswith("linux") else mock.patch.object(
                orphan, "_lives", side_effect=lambda who, real=orphan._lives: engine.poll() is None and real(who)):      # this test is its parent
            self.assertTrue(orphan.end())
        self.assertLess(time.monotonic() - began, orphan.PATIENCE / 2)
        self.assertIsNotNone(engine.poll())
        self.assertFalse(orphan.end())

    def test_one_that_was_paused_or_does_not_listen_is_ended_too(self):
        ggfat = self.process()
        engine = self.process("import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); print(1, flush=True); time.sleep(60)", stdout=subprocess.PIPE)
        self.addCleanup(engine.stdout.close)
        engine.stdout.readline()
        self.left_by(ggfat, engine)
        ggfat.kill()
        ggfat.wait()
        os.kill(engine.pid, orphan.signal.SIGSTOP)
        with mock.patch.object(orphan, "PATIENCE", 0.3):
            self.assertTrue(orphan.end())
        self.assertEqual(engine.wait(timeout=10), -orphan.signal.SIGKILL)

    def test_the_model_of_a_running_ggfat_stays(self):
        ggfat, engine = self.process(), self.process()
        self.left_by(ggfat, engine)
        self.assertFalse(orphan.end())
        self.assertIsNone(engine.poll())

    def test_another_program_that_got_the_number_stays(self):
        engine = self.process()
        orphan.FILE.write_text(json.dumps({"engine": [engine.pid, "another time"], "ggfat": [1 << 22, "gone"]}))
        self.assertFalse(orphan.end())
        self.assertIsNone(engine.poll())

    def test_a_damaged_note_ends_nothing(self):
        for text in ("", "[]", "{}", '{"engine": 1, "ggfat": []}', '{"engine": [], "ggfat": []}'):
            with self.subTest(text):
                orphan.FILE.write_text(text)
                self.assertFalse(orphan.end())


if __name__ == "__main__":
    unittest.main()
