"""A model process that ends by itself costs the task one step and not the work, and says where the reason is."""
import http.server
import json
import subprocess
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from project_folder import ScriptedAgent  # first: it points the server at throwaway folders
import agent
import backend
import engine
import nonos_local as nl
from backend import ModelDied

WRITES = [("tool_calls", [{"id": "a", "name": "write_file", "arguments": json.dumps({"path": "a.txt", "content": "x"})}])]


class TheTask(ScriptedAgent):
    def run_with(self, *replies):
        script, asked = list(replies), []

        def stream(key, msgs, **kw):
            asked.append([dict(m) for m in msgs])
            for piece in script.pop(0) if script else [("text", "DONE: written")]:
                if isinstance(piece, Exception):
                    raise piece
                yield piece

        with mock.patch.object(nl.BACKEND, "stream", stream), mock.patch.object(nl.AGENT, "_receipt"), \
                mock.patch.object(agent, "CRASH_REST", 0), mock.patch("agent.power.cool_pause", return_value=0):
            job = nl.AGENT.new_job("write it", "driver", True, self.dir)
            self.addCleanup(nl.AGENT.jobs.pop, job["id"], None)
            nl.AGENT._run(job, max_steps=12)
        return asked, [e["kind"] for e in job["events"]]

    def test_it_goes_on_with_the_same_conversation(self):
        half = [("text", "I will now"), ModelDied("it ended")]
        asked, kinds = self.run_with(half, WRITES)
        self.assertEqual(asked[0], asked[1])
        self.assertEqual((self.dir / "a.txt").read_text(), "x")
        self.assertIn("restarted", kinds)
        self.assertNotIn("error", kinds)

    def test_a_model_that_ends_every_time_ends_the_task_with_the_reason(self):
        asked, kinds = self.run_with(*[[ModelDied("it ended")]] * 9)
        self.assertEqual(len(asked), agent.CRASHES + 1)
        self.assertEqual(kinds[-2:], ["error", "done"])

    def test_crashes_far_apart_do_not_add_up(self):
        looks = [[("tool_calls", [{"id": "a", "name": "list_dir", "arguments": json.dumps({"path": "."})}])]]
        _, kinds = self.run_with(*([[ModelDied("it ended")], *looks] * (agent.CRASHES + 1)))
        self.assertEqual(kinds.count("restarted"), agent.CRASHES + 1)
        self.assertNotIn("error", kinds)


class TheAnswer(unittest.TestCase):
    def test_an_answer_that_breaks_off_says_where_the_reason_is(self):
        class Server(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'data: {"choices":[{"delta":{"content":"half"}}]}\n\n')

            def log_message(self, *a):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        one = backend.Backend()
        one.proc = subprocess.Popen([sys.executable, "-c", "raise SystemExit(7)"])
        with mock.patch.object(one, "ensure"), mock.patch.object(backend, "BACKEND_PORT", server.server_address[1]), \
                mock.patch.dict(backend.MODELS, {"m": {"kind": "llama", "args": []}}), self.assertRaises(ModelDied) as died:
            list(one.stream("m", [{"role": "user", "content": "x"}]))
        self.assertIn("exit code 7", str(died.exception))
        self.assertIn("backend.log", str(died.exception))


class WithoutAGpu(unittest.TestCase):
    """Seen on 1 January: on a Linux machine without a GPU the 35B ended at the first prompt, always, with its draft heads on."""
    ARGS = ["-c", "32768", "--spec-type", "draft-mtp,ngram-simple", "--spec-draft-n-max", "2"]

    def command(self, free_gb):
        with mock.patch.object(engine, "_no_gpu", {}), mock.patch.object(engine, "gpu_free_gb", return_value=free_gb), \
                mock.patch.object(engine.sys, "platform", "linux"), mock.patch.object(engine.shutil, "which", return_value="/x/llama-server"), \
                mock.patch.object(backend.glob, "glob", return_value=[__file__]), mock.patch.object(backend.tuned, "drafting", return_value=None), \
                mock.patch.dict(backend.MODELS, {"m": {"kind": "llama", "path": "m", "args": self.ARGS}}):
            return " ".join(backend.Backend().command("m"))

    def test_a_model_runs_without_its_draft_heads(self):
        command = self.command(0)
        self.assertNotIn("draft", command)
        self.assertIn("--spec-type ngram-simple", command)

    def test_with_a_gpu_nothing_changes(self):
        self.assertIn(" ".join(self.ARGS), self.command(16))


if __name__ == "__main__":
    unittest.main()
