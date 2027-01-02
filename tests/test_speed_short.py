"""ggfat speed --short, and the switch of the engine it tests."""
import contextlib
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "server"), str(ROOT / "scripts")]
import project_folder  # noqa: F401  first: it points the server at throwaway folders
import engine_code
import speed
import speed_short
import tuned

LIMIT = '''#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#define LLAMA_LOG_INFO(...) fprintf(stderr, __VA_ARGS__)
%s
int main() { printf("%%d", (int) moe_cached_batch()); }
'''


class Short(unittest.TestCase):
    def run_it(self, answer=lambda way: "same", says="nonos_keep_prompt"):
        now, self.ran = [None], []

        @contextlib.contextmanager
        def started(key, command, log, switches):
            now[0] = switches.get(speed_short.KEEP)
            self.ran.append(switches)
            log.write_text(says if now[0] else "")
            yield

        def post(ask):
            return {"timings": {"prompt_n": 44, "prompt_ms": 3000.0, "predicted_n": 80, "predicted_ms": 1500.0 if now[0] else 2000.0},
                    "choices": [{"message": {"content": answer(now[0])}}]}
        with tempfile.TemporaryDirectory() as folder, mock.patch.multiple(speed, started=started, post=post, cool_down=lambda: None, RECORD_REST=0), \
                mock.patch.object(speed.BACKEND, "command", lambda key: ["engine", "--port", "1"]), mock.patch("builtins.print"), \
                mock.patch.object(tuned, "switches", lambda key: {tuned.LEAN: "6.4"}):
            return speed_short.table(speed_short.measure(speed, "qwen38fn", Path(folder), 2))

    def test_both_ways_take_turns_and_neither_leans_toward_the_cache(self):
        table = self.run_it()
        self.assertEqual([s.get(speed_short.KEEP) for s in self.ran].count("256"), 2)
        self.assertEqual({s[tuned.LEAN] for s in self.ran}, {"0"})
        self.assertIn("5.00, 5.00", table)
        self.assertIn("4.50, 4.50", table)
        self.assertNotIn("not all the same", table)

    def test_different_answers_are_told(self):
        self.assertIn("not all the same", self.run_it(answer=str))

    def test_an_engine_without_the_switch_is_not_measured_as_if_it_had_it(self):
        with self.assertRaises(SystemExit):
            self.run_it(says="")

    def test_every_question_quotes_a_file_that_is_there(self):
        asked = [speed_short.question(file, chars) for _, file, chars in speed_short.QUESTIONS]
        self.assertEqual(len(set(asked)), len(asked))

    def test_without_the_switch_a_prompt_over_32_tokens_stays_out_of_the_cache(self):
        with tempfile.TemporaryDirectory() as folder:
            source = engine_code.patched_source(Path(folder))
            code = source / "src" / "llama-moe-cache.cpp"
            self.assertIn("n_tokens > moe_cached_batch()", engine_code.function(code, "    ggml_tensor * get_slot_map("))
            (Path(folder) / "t.cpp").write_text(LIMIT % engine_code.function(code, "static int64_t moe_cached_batch() {"))
            subprocess.run(["c++", "-std=c++17", "t.cpp", "-o", "t"], cwd=folder, check=True)
            plain = {k: v for k, v in os.environ.items() if k != speed_short.KEEP}
            limits = [int(subprocess.run([f"{folder}/t"], env={**plain, **more}, capture_output=True, check=True).stdout)
                      for more in ({}, {speed_short.KEEP: "128"}, {speed_short.KEEP: "5"}, {speed_short.KEEP: "9999"})]
        self.assertEqual(limits, [32, 128, 32, 256])


if __name__ == "__main__":
    unittest.main()
