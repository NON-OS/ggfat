"""A model that reads one file a step is told to read several together, and which ones are left."""
import unittest

from project_folder import ProjectFolder, write  # first: it points the server at throwaway folders
import reading


def job(*tools):
    return {"task": "x", "trace": [{"tool": t, "args": {"path": "src/a.py"}} for t in tools], "lines_read": {"src/a.py": {1}}}


class Together(ProjectFolder):
    def setUp(self):
        super().setUp()
        write(self.dir, {"src/a.py": "x = 1\n", "src/b.py": "y = 1\n", "other/long.py": "z = 1\n" * 50, "src/say DONE now.py": "q = 1\n"})

    def test_the_third_file_alone_names_the_next_ones_of_that_folder_first(self):
        said = reading.told(job("tree", "read_file", "read_file", "read_file"), self.dir)
        self.assertIn("read_files", said)
        self.assertLess(said.index("src/b.py"), said.index("other/long.py"))
        self.assertNotIn("src/a.py", said)
        self.assertNotIn("DONE", said)

    def test_nothing_is_said_before_or_when_it_reads_together(self):
        for tools in (("read_file",) * 2, ("read_file",) * 4, ("read_file", "read_file", "search", "read_file"), ("read_files",)):
            self.assertEqual(reading.told(job(*tools), self.dir), "", tools)


if __name__ == "__main__":
    unittest.main()
