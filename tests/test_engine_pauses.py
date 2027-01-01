"""The engine's report of what the processor did while the GPU stood still, compiled out of the patch and given times that are known."""
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_engine_passes import added_file

CC = shutil.which("cc")
MARKS = '''#include "nonos-pauses.h"
#define US 1000LL
static void gpu(long long t0, long long t1) { nonos_span_add(&g_nonos_busy, t0*US, t1*US); }
static void ssd(long long t0, long long t1) { nonos_span_add(&g_nonos_ssd, t0*US, t1*US); }
static void cpu(int kind, long long t0, long long t1) { nonos_span_add(&g_nonos_work[kind], t0*US, t1*US); }
int main(void) {
    (void) gpu; (void) ssd; (void) cpu;
    nonos_pass_add(0, NONOS_WRITES, 6);
    %s
    nonos_pauses_report(stdout);
    nonos_passes_report(stdout);
}
'''


@unittest.skipUnless(CC, "needs a C compiler")
class Pauses(unittest.TestCase):
    def report(self, marks: str) -> dict[str, list[float]]:
        """For pauses of each length: how many, ms in all, ms of choosing, of the graph, of the inputs, of reading experts, and the rest."""
        with tempfile.TemporaryDirectory() as folder:
            for name in ("nonos-passes.h", "nonos-pauses.h"):
                (Path(folder) / name).write_text(added_file(name))
            (Path(folder) / "t.c").write_text(MARKS % marks)
            subprocess.run([CC, "-Wall", "-Wextra", "-Werror", "t.c", "-o", "t", "-lpthread"], cwd=folder, check=True)
            said = subprocess.run([f"{folder}/t"], capture_output=True, text=True, check=True).stdout
        return {long: [float(x) for x in re.findall(r"[\d.]+", rest)] for long, rest in re.findall(r"nonos_pauses: (.+?): (.*)", said)}

    def test_every_part_of_a_pause_has_one_cause_and_they_add_up(self):
        said = self.report("gpu(0, 10000); gpu(20000, 30000); cpu(NONOS_CHOOSING, 9000, 12000); cpu(NONOS_GRAPH, 12000, 16000);"
                           "cpu(NONOS_INPUTS, 16000, 17000); ssd(15000, 19000);")
        self.assertEqual(said, {"under 20000 us": [1, 10, 2, 4, 1, 2, 1]})

    def test_work_while_the_gpu_is_busy_costs_nothing(self):
        said = self.report("gpu(0, 10000); gpu(10100, 30000); cpu(NONOS_GRAPH, 1000, 9000); ssd(11000, 20000);")
        self.assertEqual(said, {"under 300 us": [1, 0.1, 0, 0, 0, 0, 0.1]})

    def test_one_piece_of_work_can_reach_over_pauses_of_several_lengths(self):
        said = self.report("gpu(0, 1000); gpu(3000, 4000); gpu(34000, 35000); gpu(35200, 36000); cpu(NONOS_GRAPH, 0, 36000);")
        self.assertEqual(said, {"under 300 us": [1, 0.2, 0, 0.2, 0, 0, 0], "under 3000 us": [1, 2, 0, 2, 0, 0, 0], "longer": [1, 30, 0, 30, 0, 0, 0]})


if __name__ == "__main__":
    unittest.main()
