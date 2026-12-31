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
