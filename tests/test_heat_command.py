"""`ggfat heat`: what it notes while a model writes, what it makes of it, and when it ends by itself."""
import http.server
import json
import socket
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(REPO / "scripts"), str(REPO / "server")]
import throwaway  # noqa: F401  first: it points the server at throwaway folders
import governor
import heat
import heat_table


def sample(tokens, **more):
    return {"s": 2, "seconds": 2.0, "tokens": tokens, "share": 1.0, "level": 0, "gpu_C": 90.0, "gpu_MHz": 1400, "chip_W": 10.0, "watts": 20.0, "battery": 80, **more}


class Engine(http.server.BaseHTTPRequestHandler):
    """Writes 10 tokens a piece until it is hung up on."""

    def do_POST(self):
        self.rfile.read(int(self.headers["content-length"]))
        self.send_response(200)
        self.end_headers()
        try:
            for n in range(10, 10_000, 10):
                self.wfile.write(f"data: {json.dumps({'timings': {'predicted_n': n}})}\n\n".encode())
                time.sleep(0.01)
        except OSError:
            pass

    def log_message(self, *_):
        pass


class TheNumbers(unittest.TestCase):
    def test_energy_counts_only_the_tokens_written_while_it_was_read(self):
        got = heat_table.summary([sample(100), sample(60, watts=None, level=2, gpu_C=100.0), sample(40)])
        self.assertAlmostEqual(got["tok/s"], 200 / 6)
        self.assertAlmostEqual(got["J/token"], 80 / 140)
        self.assertAlmostEqual(got["chip J/tok"], 60 / 200)
        self.assertEqual((got["max C"], got["level"]), (100.0, 2))

    def test_what_was_not_measured_is_shown_as_such(self):
        rows = [sample(10, watts=None, chip_W=None, gpu_C=None, gpu_MHz=None, level=None)]
        shown = heat_table.table({"full speed": {"start C": None, **heat_table.summary(rows), "samples": rows}})
        self.assertEqual(shown.splitlines()[1].split(), ["full", "speed", "--", "5.0", "5.0", "--", "--", "--", "--", "--", "--", "1.00"])
        self.assertIsNone(heat_table.summary([])["tok/s"])


class APart(unittest.TestCase):
    def setUp(self):
        engine = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Engine)
        engine.daemon_threads = True
        threading.Thread(target=engine.serve_forever, daemon=True).start()
        self.model = subprocess.Popen(["sleep", "60"], start_new_session=True)
        self.addCleanup(lambda: [self.model.kill(), self.model.wait(), engine.shutdown(), engine.server_close()])
        for patch in (mock.patch.object(heat, "BACKEND_PORT", engine.server_port), mock.patch.object(heat, "EVERY", 0.1),
                      mock.patch.object(heat.BACKEND, "proc", self.model), mock.patch.object(heat.power, "read", lambda: {"watts": 20, "percent": 80, "on_ac": False}),
                      mock.patch.object(heat.power, "thermal_level", lambda: 0), mock.patch.object(heat.chip.shutil, "which", lambda _: None)):
            patch.start()
            self.addCleanup(patch.stop)

    def part(self, pacer=None, seconds=1.0, use=lambda: "", swap=lambda: 0.0):
        with mock.patch.object(heat, "in_use", use), mock.patch.object(heat.swap, "used_gb", swap):
            return heat.part("qwen4u", pacer or governor.Governor(most=lambda: None), seconds, "", 0.0)

    def test_it_counts_what_the_model_writes_and_holds_the_share(self):
        rows, why = self.part(heat.Fixed(period=0.02, read_every=0))
        self.assertEqual(why, "")
        self.assertGreater(sum(r["tokens"] for r in rows), 100)
        self.assertEqual(rows[-1]["share"], heat.FIXED)
        self.assertEqual(rows[-1]["watts"], 20)

    def test_it_ends_when_the_user_needs_the_computer(self):
        uses, swaps = iter(["", "", "error the model is in use"]), iter([0.2, 0.9, 1.4])
        self.assertEqual([(len(rows), why) for rows, why in (self.part(use=lambda: next(uses), seconds=20), self.part(swap=lambda: next(swaps), seconds=20))],
                         [(3, "you used GGFAT"), (3, "swap grew by more than 1 GB")])

    def test_it_ends_when_the_model_stops_answering(self):
        with socket.socket() as closed:
            closed.bind(("127.0.0.1", 0))
            port = closed.getsockname()[1]
        with mock.patch.object(heat, "BACKEND_PORT", port):
            rows, why = self.part(seconds=20)
        self.assertTrue(why.startswith("the model stopped answering"), why)
        self.assertLess(len(rows), 20)

    def test_it_does_not_start_beside_a_loaded_model(self):
        for status, task in (({"model": "qwen4u", "state": "ready"}, {}), ({"state": "idle"}, {"running": {"id": "x"}})):
            with self.subTest(status), mock.patch.object(heat, "dashboard", lambda path, status=status, task=task: status if "status" in path else task), \
                    mock.patch.object(sys, "argv", ["heat"]), mock.patch.object(heat.BACKEND, "ensure", side_effect=AssertionError("loaded")), self.assertRaises(SystemExit):
                heat.main()


if __name__ == "__main__":
    unittest.main()
