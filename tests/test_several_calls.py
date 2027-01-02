"""Several tool calls in one reply: files are read together, and of anything else the model hears what was not carried out.

On 2 January the 35B asked for three files in one reply, got the first, and was never told that the other two were not read."""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from project_folder import ScriptedAgent, write  # first: it points the server at throwaway folders
import agent
import several_calls


def call(name, **args):
    return {"id": "", "name": name, "arguments": json.dumps(args)}


class SeveralCalls(ScriptedAgent):
    def replies(self, *calls):
        """What the model is sent after a reply with these calls."""
        write(self.dir, {"a.py": "A = 1\n", "b.py": "B = 2\n"})
        with mock.patch.object(agent, "calls_in_text", lambda text: [dict(c) for c in calls] if text == "several" else []):
            _, seen = self.drive(["several", "DONE: read"])
        return "\n".join(str(m["content"]) for m in seen[1][len(seen[0]):])

    def test_files_asked_for_in_one_reply_are_all_read(self):
        sent = self.replies(call("read_file", path="a.py"), call("read_file", path="b.py"))
        self.assertIn("A = 1", sent)
        self.assertIn("B = 2", sent)

    def test_a_call_that_was_not_carried_out_is_named(self):
        sent = self.replies(call("read_file", path="a.py"), call("run", command="touch made"))
        self.assertIn("only the first", sent)
        self.assertIn("run", sent.split("only the first")[1])
        self.assertFalse((self.dir / "made").exists())

    def test_each_file_read_together_is_checked_as_if_it_were_alone(self):
        outside = self.dir.parent / "outside.txt"
        outside.write_text("kept secret")
        self.addCleanup(outside.unlink)
        (self.dir / "link.py").symlink_to(outside)
        for path in (str(outside), "../outside.txt", "link.py"):
            with self.subTest(path):
                sent = self.replies(call("read_file", path=path), call("read_file", path="b.py"))
                self.assertNotIn("kept secret", sent)
                self.assertIn("B = 2", sent)

    def test_what_is_not_only_a_path_stays_as_it_is(self):
        some = call("read_file", path="a.py", start=3)
        for calls, want in (([some], (some, [])), ([some, call("read_file", path="b.py")], (some, ["read_file"])), ([some, some], (some, [])),
                            ([{"id": "", "name": "read_file", "arguments": "{"}, some], ({"id": "", "name": "read_file", "arguments": "{"}, ["read_file"]))):
            with self.subTest(calls=calls):
                self.assertEqual(several_calls.as_one(calls), want)


if __name__ == "__main__":
    unittest.main()
