"""Stop means now, also while the model reads a long prompt and has nothing to say, and what follows an answer does not hold up the next."""

import http.client
import json
import socket
import sys
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import throwaway  # noqa: F401  first: it points the server at throwaway folders
import backend
import http_api
import signing
import v1


class SilentEngine(BaseHTTPRequestHandler):
    """Takes the prompt, says at most one line and then nothing, like llama-server between two chunks of 8,192 tokens."""
    said = b""

    def do_POST(self):
        self.rfile.read(int(self.headers["content-length"]))
        if self.said:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(self.said)
            self.wfile.flush()
        self.server.asked.set()
        self.connection.settimeout(20)
        if not self.connection.recv(1):
            self.server.left.set()
        self.close_connection = True

    def log_message(self, *_):
        pass


def serve(case, handler):
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    server.asked, server.left = threading.Event(), threading.Event()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    case.addCleanup(server.server_close)
    case.addCleanup(server.shutdown)
    return server


class HangUp(unittest.TestCase):
    def setUp(self):
        self.engine = serve(self, SilentEngine)
        port = self.engine.server_address[1]
        self.key = next(iter(backend.MODELS))
        for patch in (mock.patch.object(backend.BACKEND, "ensure"), mock.patch.object(backend, "BACKEND_PORT", port),
                      mock.patch.object(v1, "BACKEND_PORT", port), mock.patch.object(v1, "pick_model", lambda asked: self.key),
                      mock.patch.object(http_api.Handler, "_local_only", lambda self: True)):
            patch.start()
            self.addCleanup(patch.stop)

    def leaves(self, path, body):
        """Seconds between the client's hanging up and the engine's hearing of it."""
        page = serve(self, http_api.Handler)
        client = http.client.HTTPConnection("127.0.0.1", page.server_address[1], timeout=10)
        client.request("POST", path, json.dumps(body), {"content-type": "application/json"})
        self.assertTrue(self.engine.asked.wait(10))
        time.sleep(0.3)
        t0 = time.time()
        client.sock.shutdown(socket.SHUT_RDWR)
        client.close()
        self.assertTrue(self.engine.left.wait(10), "the engine never heard of it")
        return time.time() - t0

    def ask(self):
        return {"model": self.key, "messages": [{"role": "user", "content": "hello"}]}

    def test_a_chat_that_is_stopped_while_reading(self):
        with mock.patch.object(SilentEngine, "said", b'data: {"prompt_progress": {"processed": 1, "total": 9999, "time_ms": 5}}\n\n'):
            self.assertLess(self.leaves("/api/chat", self.ask()), 3)

    def test_a_chat_that_is_stopped_before_the_engine_said_a_word(self):
        self.assertLess(self.leaves("/api/chat", self.ask()), 3)

    def test_another_app_that_hangs_up(self):
        self.assertLess(self.leaves("/v1/chat/completions", self.ask()), 3)

    def test_an_agent_that_is_stopped_while_reading(self):
        stop, got = threading.Event(), []
        reader = threading.Thread(target=lambda: got.extend(backend.BACKEND.stream(self.key, self.ask()["messages"], stop_flag=stop)))
        reader.start()
        self.assertTrue(self.engine.asked.wait(10))
        stop.set()
        reader.join(3)
        self.assertFalse(reader.is_alive())
        self.assertEqual((got, backend.BACKEND.answering), ([], 0))

    def test_an_answer_that_ends_with_an_unload_did_not_fail(self):
        proc, errors = mock.Mock(pid=1), []
        half = mock.MagicMock()
        half.__enter__.return_value = [b'data: {"error": {"message": "server is shutting down"}}\n']
        b = backend.Backend()
        b.proc, b.unloaded = proc, [proc]
        with mock.patch.object(b, "ensure"), mock.patch.object(backend, "open_local", lambda req, timeout: half):
            try:
                list(b.stream(self.key, []))
            except RuntimeError as e:
                errors.append(str(e))
        self.assertEqual(errors, ["the model was unloaded before the answer was complete. The next question loads it again"])
        self.assertNotEqual(b.state, "error")


class Receipts(unittest.TestCase):
    def setUp(self):
        self.hashed, self.signed = threading.Event(), []
        for patch in (mock.patch.object(signing, "model_record", lambda key: self.hashed.wait(5) and {"name": key}),
                      mock.patch.object(signing, "sign_receipt", self.signed.append)):
            patch.start()
            self.addCleanup(patch.stop)

    def settle(self):
        self.hashed.set()
        for thread in threading.enumerate():
            if "run" in thread.name:
                thread.join(5)

    def test_the_answer_does_not_wait_for_the_model_to_be_hashed(self):
        t0 = time.time()
        signing.sign_later("m", {"kind": "chat", "output": "yes"})
        self.assertLess(time.time() - t0, 1)
        self.assertEqual(self.signed, [])
        self.settle()
        self.assertEqual(self.signed, [{"kind": "chat", "output": "yes", "model": {"name": "m"}}])

    def test_a_chat_deleted_meanwhile_gets_no_receipt(self):
        signing.sign_later("m", {"kind": "chat", "output": "secret"})
        self.assertEqual(signing.forget(lambda r: r["output"] == "secret"), 1)
        self.settle()
        self.assertEqual(self.signed, [])


if __name__ == "__main__":
    unittest.main()
