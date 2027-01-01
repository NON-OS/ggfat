"""The engine's report of what the GPU did in each kind of pass, compiled out of the patch and given times that are known."""
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

PATCH = Path(__file__).resolve().parent.parent / "engine" / "moe-fast-read.patch"
CC = shutil.which("cc")
MARKS = '''#include "nonos-passes.h"
#define MS 1000000LL
static void pass(long long ms, int kind, int tokens) { nonos_pass_add(ms*MS, kind, tokens); }
static void gpu(long long t0, long long t1) { nonos_span_add(&g_nonos_busy, t0*MS, t1*MS); }
static void ssd(long long t0, long long t1) { nonos_span_add(&g_nonos_ssd, t0*MS, t1*MS); }
int main(void) {
    (void) pass; (void) gpu; (void) ssd;
    %s
    nonos_passes_report(stdout);
    %s
}
'''


def added_file(name: str) -> str:
    """A file the patch adds, as it lands in llama.cpp."""
    part = re.search(rf"^diff --git a/\S*{re.escape(name)} .*?(?=^diff --git |\Z)", PATCH.read_text(), re.M | re.S)[0]
    return "".join(line[1:] + "\n" for line in part.split("\n@@ ", 1)[1].splitlines()[1:] if line.startswith("+"))


@unittest.skipUnless(CC, "needs a C compiler")
class Passes(unittest.TestCase):
    def report(self, marks: str, then: str = "") -> dict[str, list[float]]:
        """For each kind of pass: how many, tokens, ms each, GPU at work, still, still during a read."""
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "nonos-passes.h").write_text(added_file("nonos-passes.h"))
            (Path(folder) / "t.c").write_text(MARKS % (marks, then))
            subprocess.run([CC, "-Wall", "-Wextra", "-Werror", "t.c", "-o", "t", "-lpthread"], cwd=folder, check=True)
            said = subprocess.run([f"{folder}/t"], capture_output=True, text=True, check=True).stdout
        return {kind: [float(x) for x in re.findall(r"[\d.]+", rest)] for kind, rest in re.findall(r"nonos_passes: (\w+): (.*)", said)}

    def test_a_read_counts_only_while_the_gpu_stands_still(self):
        said = self.report("pass(0, NONOS_WRITES, 6); gpu(0, 60); ssd(50, 75); pass(100, NONOS_HELPER, 1);")
        self.assertEqual(said, {"writing": [1, 6, 100, 60, 40, 15]})

    def test_buffers_and_reads_that_overlap_count_once_in_any_order(self):
        said = self.report("pass(0, NONOS_WRITES, 6); gpu(30, 60); gpu(0, 40); ssd(70, 90); ssd(65, 80); pass(100, NONOS_HELPER, 1);")
        self.assertEqual(said, {"writing": [1, 6, 100, 60, 40, 25]})

    def test_a_prompt_does_not_change_what_a_writing_pass_costs(self):
        writes = "pass(1000, NONOS_WRITES, 6); gpu(1000, 1050); pass(1100, NONOS_HELPER, 1);"
        alone = self.report(writes)
        both = self.report("pass(0, NONOS_READS, 512); gpu(0, 900); ssd(900, 1000);" + writes)
        self.assertEqual(both["writing"], alone["writing"])
        self.assertEqual(both["prompt"], [1, 512, 1000, 900, 100, 100])

    def test_the_pause_between_two_questions_is_left_out(self):
        said = self.report("for (int i = 0; i < 4; ++i) { pass(100*i, NONOS_WRITES, 6); gpu(100*i, 100*i + 70); } pass(9000, NONOS_HELPER, 1);")
        self.assertEqual(said, {"writing": [4, 6, 100, 70, 30, 0]})

    def test_a_report_starts_afresh(self):
        once = "pass(0, NONOS_WRITES, 6); gpu(0, 60); pass(100, NONOS_HELPER, 1);"
        self.assertEqual(self.report("", then=once.replace("(0,", "(500,").replace("60)", "530)").replace("(100,", "(600,") + "nonos_passes_report(stdout);"),
                         {"writing": [1, 6, 100, 30, 70, 0]})
        self.assertEqual(self.report(once, then='puts("nonos_passes: again: 0"); nonos_passes_report(stdout);'), {"writing": [1, 6, 100, 60, 40, 0], "again": [0]})


if __name__ == "__main__":
    unittest.main()
