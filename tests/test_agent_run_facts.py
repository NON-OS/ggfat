"""What a bench run took, and whether a review finished as it should, are read from what the run left behind."""
import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from project_folder import ProjectFolder, ScriptedAgent, write  # first: it points the server at throwaway folders
import bench_agent
import engine_log
import review_facts
import second_look


def answer(task, read, wrote, held, slot=0):
    """The lines llama-server writes for one answer."""
    begin = f"1.00.000.000 I slot print_timing: id  {slot} | task {task} | "
    return (f"{begin}prompt eval time =    900.00 ms /  {read} tokens (    1.00 ms per token,  1000.00 tokens per second)\n"
            f"{begin}       eval time =    500.00 ms /  {wrote} tokens (    1.00 ms per token,  1000.00 tokens per second)\n"
            f"1.00.000.000 I slot      release: id  {slot} | task {task} | stop processing: n_tokens = {held}, truncated = 0\n")


class WhatARunTook(unittest.TestCase):
    def test_only_what_the_engine_had_read_before_counts_as_read_again(self):
        first, more = answer(1, 3000, 100, 3100), answer(2, 250, 50, 3400)
        self.assertEqual(engine_log.tokens(first + more), {"read": 3250, "read_again": 0, "written": 150})
        whole = answer(2, 3350, 50, 3400)               # the same step, but everything was read anew
        self.assertEqual(engine_log.tokens(first + whole), {"read": 6350, "read_again": 3100, "written": 150})

    def test_a_question_beside_the_conversation_is_not_reading_again(self):
        log = answer(1, 3000, 100, 3100) + answer(2, 900, 20, 920, slot=1) + answer(3, 250, 50, 3400)
        self.assertEqual(engine_log.tokens(log)["read_again"], 0)

    def test_an_answer_that_was_broken_off_is_left_out(self):
        self.assertEqual(engine_log.tokens(answer(1, 3000, 100, 3100).split("\n")[0]), {"read": 0, "read_again": 0, "written": 0})

    def test_only_the_part_of_the_log_after_the_start_counts(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "backend.log"
            self.assertEqual((engine_log.size(file), engine_log.since(file, 0)["read"]), (0, 0))
            file.write_text(answer(1, 3000, 100, 3100))
            place = engine_log.size(file)
            with open(file, "a") as log:
                log.write(answer(2, 40, 5, 45))
            self.assertEqual(engine_log.since(file, place), {"read": 40, "read_again": 0, "written": 5})

    def test_the_table_says_why_a_run_failed(self):
        row = {"task": "review_vault", "done": False, "check": "13 findings", "steps": 37, "seconds": 4340, "tokens": {"read": 9, "read_again": 2, "written": 5}}
        text = bench_agent.table([row, {**row, "done": True, "check": ""}]).splitlines()
        self.assertRegex(text[1], r"1  review_vault +FAILED +37 +4340 +9 +2 +5  13 findings$")
        self.assertRegex(text[2], r"2  review_vault +passed")


class HowAReviewEnded(ScriptedAgent, ProjectFolder):
    def facts(self, report, *replies):
        write(self.dir, {"a.py": "".join(f"v{n} = {n}\n" for n in range(1, 21))})
        wrote = [("write_file", {"path": "REVIEW.md", "content": report})] if report else []
        job, _ = self.drive([("read_file", {"path": "a.py"}), *wrote, *replies], task="Review this code. Write REVIEW.md.")
        return [good for good, _ in review_facts.facts(job)]

    def found(self, *lines):
        return "".join(f"- a.py:{n} is wrong\n" for n in lines)

    def test_one_that_did_everything(self):
        keep = "\n".join(f"{n}. KEEP yes" for n in range(1, 6))
        self.assertEqual(self.facts(self.found(2, 4, 6, 8, 10), "DONE: 5", "DONE: 5", keep), [True] * 4)

    def test_a_short_report_needs_no_second_reader(self):
        self.assertLess(2, second_look.FEWEST)
        self.assertEqual(self.facts(self.found(2, 4), "DONE: 2", "DONE: 2"), [True] * 4)

    def test_a_line_that_does_not_exist_is_named(self):
        self.assertEqual(self.facts(self.found(2, 400), "DONE: 2", "DONE: 2"), [True, True, False, True])

    def test_one_without_a_report(self):
        self.assertEqual(self.facts("", "DONE: fine", "DONE: fine"), [True, False, False, False])

    def test_no_review_at_all_is_said(self):
        with mock.patch.object(review_facts.jobstore, "summaries", list), mock.patch.object(sys, "argv", ["review_facts"]), \
                contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(SystemExit, "no such review"):
            review_facts.main()


if __name__ == "__main__":
    unittest.main()
