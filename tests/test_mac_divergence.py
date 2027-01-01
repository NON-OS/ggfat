"""Places where a Mac answers differently from Linux, each held to answer as the Mac does, in the manner of
test_group_signal.py. Three have real sites in GGFAT and are pinned here: a name that a case-insensitive, unicode-folding
Mac disk opens as the same file (file_names.fold, on which the git-folder check and the sandbox path check rest); a
final path component that is a symlink, refused by O_NOFOLLOW whatever errno the kernel gives (Linux ELOOP 40, macOS
ELOOP 62); and a rename whose target is a folder, which must fail without losing the old data. Three more, os.kill,
waitpid and flock, have no site in GGFAT at all: it signals only through group_signal.killpg, waits only through
subprocess, and takes no file lock. A guard below keeps it that way, because each would need the same Mac care."""
import os
import re
import sys
import tempfile
import unicodedata
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import throwaway  # noqa: F401  first: it points the server at throwaway folders
import file_names
import project_files
import safe_write

SERVER = Path(__file__).resolve().parent.parent / "server"


class NamesAMacOpensAsOne(unittest.TestCase):
    """fold maps to one spelling every name a Mac disk opens as the same file; the git and sandbox checks depend on it."""

    def test_case_is_folded(self):
        self.assertEqual(file_names.fold("Config"), file_names.fold("config"))
        self.assertEqual(file_names.fold(".GIT"), file_names.fold(".git"))     # the git check must see .GIT as .git

    def test_the_two_unicode_spellings_of_an_accent_fold_together(self):
        precomposed = unicodedata.normalize("NFC", "café")      # e-acute as one code point
        decomposed = unicodedata.normalize("NFD", "café")       # e then a combining accent
        self.assertNotEqual(precomposed, decomposed)            # different bytes
        self.assertEqual(file_names.fold(precomposed), file_names.fold(decomposed))   # the same file on a Mac

    def test_an_invisible_code_point_is_dropped(self):
        self.assertEqual(file_names.fold("na\u200cme"), file_names.fold("name"))      # a Mac disk skips the zero-width mark


class ASymlinkIsRefused(unittest.TestCase):
    """O_NOFOLLOW refuses a symlinked final component. The errno differs (Linux 40, macOS 62); the code catches OSError
    broadly, so the refusal must hold whatever the number."""

    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        (self.base / "real.txt").write_text("secret")
        os.symlink(self.base / "real.txt", self.base / "link.txt")

    def test_reading_through_a_link_is_refused(self):
        with self.assertRaises(OSError):
            project_files.read_text(self.base, self.base / "link.txt")

    def test_writing_through_a_link_is_refused_and_the_target_is_untouched(self):
        with self.assertRaises(OSError):
            project_files.write_text(self.base, self.base / "link.txt", "changed")
        self.assertEqual((self.base / "real.txt").read_text(), "secret")      # the link's target was not written


class ARenameOntoAFolder(unittest.TestCase):
    """safe_write.write onto a name that is a folder must fail without losing the old data (the kernel gives EISDIR on
    both, but the point is the write is all-or-nothing and leaves no half state)."""

    def test_it_fails_and_keeps_the_folder_and_leaves_no_leftover(self):
        root = Path(tempfile.mkdtemp())
        target = root / "name"
        target.mkdir()
        (target / "inside").write_text("keep me")
        with self.assertRaises(OSError):
            safe_write.write(target, "new data")
        self.assertTrue(target.is_dir())                         # the folder is still a folder
        self.assertEqual((target / "inside").read_text(), "keep me")
        self.assertEqual([p.name for p in root.iterdir()], ["name"])   # the .tmp part was cleaned up


class NoSyscallThatWouldNeedTheSameMacCare(unittest.TestCase):
    def test_ggfat_does_not_call_os_kill_waitpid_or_flock(self):
        patterns = {"os.kill": r"\bos\.kill\(", "waitpid": r"\bwaitpid\(", "flock": r"\bflock\(", "lockf": r"\blockf\("}
        for name, pattern in patterns.items():
            hits = [f.name for f in SERVER.glob("*.py") if re.search(pattern, f.read_text())]
            self.assertEqual(hits, [], f"{name} needs the same Mac handling as group_signal; found in {hits}")


if __name__ == "__main__":
    unittest.main()
