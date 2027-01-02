"""The agent does not go round in circles: the same call with the same answer and no edit in between is
flagged, and after three of those it is told to finish."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import throwaway  # noqa: F401  first: it points the server at throwaway folders
import agent
import circles
import nonos_local as nl


class NoCircles(unittest.TestCase):
    def drive(self, script):
        work = Path(tempfile.mkdtemp(prefix="nl-circles-", dir=nl.SANDBOX))
        self.addCleanup(shutil.rmtree, work, True)
        seen, self.thinks = [], []

        def fake_stream(key, msgs, **kw):
            seen.append([dict(m) for m in msgs])
            self.thinks.append(kw["think"])
            i = sum(1 for m in msgs if m["role"] == "assistant")
            if i < len(script):
                name, args = script[i]
                if kw["think"]:
                    yield "think", "why it is stuck"
                yield "tool_calls", [{"id": f"c{i}", "name": name, "arguments": json.dumps(args)}]
            else:
                yield "text", "DONE: finished"
        job = nl.AGENT.new_job("check it", "fake", True, work)
        with mock.patch.object(nl.BACKEND, "stream", fake_stream), mock.patch.object(nl.BACKEND, "last_net", None, create=True), \
             mock.patch.object(agent.agent_checks, "python_here", list), \
             mock.patch.object(agent, "SIGNER", None):          # never write a test receipt into the real store
            try:
                nl.AGENT._run(job, max_steps=len(script) + 3)
            finally:
                for k in ("root", "net", "jid", "seen"):
                    nl._LOCAL.__dict__.pop(k, None)
        self.addCleanup(nl.AGENT.jobs.pop, job["id"], None)
        return seen[-1]

    def test_repeated_passing_checks_are_flagged_then_stopped(self):
        msgs = self.drive([("run", {"command": "echo ok"})] * 4)
        tool_out = [m["content"] for m in msgs if m["role"] == "tool"]
        self.assertNotIn("NOTE: you already made this exact call", tool_out[0])
        self.assertTrue(all("NOTE: you already made this exact call" in t for t in tool_out[1:]))
        self.assertTrue(any(m["role"] == "user" and "You keep making the same call" in m["content"] for m in msgs))

    def test_a_repeated_check_names_the_next_step_and_then_it_thinks(self):
        # on 31 December the 180B ran one good check nine times in a row, with that note under each
        plan = ("plan", {"steps": ["[x] write the core", "[ ] write the command line", "[ ] write the tests"]})
        msgs = self.drive([plan] + [("run", {"command": "echo ok"})] * 3 + [("run", {"command": "echo new"})])
        out = [m["content"] for m in msgs if m["role"] == "tool"]
        self.assertNotIn("not ticked", out[1])
        self.assertIn("not ticked: write the command line.", out[2])
        self.assertEqual(self.thinks, [False, False, False, False, agent.THINK["stuck"], False])

    def test_a_failing_command_is_recognised_though_its_temp_folder_has_a_new_name(self):
        script = "echo worked; echo \"OSError: Read-only file system: '$(mktemp -u)/x.json'\"; exit 1"
        msgs = self.drive([("run", {"command": script})] * 3)
        out = [m["content"] for m in msgs if m["role"] == "tool"]
        self.assertNotIn("NOTE", out[0])
        for told in out[1:]:
            self.assertIn("stopped at the same error", told)
            self.assertIn("worked", told)

    def test_only_what_is_new_in_every_run_is_ignored(self):
        for a, b, same in (("ran in 0.31s", "ran in 2.1s", True), ("'/tmp/tmp_ei3bx0g/a.json'", "'/tmp/tmp6m0epojo/a.json'", True), ("<A at 0x7f11aa22>", "<A at 0x7f99bb33>", True),
                           ("/var/folders/x1/abc/T/tmpq1w2e3r4/a", "/var/folders/x1/abc/T/tmpz9y8x7w6/a", True), ("2027-01-01 13:20:11 up", "2027-01-01 13:21:59 up", True),
                           ("3 passed", "4 passed", False), ("line 12", "line 13", False), ("/tmp/out.txt", "/tmp/in.txt", False), ("total 2700", "total 900", False)):
            self.assertEqual(circles.lasting(a) == circles.lasting(b), same, (a, b))

    def test_a_plan_that_is_never_ticked_does_not_send_it_back_to_the_first_step(self):
        plan = ("plan", {"steps": ["Read every file", "Write REVIEW.md"]})
        msgs = self.drive([plan, ("write_file", {"path": "REVIEW.md", "content": "a.py:1 is wrong\n"}), ("run", {"command": "echo ok"}),
                           ("run", {"command": "echo ok"}), plan])
        out = [m["content"] for m in msgs if m["role"] == "tool"]
        for told in (out[3], out[4]):
            self.assertIn("you have written REVIEW.md", told)
            self.assertNotIn("not ticked: Read every file", told)

    def test_a_model_with_a_steady_effort_reasons_in_its_reply(self):
        with mock.patch.dict(agent.MODELS, {"fake": {"kind": "llama", "steady_effort": "off"}}):
            msgs = self.drive([("run", {"command": "echo ok"})] * 3 + [("run", {"command": "echo new"})])
        self.assertFalse(any(self.thinks))
        self.assertEqual(sum(m["content"] == agent.THINK_ALOUD for m in msgs), 1)

    def test_what_a_model_with_one_effort_thought_goes_back_with_its_reply(self):
        """The engine holds the thinking as part of the reply. Without it the next prompt differs there, and is read again from there on."""
        for spec, want in (({"steady_effort": "high"}, ["why it is stuck"]), ({}, [])):
            with self.subTest(spec), mock.patch.dict(agent.MODELS, {"fake": {"kind": "llama", **spec}}):
                msgs = self.drive([("run", {"command": "echo ok"})] * 3 + [("run", {"command": "echo new"})])
                self.assertEqual([m["reasoning_content"] for m in msgs if "reasoning_content" in m], want)

    def test_a_model_asked_for_its_reasons_may_also_finish(self):
        # on 1 January the 35B noted "the one call: report DONE" and sent its plan, 27 times: a call was all it had been offered
        self.assertIn("DONE:", agent.THINK_ALOUD)
        self.assertIn("This once", agent.THINK_ALOUD)

    def test_a_file_that_goes_back_and_forth_makes_it_think(self):
        self.drive([("write_file", {"path": "a.txt", "content": text}) for text in ("one", "two", "one")])
        self.assertEqual(self.thinks[:4], [False, False, False, agent.THINK["stuck"]])

    def test_a_missing_pytest_is_explained_once(self):
        # on 27 December a job on a server spent over 80 steps searching the disk for pytest
        for said in ("/usr/bin/python3: No module named pytest", "sh: 1: pytest: not found", "bash: pytest: command not found"):
            msgs = self.drive([("run", {"command": f"echo '{said}'; echo {i}"}) for i in range(2)])
            told = [m["content"] for m in msgs if m["role"] == "user" and "pytest is not installed" in m["content"]]
            self.assertEqual(len(told), 1, said)
            self.assertIn("python3 -m unittest", told[0])

    def test_an_empty_folder_is_not_searched(self):
        # on 28 December a question about pasted code sent the agent round an empty folder for 13 steps
        msgs = self.drive([("search", {"pattern": "shift"}), ("write_file", {"path": "a.py", "content": "shift = 1\n"}), ("search", {"pattern": "shift"})])
        self.assertIn("This folder is empty", msgs[1]["content"])
        out = [m["content"] for m in msgs if m["role"] == "tool"]
        self.assertIn("This folder is empty", out[0])
        self.assertIn("a.py", out[2])

    def test_pytest_that_works_is_left_alone(self):
        msgs = self.drive([("run", {"command": "echo 'pytest: 3 passed'"})])
        self.assertFalse(any("pytest is not installed" in m["content"] for m in msgs if m["role"] == "user"))

    def test_an_edit_in_between_makes_a_rerun_fresh(self):
        msgs = self.drive([("run", {"command": "echo ok"}), ("write_file", {"path": "a.txt", "content": "x"}),
                           ("run", {"command": "echo ok"})])
        self.assertFalse(any("NOTE: you already" in m["content"] for m in msgs if m["role"] == "tool"))


if __name__ == "__main__":
    unittest.main()
