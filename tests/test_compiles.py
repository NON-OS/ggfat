"""A project in a compiled language is compiled after an edit when its tests cannot say whether the code is right."""
import shutil
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from project_folder import ProjectFolder, ScriptedAgent, write  # first: it points the server at throwaway folders
import agent_checks
import gate

GO_MOD = "module calc\n\ngo 1.21\n"


class Commands(ProjectFolder):
    def test_each_kind(self):
        for files, want in (({"Cargo.toml": "x"}, "cargo check"), ({"go.mod": "x"}, "go build"), ({"tsconfig.json": "{}"}, "tsc"), ({"Makefile": "all:\n"}, "make")):
            write(self.dir, files)
            self.assertIn(want, gate.build_command(self.dir))
            for name in files:
                (self.dir / name).unlink()
        self.assertIsNone(gate.build_command(self.dir))
        write(self.dir, {"core/go.mod": GO_MOD})
        self.assertIn("cd ./core && { go build", gate.build_command(self.dir))

    def test_a_build_without_tests_is_not_a_pass(self):
        for said, want in (("exit 0\n?   \tcalc\t[no test files]\n", "none"), ("exit 0\nok  \tcalc\t0.1s\n?   \tcalc/x\t[no test files]\n", "pass"),
                           ("exit 0\nrunning 0 tests\n\ntest result: ok. 0 passed; 0 failed\n", "none"),
                           ("exit 0\ntest result: ok. 3 passed; 0 failed\ntest result: ok. 0 passed; 0 failed\n", "pass")):
            self.assertEqual(gate.outcome(said), want, said)

    def test_what_is_not_the_codes_fault(self):
        for said in ("exit 127\nsh: cargo: not found", "exit 124\n", "exit 101\nerror: no matching package named `serde` found\nAs a reminder, you're using offline mode",
                     "exit 1\ngo: example.com/x: dial tcp: lookup proxy.golang.org: no such host"):
            self.assertTrue(gate.cannot_build(said), said)
        self.assertFalse(gate.cannot_build("exit 101\nerror[E0308]: mismatched types"))


@unittest.skipUnless(shutil.which("go"), "needs go")
class AfterAnEdit(ScriptedAgent):
    def test_an_error_is_shown_with_the_edit(self):
        write(self.dir, {"go.mod": GO_MOD})
        job, _ = self.drive([("write_file", {"path": "main.go", "content": "package main\n\nfunc main() { missing() }\n"}),
                             ("write_file", {"path": "main.go", "content": "package main\n\nfunc main() {}\n"}), "DONE: ok"])
        told = [e["text"] for e in job["events"] if e["kind"] == "result"]
        self.assertIn("undefined: missing", told[0])
        self.assertIn("no errors", told[1])
        self.assertNotIn("they pass", told[1])

    def test_slow_tests_still_get_the_code_compiled(self):
        write(self.dir, {"go.mod": GO_MOD, "main_test.go": "package main\n\nimport (\n\t\"testing\"\n\t\"time\"\n)\n\nfunc TestA(t *testing.T) { time.Sleep(3 * time.Second) }\n"})
        with mock.patch.object(agent_checks, "QUICK_SECONDS", 2):
            job, _ = self.drive([("write_file", {"path": "main.go", "content": "package main\n\nfunc main() {}\n"}),
                                 ("write_file", {"path": "main.go", "content": "package main\n\nfunc main() { missing() }\n"}), "DONE: ok"])
        told = [e["text"] for e in job["events"] if e["kind"] == "result"]
        self.assertIn("does not compile", told[1])
        self.assertIn("undefined: missing", told[1])

    def told_after(self, output):
        """What the model reads after it wrote main.go, when every check of GGFAT's own ends like this."""
        real = agent_checks.run_tool
        with mock.patch.object(agent_checks, "run_tool", lambda name, args: output(args["command"]) or real(name, args)):
            job, _ = self.drive([("write_file", {"path": "main.go", "content": "package main\n\nfunc main() {}\n"}), "DONE: ok"])
        return next(e["text"] for e in job["events"] if e["kind"] == "result")

    def test_a_test_run_that_was_cut_off_is_told_as_that(self):
        write(self.dir, {"go.mod": GO_MOD, "main_test.go": "package main\n"})
        told = self.told_after(lambda command: f"{gate.TIMED_OUT}\n" if " test" in command else "exit 0\n")
        self.assertIn("before they were done", told)
        self.assertNotIn("fail", told)
        self.assertIn("no errors", told)

    def test_a_compile_that_was_cut_off_is_no_error_in_the_code(self):
        write(self.dir, {"go.mod": GO_MOD})
        told = self.told_after(lambda command: f"{gate.TIMED_OUT}\n")
        self.assertIn("before it was done", told)
        self.assertNotIn("does not compile", told)


if __name__ == "__main__":
    unittest.main()
