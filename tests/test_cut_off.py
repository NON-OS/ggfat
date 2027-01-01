"""A tool call the model did not finish is reported to it, and never ends the job.

On 27 December a job on a server wrote a whole module in one call, reached the 4096-token limit in the middle of it,
and died: the half call stayed in the conversation, and the model server refused every request that carried it."""
import io
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from project_folder import ScriptedAgent  # first: it points the server at throwaway folders
import backend
import context
import tools
import nonos_local as nl
from prompts import CUT_OFF

HALF = '{"path": "btree.py", "content": "class Node:\\n    def __init__(self'


class CutOff(ScriptedAgent):
    def run_with(self, first, cut):
        """The first reply is `first`, a list of (kind, piece); then the model writes the file and is done."""
        script, rest = [first], iter([
            [("tool_calls", [{"id": "b", "name": "write_file", "arguments": json.dumps({"path": "a.txt", "content": "x"})}])]])
        sent = []

        def stream(key, msgs, **kw):
            sent.append([dict(m) for m in msgs])
            for m in msgs:                                  # what llama-server does with every call it is sent
                for call in m.get("tool_calls") or []:
                    if not isinstance(json.loads(call["function"]["arguments"]), dict):
                        raise ValueError("arguments are not an object")
            nl.BACKEND.cut = cut and len(sent) == 1
            yield from script.pop() if script else next(rest, [("text", "DONE: written")])

        self.addCleanup(setattr, nl.BACKEND, "cut", False)
        real = mock.patch.object
        with real(nl.BACKEND, "stream", stream), real(nl.AGENT, "_receipt"), \
                mock.patch("agent.power.cool_pause", return_value=0):
            job = nl.AGENT.new_job("write it", "driver", True, self.dir)
            self.addCleanup(nl.AGENT.jobs.pop, job["id"], None)
            nl.AGENT._run(job, max_steps=12)
        self.assertEqual([e["text"] for e in job["events"] if e["kind"] == "error"], [])
        self.assertEqual((self.dir / "a.txt").read_text(), "x")
        self.assertFalse((self.dir / "btree.py").exists())
        return sent

    def call(self, arguments):
        return [("tool_calls", [{"id": "a", "name": "write_file", "arguments": arguments}])]

    def test_a_call_cut_at_the_limit_is_told_to_write_in_parts(self):
        self.assertEqual(self.run_with(self.call(HALF), cut=True)[1][-1]["content"], CUT_OFF)

    def test_the_finished_lines_of_a_cut_file_are_kept_and_the_rest_is_added(self):
        """Seen on 1 January: the 35B wrote 4,096 tokens of a proof script, lost them all, and began again."""
        lines = [f"x{n} = {n}" for n in range(40)]
        whole = json.dumps({"path": "long.py", "content": "\n".join(lines) + "\n"})
        replies = [[("tool_calls", [{"id": "a", "name": "write_file", "arguments": whole[:whole.index("x30") + 2]}])],
                   [("tool_calls", [{"id": "b", "name": "write_file", "arguments": json.dumps({"path": "long.py", "content": "\n".join(lines[30:]) + "\n", "append": True})}])],
                   [("text", "DONE: written")], [("text", "DONE: written")]]
        seen = []

        def stream(key, msgs, **kw):
            seen.append([dict(m) for m in msgs])
            nl.BACKEND.cut = len(seen) == 1
            yield from replies[len(seen) - 1]

        self.addCleanup(setattr, nl.BACKEND, "cut", False)
        with mock.patch.object(nl.BACKEND, "stream", stream), mock.patch.object(nl.AGENT, "_receipt"), mock.patch("agent.power.cool_pause", return_value=0):
            job = nl.AGENT.new_job("write it", "driver", True, self.dir)
            self.addCleanup(nl.AGENT.jobs.pop, job["id"], None)
            nl.AGENT._run(job, max_steps=12)
        self.assertEqual((self.dir / "long.py").read_text(), "\n".join(lines) + "\n")
        self.assertIn("kept its 30 finished lines", seen[1][-1]["content"])

    def test_half_a_file_never_replaces_a_whole_one(self):
        (self.dir / "old.py").write_text("whole\n")
        half = json.dumps({"path": "old.py", "content": "a\n" * 50})[:-20]
        with mock.patch("agent.inside_sandbox", side_effect=lambda p: self.dir / p):
            self.assertEqual(nl.AGENT._part_of_a_file({"name": "write_file", "arguments": half}), {})
            self.assertTrue(nl.AGENT._part_of_a_file({"name": "write_file", "arguments": half.replace("old", "new")}))

    def test_broken_arguments_are_sent_back(self):
        self.assertIn("not a valid JSON object", self.run_with(self.call(HALF), cut=False)[1][-1]["content"])

    def test_arguments_that_are_not_an_object_are_sent_back(self):
        self.assertIn("not an object", self.run_with(self.call("[1]"), cut=False)[1][-1]["content"])

    def test_a_trimmed_text_is_never_written_to_a_file(self):
        with mock.patch.object(tools, "root", return_value=self.dir):
            for cut in (context.shrink("y" * 5000), context._stub("y" * 5000)):
                with self.assertRaisesRegex(ValueError, "read_file"):
                    tools.run_tool("write_file", {"path": "a.txt", "content": cut})

    def test_a_full_context_makes_room_and_asks_again(self):
        asked = []

        def stream(key, msgs, **kw):
            asked.append([dict(m) for m in msgs])
            nl.BACKEND.cut = nl.BACKEND.full = len(asked) == 1
            yield "text", "I w" if len(asked) == 1 else "DONE: nothing to do"

        self.addCleanup(setattr, nl.BACKEND, "full", False)
        self.addCleanup(setattr, nl.BACKEND, "cut", False)
        with mock.patch.object(nl.BACKEND, "stream", stream), mock.patch.object(nl.AGENT, "_receipt"):
            job = nl.AGENT.new_job("look", "driver", True, self.dir)
            self.addCleanup(nl.AGENT.jobs.pop, job["id"], None)
            nl.AGENT._run(job, max_steps=6)
        self.assertEqual(asked[0], asked[1])              # the half answer is dropped, and the model is not blamed for it
        self.assertEqual([e["text"] for e in job["events"] if e["kind"] == "final"], ["nothing to do"])

    def test_a_cut_reply_without_a_call_is_told_the_reason(self):
        self.assertEqual(self.run_with([("text", "I will now write")], cut=True)[1][-1]["content"], CUT_OFF)


class Finish(unittest.TestCase):
    def cut(self, reason, written=4096):
        body = "".join(f"data: {json.dumps(c)}\n\n" for c in (
            {"choices": [{"delta": {"content": "hi"}, "finish_reason": None}]},
            {"choices": [{"delta": {}, "finish_reason": reason}], "timings": {"predicted_n": written}}, {"choices": []})) + "data: [DONE]\n\n"
        model = backend.Backend()
        with mock.patch.object(model, "ensure"), mock.patch.object(model, "request_model", return_value="fake"), \
                mock.patch.dict(backend.MODELS, {"fake": {"kind": "llama"}}), \
                mock.patch.object(backend, "open_local", return_value=io.BytesIO(body.encode())):
            self.assertEqual(list(model.stream("fake", [])), [("text", "hi")])
        return model.cut, model.full

    def test_the_limit_is_told_from_a_normal_end(self):
        self.assertEqual(self.cut("length"), (True, False))
        self.assertEqual(self.cut("stop", 20), (False, False))

    def test_a_full_context_is_told_from_a_long_reply(self):
        self.assertEqual(self.cut("length", 20), (True, True))


if __name__ == "__main__":
    unittest.main()
