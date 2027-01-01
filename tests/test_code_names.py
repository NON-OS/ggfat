"""Names a file uses that its project does not have are found when the file is written, and quick tests run by themselves."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from project_folder import ProjectFolder, ScriptedAgent, write  # first: it points the server at throwaway folders
import code_names

CLI = "import argparse\n\ndef main(argv=None):\n    return 0\n"


class Names(ProjectFolder):
    def note(self, name, **files):
        write(self.dir, {k.replace("__SLASH__", "/") + ".py": v for k, v in files.items()})
        return code_names.note(self.dir, self.dir / name)

    def project(self, test, cli=CLI):
        write(self.dir, {"tool/__init__.py": "", "tool/cli.py": cli, "tests/test_cli.py": test})
        return code_names.note(self.dir, self.dir / "tests/test_cli.py")

    def test_a_helper_the_test_calls_and_nobody_wrote(self):
        for test in ("from tool import cli\ncli._run([])\n", "import tool.cli as c\nc._run([])\n", "from tool.cli import main, _run\n"):
            told = self.project(test)
            self.assertIn("_run, and tool/cli.py has no _run", told, test)
            self.assertNotIn("main", told)

    def test_the_other_way_round_too(self):
        self.project("from tool import cli\ncli.main([])\n")
        write(self.dir, {"tool/cli.py": CLI.replace("main", "start")})
        self.assertIn("tests/test_cli.py:2 uses main", code_names.note(self.dir, self.dir / "tool/cli.py"))

    def test_relative_imports(self):
        write(self.dir, {"tool/__init__.py": "from .core import go\n", "tool/core.py": "def went(): pass\n"})
        self.assertIn("tool/core.py has no go", code_names.note(self.dir, self.dir / "tool/__init__.py"))

    def test_silent_when_it_is_there_or_cannot_be_known(self):
        use = "from tool import cli\ncli._run([])\n"
        for cli in ("def _run(a): pass\n", "try:\n    from x import _run\nexcept ImportError:\n    _run = None\n", "from x import *\n",
                    "def __getattr__(name): return 1\n", "globals()['_run'] = 1\n", "def f():\n    global _run\n    _run = 1\n",
                    "with open('x') as _run: pass\n", "def broken(:\n", "_run: int = 1\n", "a, (_run, b) = 1, (2, 3)\n",
                    "try:\n    pass\nexcept OSError:\n    def _run(): pass\n"):
            self.assertEqual(self.project(use, cli), "", cli)
        for test in ("from tool import cli\ncli.x = 1\ncli.x\n", "from tool import cli\ndef f(cli): return cli.x\n", "import tool\ntool.cli\n",
                     "import json\njson.nothing\n", "import missing\nmissing.x\n", "from tool import cli\ncli.__name__\n", "from . import nothing\n",
                     "from ....... import far\n", "from tool.cli import *\n"):
            self.assertEqual(self.project(test), "", test)

    def test_a_project_one_folder_down_and_a_name_that_is_there_twice(self):
        write(self.dir, {"app/tool/__init__.py": "", "app/tool/cli.py": CLI, "app/tests/test_cli.py": "from tool import cli\ncli._run([])\n"})
        self.assertIn("app/tool/cli.py has no _run", code_names.note(self.dir, self.dir / "app/tests/test_cli.py"))
        write(self.dir, {"tool/__init__.py": "", "tool/cli.py": "def _run(a): pass\n"})
        self.assertEqual(code_names.note(self.dir, self.dir / "app/tests/test_cli.py"), "")

    def test_a_link_out_of_the_project_is_not_followed(self):
        outside = self.dir.parent / (self.dir.name + "-outside.py")
        outside.write_text("secret_name = 1\n")
        self.addCleanup(outside.unlink)
        (self.dir / "helper.py").symlink_to(outside)
        write(self.dir, {"a.py": "import helper\nhelper.x\n"})
        self.assertEqual(code_names.note(self.dir, self.dir / "a.py"), "")


class AfterAnEdit(ScriptedAgent):
    def results(self, job):
        return [e["text"] for e in job["events"] if e["kind"] == "result"]

    def test_the_tests_run_with_the_edit(self):
        write(self.dir, {"calc.py": self.BAD})
        job, seen = self.drive([("write_file", {"path": "tests/test_calc.py", "content": self.TEST}),
                                ("edit_file", {"path": "calc.py", "old": "a - b", "new": "a + b"}), "DONE: fixed"])
        first, second = self.results(job)[:2]
        self.assertIn("they fail", first)
        self.assertIn("AssertionError", first)
        self.assertIn("they pass", second)
        self.assertIn("they pass", str(seen[2][-1]["content"]))

    def test_a_missing_name_is_told_instead_of_a_long_failure(self):
        write(self.dir, {"calc.py": self.GOOD, "tests/test_calc.py": self.TEST})
        job, _ = self.drive([("write_file", {"path": "tests/test_more.py", "content": "import calc\ncalc.sub(1, 2)\n"})])
        self.assertIn("calc.py has no sub", self.results(job)[0])
        self.assertNotIn("ran the project's tests", self.results(job)[0])

    def test_nothing_runs_without_a_click_in_manual_mode(self):
        write(self.dir, {"calc.py": self.BAD, "tests/test_calc.py": self.TEST})
        job, _ = self.drive([("edit_file", {"path": "calc.py", "old": "a - b", "new": "a + b"})], auto=False)
        self.assertNotIn("ran the project's tests", self.results(job)[0])

    def test_the_same_failure_is_not_shown_twice(self):
        write(self.dir, {"calc.py": self.BAD, "tests/test_calc.py": self.TEST})
        job, _ = self.drive([("write_file", {"path": f"m{n}.py", "content": f"x = {n}\n"}) for n in (1, 2)])
        self.assertIn("they fail", self.results(job)[0])
        self.assertIn("the same failures as before", self.results(job)[1])

    def test_a_project_one_folder_down_is_tested_too(self):
        write(self.dir, {"calc/calc.py": self.BAD})
        job, _ = self.drive([("write_file", {"path": "calc/tests/test_calc.py", "content": self.TEST}),
                             ("edit_file", {"path": "calc/calc.py", "old": "a - b", "new": "a + b"}), "DONE: fixed", "DONE: fixed"])
        self.assertIn("they fail", self.results(job)[0])
        self.assertIn("they pass", self.results(job)[1])
        self.assertEqual([e["verdict"] for e in job["events"] if e["kind"] == "gate"], ["pass"])

    LONG = "".join(f"def f{n}():\n    return {n}\n" for n in range(12))

    def test_the_tests_are_asked_for_right_after_the_first_file(self):
        # on 31 December it changed one file for 15 minutes first, and five of those edits changed nothing
        same = ("edit_file", {"path": "calc.py", "old": "return 3", "new": "return 3"})
        job, _ = self.drive([("write_file", {"path": "calc.py", "content": self.LONG}), same,
                             ("write_file", {"path": "tests/test_calc.py", "content": "import unittest, calc\nclass T(unittest.TestCase):\n    def test_a(self): self.assertEqual(calc.f1(), 1)\n"}),
                             same, "DONE: ok"], task="Build calc with tests")
        told = self.results(job)
        self.assertEqual(["Write the tests for calc.py now" in text for text in told[:4]], [True, True, False, False])
        self.assertIn("nothing changed", told[1])
        self.assertIn("they pass", told[2])

    def test_a_long_edit_that_changed_nothing_is_cut_off_the_second_time(self):
        # on 31 December the 180B wrote the same 2,545 characters as old and new, twice, for 391 seconds
        write(self.dir, {"calc.py": self.LONG * 2})
        same = ["edit_file", {"path": "calc.py", "old": self.LONG * 2, "new": self.LONG * 2, "all": True}]
        real = ["edit_file", {"path": "calc.py", "old": self.LONG * 2, "new": "x = 1\n", "all": True}]
        job, seen = self.drive([same, same, real, "DONE: ok"])
        told = self.results(job)
        self.assertIn("nothing changed", told[0])
        self.assertIn("GGFAT stopped your last reply", seen[2][-1]["content"])
        self.assertIn("edited calc.py", told[1])

    def test_no_tests_are_asked_for_that_the_task_does_not_want(self):
        for task, code in (("Build calc", self.LONG), ("Build calc with tests", "x = 1\n")):
            job, _ = self.drive([("write_file", {"path": "calc.py", "content": code}), "DONE: ok"], task=task)
            self.assertNotIn("Write the tests for", self.results(job)[0])

    def test_changes_that_bring_nothing_are_stopped(self):
        # on 31 December the 180B rewrote one wrong test for 25 minutes
        write(self.dir, {"calc.py": self.GOOD})
        wrong = [("write_file", {"path": "tests/test_calc.py", "content": self.TEST.replace("4)", f"{n})")}) for n in range(5, 13)]
        job, _ = self.drive([*wrong, ("write_file", {"path": "tests/test_calc.py", "content": self.TEST})])
        told = self.results(job)
        self.assertEqual([n for n, text in enumerate(told) if "Stop editing for a moment" in text], [3])
        self.assertEqual([n for n, text in enumerate(told) if "delete that test" in text], [6])
        self.assertIn("test_add", told[3].split("Failing:")[1])
        self.assertIn("they pass", told[8])

    def test_fewer_failures_each_time_is_no_standstill(self):
        body = "import unittest, calc\nclass T(unittest.TestCase):\n" + "".join(f"    def test_{n}(self): self.assertIn({n}, calc.HAS)\n" for n in range(6))
        write(self.dir, {"calc.py": "HAS = []\n", "tests/test_calc.py": body})
        job, _ = self.drive([("write_file", {"path": "calc.py", "content": f"HAS = {list(range(n))}\n"}) for n in range(1, 6)])
        self.assertFalse(any("Stop editing" in text for text in self.results(job)))

    def test_tests_that_passed_are_not_run_for_ever(self):
        write(self.dir, {"calc.py": self.GOOD, "tests/test_calc.py": self.TEST})
        check = "python3 -m unittest discover -s tests"
        job, _ = self.drive([("run", {"command": check}), ("run", {"command": check + " 2>&1"}), ("run", {"command": "echo x >> notes.txt"}),
                             ("run", {"command": check + " -v"}), ("run", {"command": "cd /; true"}), ("run", {"command": check + " -v 2>&1"})])
        self.assertEqual(["already passed" in text for text in self.results(job)], [False, True, False, False, False, True])

    def test_a_run_without_tests_proves_nothing(self):
        (self.dir / "tests").mkdir()
        job, _ = self.drive([("run", {"command": "python3 -m unittest discover -s tests"})])
        self.assertIn("no test ran", self.results(job)[0])

    def test_an_empty_folder_starts_with_the_python_version(self):
        _, seen = self.drive(["DONE: hello"])
        self.assertRegex(str(seen[0][1]["content"]), r"python3 here is 3\.\d+")


if __name__ == "__main__":
    unittest.main()
