"""The agent benchmark's hidden checks: they refuse untouched work, accept right work, and run in the sandbox."""
import shutil
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from project_folder import ProjectFolder, write  # first: it points the server at throwaway folders
import bench_agent

FIXED_CART = {
    "shop/cart.py": "from shop.voucher import reduce\n\n\ndef total(lines, voucher=None):\n"
                    "    amount = sum(line['price'] * line['count'] for line in lines)\n"
                    "    return reduce(amount, voucher) if voucher else amount\n",
    "shop/voucher.py": "def reduce(amount, voucher):\n    value = voucher['value']\n"
                       "    off = amount * value // 100 if voucher['kind'] == 'percent' else value\n"
                       "    return max(0, amount - off)\n"}


@unittest.skipUnless(sys.platform == "darwin" or shutil.which("bwrap"), "needs a sandbox")
class HiddenChecks(ProjectFolder):
    def start(self, name):
        task = bench_agent.TASKS / name
        if (task / "start").is_dir():
            shutil.copytree(task / "start", self.dir, dirs_exist_ok=True)
        return task

    def test_untouched_work_fails_every_check(self):
        for task in sorted(bench_agent.TASKS.iterdir()):
            with self.subTest(task.name):
                self.assertTrue(bench_agent.check(self.start(task.name), self.dir))

    def test_right_work_passes(self):
        task = self.start("fix_bug")
        write(self.dir, FIXED_CART)
        self.assertEqual(bench_agent.check(task, self.dir), "")

    def test_right_work_passes_the_large_tasks(self):
        for answer in sorted((Path(__file__).parent / "fixtures" / "agent_answers").iterdir()):
            with self.subTest(answer.name):
                shutil.rmtree(self.dir)
                self.dir.mkdir()
                task = self.start(answer.name)
                shutil.copytree(answer, self.dir, dirs_exist_ok=True)
                if answer.name == "tidy_project":
                    for old in (task / "start").iterdir():
                        (self.dir / old.name).unlink()
                self.assertEqual(bench_agent.check(task, self.dir), "")

    def test_the_same_call_twice_is_counted(self):
        look = {"tool": "search", "args": {"pattern": "a"}}
        self.assertEqual(bench_agent.calls_made([look, look, {"tool": "run", "args": {}}]), {"tools": {"search": 2, "run": 1}, "repeated": 1})

    def test_a_review_that_names_every_line_fails(self):
        task = self.start("review_vault")
        lines = "".join(f"pool/{name}.py:{n} wrong\n" for name in ("deposit", "withdraw", "admin", "price", "export") for n in range(1, 30))
        write(self.dir, {"REVIEW.md": lines})
        self.assertIn("at most", bench_agent.check(task, self.dir))

    def test_the_stricter_check_wants_the_cause_and_not_only_the_line(self):
        task = self.start("review_vault")
        right = ("pool/withdraw.py:11 never checks that the caller holds the shares\npool/admin.py:23 any caller can become admin\n"
                 "pool/price.py:20 a stale price is accepted\n")
        for last, passes in (("pool/transfer.py:11 never updates the total of the pool\n", False),
                             ("pool/transfer.py:11 a transfer with sender == receiver makes shares\n", True)):
            with self.subTest(last):
                write(self.dir, {"REVIEW.md": right + last})
                self.assertEqual(bench_agent.check(task, self.dir), "")
                self.assertEqual(bench_agent.check(task, self.dir, "strict.py") == "", passes)
        write(self.dir, {"REVIEW.md": right + last + "".join(f"pool/maths.py:{n} may be a string\n" for n in (4, 8, 12))})
        self.assertEqual(bench_agent.check(task, self.dir), "")
        self.assertIn("3 findings name no fault", bench_agent.check(task, self.dir, "strict.py"))

    def test_the_agents_code_cannot_write_outside_its_folder(self):
        outside = Path.home() / "written-by-a-benchmark-check"
        self.addCleanup(outside.unlink, True)
        task = self.start("fix_bug")
        write(self.dir, {"shop/cart.py": f"open({str(outside)!r}, 'w').write('x')\n"})
        self.assertTrue(bench_agent.check(task, self.dir))
        self.assertFalse(outside.exists())


if __name__ == "__main__":
    unittest.main()
