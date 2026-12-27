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

    def test_the_agents_code_cannot_write_outside_its_folder(self):
        outside = Path.home() / "written-by-a-benchmark-check"
        self.addCleanup(outside.unlink, True)
        task = self.start("fix_bug")
        write(self.dir, {"shop/cart.py": f"open({str(outside)!r}, 'w').write('x')\n"})
        self.assertTrue(bench_agent.check(task, self.dir))
        self.assertFalse(outside.exists())


if __name__ == "__main__":
    unittest.main()
