"""A long run ends by itself when the user needs the computer, and takes its model with it."""
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import project_folder  # noqa: F401  first: it points the server at throwaway folders
import bench_agent
import make_way

IDLE = {"/api/status": {"state": "idle", "model": None}, "/api/agent/current": {"running": False}}
ENDS_WELL = "import signal,sys,time; signal.signal(signal.SIGTERM, lambda *_: sys.exit(7)); open(sys.argv[1], 'w').close(); time.sleep(60)"


class Computer:
    """What the watch sees: the dashboard, the swap, and the model servers of other programs."""

    def __init__(self, test):
        self.says, self.swap, self.others = dict(IDLE), 2.0, []
        for name, seen in (("_asked", lambda path: self.says.get(path, {})), ("other_model_servers", lambda port: self.others)):
            patch = mock.patch.object(make_way, name, seen)
            patch.start()
            test.addCleanup(patch.stop)
        patch = mock.patch.object(make_way.swap, "used_gb", lambda: self.swap)
        patch.start()
        test.addCleanup(patch.stop)


class WhenItEnds(unittest.TestCase):
    def setUp(self):
        self.computer = Computer(self)
        self.watch = make_way.Watch()

    def test_nothing_happens_while_the_computer_is_left_alone(self):
        self.computer.swap += 0.9
        self.assertEqual(self.watch.why(), "")

    def test_swap_that_grew_by_more_than_a_gigabyte(self):
        self.computer.swap += 1.1
        self.assertIn("swap grew", self.watch.why())

    def test_a_question_to_the_dashboard(self):
        self.computer.says["/api/status"] = {"state": "error", "error": "another GGFAT run is using the model"}
        self.assertEqual(self.watch.why(), "you use GGFAT")

    def test_a_task_in_the_dashboard(self):
        self.computer.says["/api/agent/current"] = {"running": True}
        self.assertEqual(self.watch.why(), "you use GGFAT")

    def test_an_error_the_dashboard_showed_before_does_not_count(self):
        self.computer.says["/api/status"] = {"state": "error", "error": "old"}
        self.assertEqual(make_way.Watch().why(), "")

    def test_a_model_of_another_program(self):
        self.computer.others = [4711]
        self.assertIn("another program", self.watch.why())


class TheCommand(unittest.TestCase):
    def test_it_does_not_begin_beside_a_loaded_model(self):
        computer = Computer(self)
        self.assertEqual(make_way.before(), "")
        for change in ({"/api/status": {"state": "ready", "model": "qwen4u"}}, {"/api/agent/current": {"running": True}}):
            computer.says = {**IDLE, **change}
            self.assertTrue(make_way.before(), change)

    def test_it_is_asked_to_end_and_waited_for(self):
        Computer(self)
        up = Path(tempfile.mkdtemp()) / "up"
        self.addCleanup(shutil.rmtree, up.parent)
        with mock.patch.object(make_way.Watch, "why", lambda _: "swap grew by 2.0 GB" if up.exists() else ""):
            self.assertEqual(make_way.run([sys.executable, "-c", ENDS_WELL, str(up)], every=0.2), (7, "swap grew by 2.0 GB"))

    def test_one_that_ends_by_itself_keeps_its_exit_code(self):
        Computer(self)
        self.assertEqual(make_way.run([sys.executable, "-c", "raise SystemExit(3)"], every=0.2), (3, ""))


class TheBench(unittest.TestCase):
    def test_told_to_end_it_ends_its_task_and_unloads_its_model(self):
        """A kill left the model loaded: its 12 GB stayed until the next GGFAT began."""
        folders = [str(ROOT / "tests"), str(ROOT / "scripts")]
        code = (f"import sys, time; sys.path[:0] = {folders!r}\nimport project_folder, bench_agent as b\n"
                "b.BACKEND.stop = lambda: print('unloaded', flush=True)\n"
                "def work(*_): print('at work', flush=True); time.sleep(60)\n"
                "b.run = work\nsys.argv = ['bench', '--model', 'qwen4u', '--task', 'fix_bug']\nb.main()")
        bench = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=os.environ)
        self.addCleanup(bench.stdout.close)
        self.addCleanup(bench.stderr.close)
        self.addCleanup(bench.kill)
        self.assertEqual(bench.stdout.readline(), "at work\n")
        bench.send_signal(signal.SIGTERM)
        out, err = bench.communicate(timeout=30)
        self.assertEqual(out, "unloaded\n")
        self.assertIn("does not count", err)

    def test_a_task_that_runs_is_stopped_before_the_model_goes(self):
        class Stop:
            def set(self):
                job["done"] = True
        job = {"done": False, "stop": Stop()}
        with mock.patch.dict(bench_agent.AGENT.jobs, {"x": job}, clear=True), \
                mock.patch.object(bench_agent.BACKEND, "stop", lambda: self.assertTrue(job["done"])):
            bench_agent._end()


if __name__ == "__main__":
    unittest.main()
