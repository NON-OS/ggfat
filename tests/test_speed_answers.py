"""ggfat speed --answers: hidden tests that take right answers and no others, and a verdict that does not mistake luck for a loss."""
import contextlib
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "server"), str(ROOT / "scripts")]
import project_folder  # noqa: F401  first: it points the server at throwaway folders
import speed
import speed_answers

RIGHT = (ROOT / "tests" / "fixtures" / "short_answers.py").read_text()
NAMES = sorted(p.stem for p in speed_answers.TASKS.glob("*.py"))


def done(*right: bool) -> dict:
    return {f"t{n}": {"wrong": "" if ok else "no", "cut": False, "answer": str(ok)} for n, ok in enumerate(right)}


class Answers(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "darwin" or shutil.which("bwrap"), "needs a sandbox")
    def test_every_task_takes_a_right_answer_and_no_empty_one(self):
        self.assertEqual(len(NAMES), 30)
        for name in NAMES:
            with self.subTest(name):
                self.assertEqual(speed_answers.works(name, RIGHT), "")
                self.assertTrue(speed_answers.works(name, ""))

    def test_the_model_is_asked_for_the_task_and_never_shown_its_tests(self):
        for name in NAMES:
            with self.subTest(name):
                self.assertNotIn("assert", speed_answers.task(name))
                self.assertIn("Write ", speed_answers.task(name))

    def test_the_code_is_found_with_and_without_words_around_it(self):
        self.assertEqual(speed_answers.code_of("Here:\n```python\na = 1\nb = 2\n```\nand\n```\nx\n```"), "a = 1\nb = 2\n")
        self.assertEqual(speed_answers.code_of("a = 1"), "a = 1")
        self.assertEqual(speed_answers.code_of("```python\na = 1"), "a = 1")

    def test_both_ways_run_the_same_engine_and_only_one_gets_the_file(self):
        ran = []

        @contextlib.contextmanager
        def started(key, command, log, switches):
            ran.append((command, switches))
            log.write_text(speed_answers.USED if command[command.index("-lv") + 1] == "4" else "")      # as the engine does
            yield

        reply = {"timings": {"predicted_n": 9, "predicted_per_second": 50.0}, "choices": [{"message": {"content": "```\nx\n```"}}]}
        with tempfile.TemporaryDirectory() as folder, mock.patch.multiple(speed, started=started, post=lambda body, timeout: reply, cool_down=lambda: 40.0), \
                mock.patch.object(speed.BACKEND, "command", lambda key: ["llama-server", "--port", "1"]), mock.patch("builtins.print"), \
                mock.patch.object(speed_answers.engine, "engine_binary", lambda spec: "ours"), mock.patch.object(speed_answers, "works", lambda name, code: code.strip()):
            file = Path(folder).resolve() / "l.gguf"
            rows = speed_answers.measure(speed, "qwen4u", file, Path(folder), ["roman"])
        self.assertEqual(ran[1][0], [*ran[0][0], "--shard", str(file)])
        self.assertEqual((ran[0][0][0], ran[0][1]), ("ours", ran[1][1]))
        self.assertEqual([r["roman"]["wrong"] for r in rows.values()], ["x", "x"])

    def test_a_loss_luck_can_explain_is_not_called_one_and_a_clear_one_is(self):
        small = speed_answers.table({"a": done(True, True, True, False), "b": done(True, False, False, True)})
        self.assertIn("No loss is shown", small)
        self.assertIn("lighter ones: 1 t3", small)
        clear = speed_answers.table({"a": done(*[True] * 9), "b": done(*[True] * 4, *[False] * 5)})
        self.assertIn("worse", clear.splitlines()[-1])
        self.assertIn("4 of 9 right", clear)


if __name__ == "__main__":
    unittest.main()
