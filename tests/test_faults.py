"""Edges of four parts of the agent: a repeated reply with more than one tool call, a finding whose file
vanishes between two calls, and a held git path with a line break in its name. None of these is a known bug: the tests
hold that each part already stands up to the edge, and say in words why, so a later change that breaks one is caught."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import throwaway  # noqa: F401  first: it points the server at throwaway folders
import mac_git_rules
import same_reply
import second_look
import seatbelt


def _reply(i):
    # As the agent writes it: the model sends a plan and a run in one reply, but the loop acts on the first call only
    # (agent.py c0 = calls[0]) and stores a result for that call alone. same_reply must stay right under that shape.
    return {"role": "assistant", "content": "", "tool_calls": [
        {"id": f"p{i}", "function": {"name": "plan", "arguments": '{"p":"the old plan"}'}},
        {"id": f"r{i}", "function": {"name": "run", "arguments": '{"command":"ls"}'}}]}


class RepeatedMultiCallReply(unittest.TestCase):
    def test_copies_go_and_leave_no_answer_pointing_at_a_gone_call(self):
        msgs = [{"role": "user", "content": "go"}]
        for i in range(4):
            msgs.append(_reply(i))
            msgs.append({"role": "tool", "tool_call_id": f"p{i}", "content": "planned"})  # only the first call answers
        gone = same_reply.forget(msgs, 4)
        self.assertEqual(gone, 4)
        live = {c["id"] for m in msgs if m.get("tool_calls") for c in m["tool_calls"]}
        dangling = [m for m in msgs if m["role"] == "tool" and m["tool_call_id"] not in live]
        self.assertEqual(dangling, [])                       # no tool answer left pointing at a removed call
        self.assertEqual([m for m in msgs if m.get("tool_calls")], [])  # every copy of a plan-only reply is gone

    def test_a_row_is_the_same_only_when_every_call_in_it_matches(self):
        a = _reply(0)
        b = _reply(1)
        b["tool_calls"][1]["function"]["arguments"] = '{"command":"rm x"}'   # second call differs
        msgs = [a, {"role": "tool", "tool_call_id": "p0", "content": "x"},
                b, {"role": "tool", "tool_call_id": "p1", "content": "x"}]
        self.assertEqual(same_reply.forget(msgs, 2), 0)      # not the same to the letter, so nothing is taken


class FileVanishesBetweenCalls(unittest.TestCase):
    def test_a_finding_whose_file_is_gone_is_dropped_not_a_crash(self):
        keep = tempfile.TemporaryDirectory()
        self.addCleanup(keep.cleanup)
        root = Path(keep.name)
        (root / "real.py").write_text("\n".join(f"line {i}" for i in range(1, 60)))
        report = "".join(f"- real.py:{n} a bug\n" for n in (10, 20, 30, 40))
        rows = second_look.findings(report)
        self.assertEqual(len(rows), 4)
        (root / "real.py").unlink()                          # it vanishes before the code is gathered
        ask, asked = second_look.question("task", root, report)   # must not raise
        self.assertEqual((ask, asked), ([], []))             # nothing to show, so nothing to ask


class NameWithALineBreak(unittest.TestCase):
    def test_a_git_path_holding_a_newline_is_still_denied(self):
        work = Path("/w")
        git = Path("/w/ea\nch/.git")
        profile = mac_git_rules.rules(work, [git])
        self.assertFalse(seatbelt.allows(profile, "file-write-create", "/w/ea\nch/.git/hooks/pre-commit"))
        self.assertFalse(seatbelt.allows(profile, "file-write-unlink", "/w/ea\nch/.git"))
        self.assertTrue(seatbelt.allows(profile, "file-write-create", "/w/ea\nch/readme.txt"))


if __name__ == "__main__":
    unittest.main()
