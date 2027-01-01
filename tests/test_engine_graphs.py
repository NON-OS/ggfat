"""The graphs the engine keeps for passes of a few tokens, compiled out of the patch: which one a pass gets and which one makes room."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_engine_passes import added_file

CXX = shutil.which("c++")
STAND_IN = '''#pragma once
#include <memory>
typedef std::unique_ptr<int> %s;
'''
PROGRAM = '''#include "llama-kept-graphs.h"
#include <cstdio>
int main() {
    llama_kept_graphs kept;
    int made = 0;
    auto get = [&](int type, uint32_t n_tokens, bool writes) {
        auto * k = kept.get(type, n_tokens, writes, [&](llama_kept_graphs::one & k) { k.res.reset(new int(++made)); }, [] { puts("wait"); });
        printf("%%d\\n", k != nullptr ? *k->res : 0);
    };
    %s
}
'''


@unittest.skipUnless(CXX, "needs a C++ compiler")
class KeptGraphs(unittest.TestCase):
    def says(self, steps: str, keep: str | None = "3") -> list[str]:
        """The number of the graph each pass got, 0 for the usual one, and "wait" where the GPU has to be done first."""
        environment = {k: v for k, v in os.environ.items() if k != "LLAMA_GRAPH_KEEP"} | ({"LLAMA_GRAPH_KEEP": keep} if keep else {})
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "llama-kept-graphs.h").write_text(added_file("llama-kept-graphs.h"))
            (Path(folder) / "ggml-cpp.h").write_text(STAND_IN % "ggml_backend_sched_ptr")
            (Path(folder) / "llama-graph.h").write_text(STAND_IN % "llm_graph_result_ptr")
            (Path(folder) / "t.cpp").write_text(PROGRAM % steps)
            subprocess.run([CXX, "-std=c++17", "-Wall", "-Wextra", "-Werror", "t.cpp", "-o", "t"], cwd=folder, check=True)
            return subprocess.run([f"{folder}/t"], capture_output=True, text=True, check=True, env=environment).stdout.split()

    def test_a_size_that_was_there_before_gets_its_graph_back(self):
        self.assertEqual(self.says("get(0, 3, true); get(0, 5, true); get(0, 3, true); get(0, 5, true);"), ["1", "2", "1", "2"])

    def test_a_graph_is_only_for_passes_of_its_kind_with_or_without_outputs(self):
        self.assertEqual(self.says("get(0, 3, true); get(3, 3, true); get(0, 3, false); get(0, 3, true);"), ["1", "2", "3", "1"])

    def test_the_one_not_used_for_longest_makes_room_after_the_gpu_is_done_with_it(self):
        self.assertEqual(self.says("get(0, 1, true); get(0, 2, true); get(0, 3, true); get(0, 1, true); get(0, 4, true); get(0, 1, true); get(0, 2, true);"),
                         ["1", "2", "3", "1", "wait", "4", "1", "wait", "5"])

    def test_a_prompt_and_an_engine_that_was_not_asked_use_the_usual_graph(self):
        self.assertEqual(self.says("get(0, 17, true); get(0, 16, true);"), ["0", "1"])
        self.assertEqual(self.says("get(0, 3, true);", keep=None), ["0"])


if __name__ == "__main__":
    unittest.main()
