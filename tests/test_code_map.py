"""The code map: finds definitions, ranks files, keeps to its room and to its folder."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from project_folder import ProjectFolder, write  # first: it points the server at throwaway folders
import code_index
import codemap


class CodeMap(ProjectFolder):
    def test_definitions_in_many_languages(self):
        for suffix, text, names in (
                (".py", "class A:\n    def go(self): pass\nasync def b(): pass\n", ["A", "go", "b"]),
                (".rs", "pub struct S;\nimpl S {\n    pub(crate) unsafe fn go() {}\n}\nmacro_rules! m { () => {} }\n", ["S", "go", "m"]),
                (".go", "func (s *S) Go() {}\ntype S struct {}\n", ["Go", "S"]),
                (".ts", "export const f = async (x) => 1\ninterface I {}\nexport default class C {}\n", ["f", "I", "C"]),
                (".c", "struct s {\n};\nstatic int go(int a)\n{\n  return other(a);\n}\n", ["s", "go"]),
                (".lean", "theorem a_b : True := trivial\n", ["a_b"])):
            self.assertEqual([d.name for d in code_index.definitions(suffix, text)], names, suffix)

    def test_a_broken_python_file_still_has_an_outline(self):
        self.assertEqual([d.name for d in code_index.definitions(".py", "def ok():\n  x = (\ndef two(): pass\n")], ["ok", "two"])

    def test_map_ranks_what_others_use_and_what_the_task_names(self):
        files = {f"m{i}.py": f"from core import connect\ndef leaf{i}(): return connect()\n" for i in range(30)}
        write(self.dir, {**files, "core.py": "def connect(): pass\n", "billing.py": "def invoice_total(): pass\n"})
        first = codemap.project_map(self.dir, "fix a bug", 600).splitlines()
        self.assertEqual(first[1], "core.py")
        self.assertEqual(codemap.project_map(self.dir, "invoice_total is wrong", 600).splitlines()[1], "billing.py")

    def test_a_task_in_plain_words_finds_the_file(self):
        noise = {f"net/m{i}.py": f"from core import connect\ndef leaf{i}(): return connect()\n" for i in range(60)}
        write(self.dir, {**noise, "core.py": "def connect(): pass\n", "access/tokens.py": "def revoke_token(token): pass\n",
                         "sched/runQueue.py": "class RunQueue:\n    def pick_next(self): pass\n"})
        for task, file in (("A token still works after it was revoked", "access/tokens.py"),
                           ("the running queues pick the wrong thread", "sched/runQueue.py")):
            self.assertEqual(codemap.project_map(self.dir, task, 900).splitlines()[1], file, task)
            self.assertEqual(codemap.find_symbol(self.dir, task).splitlines()[1], file, task)
        self.assertIn("no such name", codemap.find_symbol(self.dir, "revoked"))
        self.assertIn("access/tokens.py", codemap.find_symbol(self.dir, "revoked"))
        self.assertIn("nothing in the source files fits", codemap.find_symbol(self.dir, "zebra crossing"))

    def test_map_keeps_to_its_room(self):
        write(self.dir, {f"f{i}.py": f"def function_number_{i}(a, b, c): pass\n" * 5 for i in range(200)})
        text = codemap.project_map(self.dir, "x", 2000)
        self.assertLess(len(text), 2100)
        self.assertIn("more files not shown", text)

    def test_find_symbol_separates_definition_from_uses(self):
        write(self.dir, {"a.py": "def area(w, h):\n    return w * h\n", "b.py": "from a import area\nprint(area(1, 2))\n"})
        out = codemap.find_symbol(self.dir, "a.area()")
        self.assertIn("DEFINED (1)\na.py:1:", out)
        self.assertIn("USED (2 times in 1 files)", out)

    def test_links_out_of_the_folder_are_not_read(self):
        outside = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, outside, True)
        write(outside, {"secret.py": "def outside_secret(): pass\n"})
        (self.dir / "link.py").symlink_to(outside / "secret.py")
        (self.dir / "linkdir").symlink_to(outside)
        self.assertEqual(code_index.index(self.dir), {})

    def test_an_edit_is_seen(self):
        write(self.dir, {"a.py": "def one(): pass\n"})
        code_index.index(self.dir)
        write(self.dir, {"a.py": "def one(): pass\ndef two(): pass\n"})
        self.assertIn("two", codemap.outline(self.dir, self.dir / "a.py"))


if __name__ == "__main__":
    unittest.main()
