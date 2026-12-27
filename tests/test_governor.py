"""The power limit: it brings a real process under the limit, lets go of it, and refuses what it cannot do."""
import os
import signal
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import project_folder  # noqa: F401  first: it points the server at throwaway folders
import governor

IDLE_WATTS, BUSY_WATTS = 4.0, 22.0


class Meter:
    """Watts as a machine would draw them, from the share of time the process really ran."""

    def __init__(self, pid: int) -> None:
        self.pid, self.seen, self.history = pid, (time.monotonic(), self.cpu(pid)), []

    @staticmethod
    def cpu(pid: int) -> float:
        if sys.platform != "darwin":
            ticks = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
            return (int(ticks[11]) + int(ticks[12])) / os.sysconf("SC_CLK_TCK")
        shown = subprocess.run(["ps", "-o", "cputime=", "-p", str(pid)], capture_output=True, text=True, check=True).stdout
        minutes, seconds = shown.strip().rsplit(":", 1)
        return float(minutes) * 60 + float(seconds)

    def read(self) -> dict:
        now = (time.monotonic(), self.cpu(self.pid))
        ran = (now[1] - self.seen[1]) / max(1e-6, now[0] - self.seen[0])
        self.seen = now
        self.history.append(IDLE_WATTS + (BUSY_WATTS - IDLE_WATTS) * min(1.0, ran))
        return {"watts": self.history[-1]}


class Limit(unittest.TestCase):
    def burner(self):
        proc = subprocess.Popen([sys.executable, "-c", "while True: pass"], start_new_session=True)
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        return proc

    def test_a_busy_process_ends_up_under_the_limit_and_is_let_go(self):
        proc = self.burner()
        meter = Meter(proc.pid)
        pacer = governor.Governor(meter.read, lambda: 12, period=0.1, read_every=0.4)
        pacer.start(proc.pid)
        time.sleep(8)
        pacer.stop()
        settled = meter.history[-8:]
        self.assertLess(sum(settled) / len(settled), 14, meter.history)
        self.assertGreater(sum(settled) / len(settled), 8, meter.history)
        proc.send_signal(signal.SIGTERM)                       # only a running process hears this
        self.assertEqual(proc.wait(timeout=5), -signal.SIGTERM)

    def test_no_limit_and_no_reading_mean_full_speed(self):
        self.assertEqual(governor.next_share(0.3, 25.0, None), 1.0)
        self.assertEqual(governor.next_share(0.3, None, 12), 1.0)

    def test_the_share_stays_in_bounds(self):
        share = 1.0
        for _ in range(50):
            share = governor.next_share(share, 60.0, 6)
        self.assertEqual(share, governor.LEAST_SHARE)
        for _ in range(50):
            share = governor.next_share(share, 5.0, 12)
        self.assertEqual(share, 1.0)

    def test_a_process_that_ends_by_itself_ends_the_pacing(self):
        proc = subprocess.Popen([sys.executable, "-c", "pass"], start_new_session=True)
        proc.wait()
        pacer = governor.Governor(lambda: {"watts": 30.0}, lambda: 6, period=0.02, read_every=0.02)
        pacer.start(proc.pid)
        pacer._thread.join(timeout=5)
        self.assertFalse(pacer._thread.is_alive())

    def test_the_limit_is_saved_checked_and_taken_away(self):
        file = Path(os.environ["NONOS_LOCAL_JOBS"]) / "watt-limit"
        with mock.patch.object(governor, "LIMIT_FILE", file), mock.patch.object(governor.power, "read", lambda: {"watts": 9.0}):
            governor.set_limit(12)
            self.assertEqual(governor.limit(), 12)
            for bad in (1, 500):
                with self.assertRaises(ValueError):
                    governor.set_limit(bad)
            file.write_text("many")
            self.assertIsNone(governor.limit())
            governor.set_limit(None)
            self.assertFalse(file.exists())
            with mock.patch.object(governor.power, "read", lambda: None), self.assertRaises(ValueError):
                governor.set_limit(12)


if __name__ == "__main__":
    unittest.main()
