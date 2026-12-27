"""Swapping models in the middle of a job: what was read is kept, stays private, and is gone afterwards."""
import http.server
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from project_folder import ScriptedAgent  # first: it points the server at throwaway folders
import config
import parking


class Engine(http.server.BaseHTTPRequestHandler):
    """Answers like the engine's save and restore: it writes and reads the named file."""
    refuses = False

    def do_POST(self):
        name = json.loads(self.rfile.read(int(self.headers["content-length"])))["filename"]
        action, file = self.path.rsplit("=", 1)[1], parking.FOLDER / name
        if self.refuses:
            return self.send_error(500)
        if action == "save":
            file.write_text("conversation")
        told = json.dumps({"n_saved" if action == "save" else "n_restored": len(file.read_text())}).encode()
        self.send_response(200)
        self.end_headers()
        self.wfile.write(told)

    def log_message(self, *args):
        pass


class Parking(ScriptedAgent):
    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.object(parking, "FOLDER", Path(self.enterContext(tempfile.TemporaryDirectory())) / "parked"))
        self.enterContext(mock.patch.object(Engine, "refuses", False))
        server = http.server.HTTPServer(("127.0.0.1", 0), Engine)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.port = server.server_address[1]

    def test_a_conversation_comes_back_once(self):
        self.assertEqual(parking.folder().stat().st_mode & 0o777, 0o700)
        parking.save(self.port, "big")
        self.assertTrue((parking.FOLDER / "big").exists())
        with mock.patch.object(parking, "log") as log:
            parking.restore(self.port, "big")
            parking.restore(self.port, "big")
        log.assert_called_once_with("big remembers 12 tokens of the conversation")
        self.assertFalse((parking.FOLDER / "big").exists())

    def test_an_engine_that_cannot_leaves_nothing_behind(self):
        parking.folder()
        with mock.patch.object(Engine, "refuses", True):
            parking.save(self.port, "big")
        self.assertEqual(list(parking.FOLDER.iterdir()), [])

    def test_the_end_of_a_job_deletes_it(self):
        parking.folder()
        parking.save(self.port, "big")
        self.drive(["DONE: ok"])
        self.assertEqual(list(parking.FOLDER.iterdir()), [])

    def test_the_agent_may_not_read_it(self):
        self.assertIn(config.HOME / "parked", config.FORBIDDEN_PATHS)


if __name__ == "__main__":
    unittest.main()
