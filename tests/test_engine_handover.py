"""The gate that pass B waits behind, compiled out of the patch: who opens it, when, and that it never stays closed."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_engine_passes import added_file

CXX = shutil.which("c++")
PROGRAM = '''#include "llama-moe-handover.h"
#include <cstdio>
static int32_t memory[4];
static bool refuse = false;
static void * hold(void *, void *, size_t, int nodes) { printf("hold %%d\\n", nodes); return refuse ? nullptr : memory; }
static void   open_(void *) { printf("open with %%d\\n", memory[0]); }
int main() {
    moe_handover h;
    h.hold = hold;
    h.open = open_;
    auto finish = [&](int32_t il, int32_t * map) { printf("finish %%d\\n", il); map[0] = 7; };
    %s
}
'''


@unittest.skipUnless(CXX, "needs a C++ compiler")
class Handover(unittest.TestCase):
    def says(self, steps: str) -> list[str]:
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "llama-moe-handover.h").write_text(added_file("llama-moe-handover.h"))
            (Path(folder) / "t.cpp").write_text(PROGRAM % steps)
            subprocess.run([CXX, "-std=c++17", "-Wall", "-Wextra", "-Werror", "t.cpp", "-o", "t"], cwd=folder, check=True)
            return subprocess.run([f"{folder}/t"], capture_output=True, text=True, check=True).stdout.splitlines()

    def test_the_gate_opens_once_and_only_after_the_experts_are_in(self):
        self.assertEqual(self.says("h.close(nullptr, 3, nullptr, 16, 90); h.release(finish); h.release(finish);"), ["hold 90", "finish 3", "open with 7"])

    def test_without_a_closed_gate_nothing_happens(self):
        self.assertEqual(self.says("h.release(finish);"), [])

    def test_a_second_layer_takes_the_old_way_while_the_gate_is_closed(self):
        self.assertEqual(self.says('h.close(nullptr, 3, nullptr, 16, 1); puts(h.close(nullptr, 4, nullptr, 16, 1) ? "yes" : "no"); h.release(finish);'),
                         ["hold 1", "no", "finish 3", "open with 7"])

    def test_a_backend_that_refuses_or_has_no_gate_leaves_nothing_to_open(self):
        self.assertEqual(self.says('refuse = true; puts(h.close(nullptr, 3, nullptr, 16, 1) ? "yes" : "no"); h.release(finish);'), ["hold 1", "no"])
        self.assertEqual(self.says('h.hold = nullptr; puts(h.close(nullptr, 3, nullptr, 16, 1) ? "yes" : "no"); h.release(finish);'), ["no"])

    def test_something_that_releases_while_the_experts_come_in_does_not_start_over(self):
        self.assertEqual(self.says("h.close(nullptr, 3, nullptr, 16, 1); h.release([&](int32_t il, int32_t * map) { h.release(finish); finish(il, map); });"),
                         ["hold 1", "finish 3", "open with 7"])


if __name__ == "__main__":
    unittest.main()
