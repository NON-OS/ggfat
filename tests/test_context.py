"""An agent job longer than the context: the conversation is fitted, never refused by the server."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import throwaway  # noqa: F401  first: it points the server at throwaway folders
import config
import context


def job(n_steps: int, result_chars: int) -> list[dict]:
    msgs = [{"role": "system", "content": "s" * 3000}, {"role": "user", "content": "the task"}]
    for i in range(n_steps):
        msgs.append({"role": "assistant", "content": "", "tool_calls": [
            {"id": str(i), "type": "function", "function": {"name": "read_file", "arguments": '{"path": "a.py"}'}}]})
        msgs.append({"role": "tool", "tool_call_id": str(i), "content": f"step {i} " + "x" * result_chars})
    return msgs


class Fit(unittest.TestCase):
    def test_a_long_job_fits_8k(self):
        msgs = job(15, 6000)               # what failed live: 8348 tokens against 8192
        self.assertGreater(context.tokens(msgs), 8192)
        context.fit(msgs, 8192)
        self.assertLessEqual(context.tokens(msgs), 8192 - context.reply_room(8192) - 1200)

    def test_files_the_model_wrote_are_trimmed_too(self):
        # on 27 December a job on a server filled 32768 tokens with the files it had written: only results were
        # trimmed, so nothing got shorter and the job ended
        msgs = job(0, 0)
        for i in range(30):
            args = json.dumps({"path": f"m{i}.py", "content": "x = 1\n" * 700})
            msgs += [{"role": "assistant", "content": "", "tool_calls": [{"id": str(i), "function": {"name": "write_file", "arguments": args}}]},
                     {"role": "tool", "tool_call_id": str(i), "content": "wrote 4200 bytes"}]
        self.assertGreater(context.tokens(msgs), 32768)
        context.fit(msgs, 32768)
        self.assertLessEqual(context.tokens(msgs), 32768 - context.reply_room(32768) - 1200)
        written = [json.loads(m["tool_calls"][0]["function"]["arguments"]) for m in msgs if m["role"] == "assistant"]
        self.assertEqual([a["path"] for a in written], [f"m{i}.py" for i in range(30)])
        self.assertEqual(written[-1]["content"], "x = 1\n" * 700)
        self.assertRegex(written[0]["content"], context.TRIM_MARK)

    def test_task_and_newest_result_stay_whole(self):
        msgs = job(15, 6000)
        newest = msgs[-1]["content"]
        context.fit(msgs, 8192)
        self.assertEqual(msgs[1]["content"], "the task")
        self.assertEqual(msgs[-1]["content"], newest)
        self.assertRegex(msgs[3]["content"], "trimmed to fit|removed to fit")

    def test_a_short_job_is_untouched(self):
        msgs = job(3, 500)
        before = [m.get("content") for m in msgs]
        self.assertEqual(context.fit(msgs, 8192), 0)
        self.assertEqual([m.get("content") for m in msgs], before)

    def test_after_a_fit_the_next_steps_only_append(self):
        # the server's cache covers the unchanged start of the conversation; a fit that trims a
        # little at every step would make the 180B read 5000 tokens again at every step
        msgs = job(15, 6000)
        context.fit(msgs, 8192)
        for i in range(15, 18):
            before = [m.get("content") for m in msgs]
            msgs.append({"role": "assistant", "content": "", "tool_calls": [
                {"id": str(i), "type": "function", "function": {"name": "run", "arguments": '{"cmd": "ls"}'}}]})
            msgs.append({"role": "tool", "tool_call_id": str(i), "content": "x" * 900})
            self.assertEqual(context.fit(msgs, 8192), 0)
            self.assertEqual([m.get("content") for m in msgs[:len(before)]], before)

    def test_one_result_can_never_fill_the_context(self):
        self.assertLess(context.result_cap(8192), 8192 * context.CHARS_PER_TOKEN / 2)
        self.assertEqual(context.result_cap(10**6), 20000)

    def test_ctx_from_model_args(self):
        self.assertEqual(context.model_ctx({"args": ["-c", "8192"]}), 8192)
        self.assertEqual(context.model_ctx({"args": []}), 32768)

    def test_a_computer_with_room_gets_the_long_context(self):
        spec = {"m": {"kind": "llama", "args": ["-c", "32768", "--jinja"], "long_context": {"from_ram_gb": 24, "args": ["-c", "131072", "-ctk", "q8_0"]}}}
        for ram, asked, want in ((16, "", 32768), (23.6, "", 131072), (24, "32768", 32768), (24, "65536", 65536), (16, "junk", 32768), (24, "12", 131072)):
            got = config.with_context(spec, ram, asked)["m"]
            self.assertEqual((context.model_ctx(got), "-ctk" in got["args"]), (want, want > 32768), (ram, asked))
        self.assertEqual(spec["m"]["args"], ["-c", "32768", "--jinja"])

    def test_the_180b_gets_128k_only_when_asked_and_pays_with_its_expert_cache(self):
        spec = {"m": {"kind": "llama", "args": ["-c", "32768"], "moe_cache": {"reserve_gb": 8, "experts_gb": 33},
                      "long_context": {"from_ram_gb": 24, "when_asked": True, "reserve_gb": 1.2, "args": ["-c", "131072", "-ctk", "q8_0"]}}}
        for asked, want, reserve in (("", 32768, 8), ("long", 131072, 9.2), ("32768", 32768, 8), ("65536", 65536, 9.2)):
            got = config.with_context(spec, 24, asked)["m"]
            self.assertEqual((context.model_ctx(got), got["moe_cache"]["reserve_gb"]), (want, reserve), asked)
