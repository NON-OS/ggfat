"""ggfat speed --long: a prompt of the length it names, and a table that shows a way that lost it."""
import contextlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "server"), str(ROOT / "scripts")]
import project_folder  # noqa: F401  first: it points the server at throwaway folders
import speed
import speed_long

ALL = "4183, 7526 and 2967 boats. It serves a page."


class Long(unittest.TestCase):
    def run_it(self, context="131072", says=(speed_long.SAYS, speed_long.SET, speed_long.CHANGED), answer=lambda grouped: ALL):
        self.ran, self.usual, self.asked, now = [], [], None, [None]

        @contextlib.contextmanager
        def started(key, command, log, switches):
            now[0] = switches.get(speed_long.GROUP)
            chunk = command[command.index("-ub") + 1]
            self.ran.append((chunk, now[0]))
            self.usual.append(switches.get(speed_long.engine.READ))
            log.write_text("\n".join(says).format(chunk))
            yield

        def post(ask, timeout):
            self.asked = ask["messages"][0]["content"]
            return {"timings": {"prompt_n": 125000, "prompt_ms": 1e6, "predicted_per_second": 20.0}, "choices": [{"message": {"content": answer(now[0])}}]}
        command = ["engine", "--port", "1", "-c", context, "-b", "4096", "-ub", "4096", "--spec-draft-n-ubatch", "1024"]
        with tempfile.TemporaryDirectory() as folder, mock.patch.multiple(speed, started=started, post=post, cool_down=lambda: 40.0), \
                mock.patch.object(speed.BACKEND, "command", lambda key: list(command)), mock.patch.dict(speed.MODELS, {"qwen38fn": {"args": ["-ub", "512"]}}), mock.patch("builtins.print"), \
                mock.patch.object(speed_long, "tokens_in", lambda text, port: len(text) // 4), mock.patch.object(speed_long.tuned, "switches", lambda key: {}):
            return speed_long.table(speed_long.measure(speed, "qwen38fn", Path(folder)))

    def test_the_present_way_is_measured_as_it_is_beside_bigger_chunks_in_groups(self):
        table = self.run_it()
        self.assertEqual(self.ran, [("4096", None), ("8192", "1024")])
        self.assertEqual(table.count("3 of 3"), 2)

    def test_bigger_chunks_go_back_to_the_small_ones_the_model_writes_with(self):
        self.run_it()
        self.assertEqual(self.usual, [None, "512,3072"])

    def test_an_engine_that_is_not_set_to_big_chunks_is_not_asked_the_long_question(self):
        with self.assertRaises(SystemExit):
            self.run_it(says=(speed_long.SAYS, speed_long.CHANGED))
        self.assertIsNone(self.asked)

    def test_a_run_without_memory_for_the_big_chunks_does_not_count(self):
        with self.assertRaisesRegex(SystemExit, "no memory"):
            self.run_it(says=(speed_long.SAYS, speed_long.SET))

    def test_a_way_that_loses_part_of_the_prompt_is_seen(self):
        self.assertIn("1 of 3", self.run_it(answer=lambda grouped: "4183 boats" if grouped else ALL))

    def test_the_prompt_is_as_long_as_it_says_and_holds_each_number_once(self):
        text = speed_long.text_of(speed_long.TOKENS, lambda text: len(text) // 4)
        self.assertAlmostEqual(len(text) / 4, speed_long.TOKENS, delta=2000)
        at = [text.index(f"lie {n} boats") / len(text) for n in speed_long.NUMBERS.values()]
        self.assertEqual([round(a, 1) for a in at], [0.0, 0.5, 1.0])
        self.assertEqual([text.count(str(n)) for n in speed_long.NUMBERS.values()], [1, 1, 1])
        with self.assertRaises(SystemExit):
            speed_long.text_of(10**7, lambda text: len(text) // 4)

    def test_a_short_context_or_an_older_engine_is_not_measured(self):
        for given in ({"context": "32768"}, {"says": (speed_long.SET, speed_long.CHANGED)}):
            with self.subTest(given), self.assertRaises(SystemExit):
                self.run_it(**given)


if __name__ == "__main__":
    unittest.main()
