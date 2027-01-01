"""A program that ended a moment ago: macOS answers a signal to it with "not permitted", where Linux takes the signal."""
import re
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import throwaway  # noqa: F401  first: it points the server at throwaway folders
import backend
import governor
import group_signal
import orphan

SERVER = Path(__file__).resolve().parent.parent / "server"


class ListensNoMore(unittest.TestCase):
    def setUp(self):
        self.model = subprocess.Popen(["sleep", "60"], start_new_session=True)
        self.addCleanup(self.model.wait)
        self.addCleanup(self.model.kill)
        self.sent = []
        patch = mock.patch.object(group_signal.os, "killpg", self.as_on_a_mac)
        patch.start()
        self.addCleanup(patch.stop)

    def as_on_a_mac(self, group, number):
        """The first signal ends the program, and after that nobody in the group is alive."""
        self.assertEqual(group, self.model.pid)
        if self.sent:
            raise PermissionError(1, "Operation not permitted")
        self.sent.append(number)
        self.model.kill()
        self.model.wait()

    def test_the_next_signal_says_that_nobody_is_left(self):
        self.assertTrue(group_signal.send(self.model.pid, signal.SIGTERM))
        self.assertFalse(group_signal.send(self.model.pid, signal.SIGCONT))

    def test_the_model_of_a_ggfat_that_is_gone_counts_as_ended(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(orphan, "FILE", Path(folder) / "engine.json"), \
                mock.patch.object(orphan, "me", lambda: [1 << 22, "gone"]):
            orphan.note(self.model.pid)
            self.assertTrue(orphan.end())
        self.assertEqual(self.sent, [signal.SIGTERM])

    def test_unloading_it_leaves_ggfat_ready_for_the_next_model(self):
        engine = backend.Backend()
        engine.proc, engine.model, engine.state = self.model, "m", "ready"
        self.sent.append("it crashed just before")
        self.model.kill()
        with mock.patch.object(self.model, "poll", return_value=None):
            engine.stop()
        self.assertEqual((engine.proc, engine.model, engine.state), (None, None, "idle"))

    def test_pacing_a_model_that_just_ended_ends_without_a_word(self):
        said = []
        with mock.patch.object(governor.threading, "excepthook", lambda failed: said.append(failed.exc_type)), \
                mock.patch.object(self.model, "poll", return_value=None):
            pacer = governor.Governor(reader=lambda: {"watts": 30.0}, most=lambda: 6, period=0.02, read_every=0.02)
            pacer.start(self.model)
            pacer._thread.join(10)
            self.assertFalse(pacer._thread.is_alive())
        self.assertEqual((said, self.sent, pacer.share), ([], [signal.SIGSTOP], 1.0))


class OnePlace(unittest.TestCase):
    def test_nothing_else_in_ggfat_signals_a_group_by_itself(self):
        found = [f.name for f in SERVER.glob("*.py") if re.search(r"\bkillpg\(", f.read_text())]
        self.assertEqual(found, ["group_signal.py"])


if __name__ == "__main__":
    unittest.main()
