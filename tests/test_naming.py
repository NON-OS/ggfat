"""A task's folder and title say what the task is about."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import throwaway  # noqa: F401  first: it points the server at throwaway folders
import naming


class Naming(unittest.TestCase):
    def test_folders(self):
        for task, want in (("You are a senior auditor. Review https://github.com/someone/kvault and find real bugs.", "kvault"),
                           ("look at https://github.com/someone/My.Tool.", "my-tool"), ("Build a tool called LogFox that reads logs", "logfox"),
                           ("Act as a teacher. Explain page tables", "explain-page-tables"), ("You are a senior Solana auditor", "solana-auditor"),
                           ("fix https://example.com/../../etc", "project"), ("../../etc/passwd", "etc-passwd"), ("", "project")):
            self.assertEqual(naming.folder(task), want, task)

    def test_titles(self):
        for task, want in (("You are a senior auditor.\nReview https://github.com/someone/kvault and find bugs. Be careful.", "Review someone/kvault and find bugs"),
                           ("Build a CLI", ""), ("You are a senior auditor", ""), ("Act as a teacher. Explain page tables", "Explain page tables")):
            self.assertEqual(naming.title(task), want, task)
        self.assertLessEqual(len(naming.title("You are X. " + "word " * 90)), naming.MAX_TITLE + 2)


if __name__ == "__main__":
    unittest.main()
