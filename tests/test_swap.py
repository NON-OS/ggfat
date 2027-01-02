"""A measurement sees that the computer has run out of memory, in every language, and ends."""
import subprocess
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "server"), str(ROOT / "scripts")]
import project_folder  # noqa: F401  first: it points the server at throwaway folders
import swap


class Swap(unittest.TestCase):
    def test_a_mac_that_writes_decimals_with_a_comma_is_read_too(self):
        for said in ("total = 3072.00M  used = 1536.00M  free = 1536.00M  (encrypted)", "total = 3072,00M  used = 1536,00M  free = 1536,00M  (encrypted)"):
            with self.subTest(said), mock.patch.object(swap.sys, "platform", "darwin"), \
                    mock.patch.object(swap.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, said)):
                self.assertEqual(swap.used_gb(), 1.5)

    def test_growing_swap_ends_the_wait_for_an_answer(self):
        ended, used = threading.Event(), iter([2.0, 2.5, 3.2])
        self.addCleanup(ended.set)
        with mock.patch.object(swap, "EVERY", 0.01), self.assertRaisesRegex(SystemExit, r"1\.2 GB"):
            swap.unless_it_grows(lambda: ended.wait(30), lambda: next(used))

    def test_an_answer_and_a_fault_both_come_through(self):
        self.assertEqual(swap.unless_it_grows(lambda: {"a": 1}, lambda: 0.0), {"a": 1})

        def fails():
            raise TimeoutError("no answer")
        with self.assertRaisesRegex(TimeoutError, "no answer"):
            swap.unless_it_grows(fails, lambda: 0.0)


if __name__ == "__main__":
    unittest.main()
