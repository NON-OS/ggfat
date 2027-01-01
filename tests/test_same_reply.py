"""A model that sends the same reply again and again is freed from its own copies before it is told something new."""
import itertools
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from project_folder import ScriptedAgent  # first: it points the server at throwaway folders
import agent
import same_reply


def reply(name, number, text="again", arguments="{}"):
    return [{"role": "assistant", "content": text, "tool_calls": [{"id": f"c{number}", "function": {"name": name, "arguments": arguments}}]},
            {"role": "tool", "tool_call_id": f"c{number}", "content": f"answer {number}"}]


class Copies(unittest.TestCase):
    def test_the_same_plan_goes_and_what_was_said_in_between_stays(self):
        start = [{"role": "user", "content": "task"}, *reply("read_file", 0)]
        said = {"role": "user", "content": "look at b.py too"}
        msgs = [*start, *reply("plan", 1), *reply("plan", 2), said, *reply("plan", 3), *reply("plan", 4)]
        self.assertEqual(same_reply.forget(msgs, 4), 4)
        self.assertEqual(msgs, [*start, said])

    def test_the_first_answer_of_a_command_stays(self):
        msgs = [*reply("run", 1), *reply("run", 2), *reply("run", 3)]
        self.assertEqual(same_reply.forget(msgs, 3), 2)
        self.assertEqual(msgs, reply("run", 1))

    def test_another_reply_in_between_ends_the_row(self):
        msgs = [*reply("plan", 1), *reply("plan", 2), *reply("plan", 3, text="new"), *reply("plan", 4), *reply("plan", 5), *reply("plan", 6)]
        self.assertEqual(same_reply.forget(msgs, 4), 0)
        self.assertEqual(len(msgs), 12)
        self.assertEqual(same_reply.forget([{"role": "user", "content": "x"}], 2), 0)


class InAJob(ScriptedAgent):
    def test_the_model_is_told_without_its_copies_before_it(self):
        same = ("plan", {"steps": ["[ ] fix add"]})
        job, seen = self.drive(itertools.chain([("write_file", {"path": "a.txt", "content": "x"})], [same] * 30))
        told = next(n for n, m in enumerate(seen) if n > agent.STALL and m[-1]["role"] == "user")
        calls = [c["function"]["name"] for m in seen[told] for c in m.get("tool_calls") or []]
        self.assertEqual(calls, ["write_file"])
        self.assertEqual(sum(e["kind"] == "final" for e in job["events"]), 1)


if __name__ == "__main__":
    unittest.main()
