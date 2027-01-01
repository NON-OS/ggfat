"""A download is written only inside its folder: server/repo_fetch.py against formal/NonosFormal/Repo.lean.

The real `unpack` gets archives with names that try to get out, with the real rule for what the agent may write. Afterwards
the whole tree around the work folder is looked at.
"""

import io
import os
import random
import shutil
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import project_folder  # noqa: F401  first: it points the server at throwaway folders
import repo_fetch
import sandbox
from lean_model import verdicts

PIECES = ["..", "..", ".", "", "a", "src", "x y", "é", "...", "..a", ".git", ".GIT", "hooks", "config", "Hooks", "HEAD", "id.pem", "X.KEY", "a.seed", ".ssh", ".SSH",
          "a\\..\\b", "c\\d", "\\..", ".out", ".out", "tool"]


def packed(*names):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        for n, name in enumerate(names):
            info = tarfile.TarInfo(name)
            info.size = 5
            tar.addfile(info, io.BytesIO(b"file%d" % n))
    return out.getvalue()


def hexed(text):
    return text.encode().hex() or "-"


class Unpacking(unittest.TestCase):
    def setUp(self):
        self.around = Path(os.path.realpath(tempfile.mkdtemp(prefix="ggfat-around-")))
        self.addCleanup(shutil.rmtree, self.around, ignore_errors=True)
        self.base = self.around / "work"
        (self.around / "elsewhere").mkdir()
        self.base.mkdir()
        (self.base / ".out").symlink_to(self.around / "elsewhere")
        self.secret = str(self.base / ".ssh").lower()
        rule = mock.patch.object(sandbox, "_protected_dirs", lambda: [self.secret])
        rule.start()
        self.addCleanup(rule.stop)

    def files(self):
        """Every file in the tree around the work folder, with what is in it."""
        return {os.path.join(at, f): Path(at, f).read_text() for at, _, files in os.walk(self.around) for f in files}

    def cleared(self):
        for entry in self.base.iterdir():
            if entry.name != ".out":
                shutil.rmtree(entry) if entry.is_dir() else entry.unlink()

    def test_a_file_lands_where_the_model_says_or_is_left_out(self):
        rng = random.Random(20270109)
        cases, real = [], []
        for _ in range(1500):
            name = rng.choice(["", "tool", "tool-1.2"])
            member = rng.choice(["", "", "", "/", "//", "///"]) + "/".join(rng.choices(PIECES, k=rng.randint(1, 5)))
            try:
                files, _, left_out = repo_fetch.unpack(packed("t/fine", member), self.base, name, sandbox.write_refusal)
            except FileExistsError:             # it is called t/fine or a folder of that name too: then nothing is unpacked
                self.assertEqual(self.files(), {})
                continue
            there = self.files()
            self.assertEqual(there.pop(str(self.base / name / "fine")), "file0")
            self.assertEqual(len(there), files - 1, member)
            real.append(next(iter(there), "left out" if left_out else "nothing"))
            asked = "/".join([p for p in (name, *[p for p in ("/" if member.startswith("/") else "", *member.split("/")) if p not in ("", ".")][1:]) if p])
            cases.append(" ".join(["W", hexed("/"), hexed(self.secret), "-", hexed(str(self.base)), hexed(name), hexed(member),
                                   hexed(os.path.realpath(self.base / asked))]))
            self.cleared()
        for case, got, lean in zip(cases, real, verdicts(cases), strict=True):
            self.assertEqual(got, lean, [bytes.fromhex(f).decode() for f in case.split()[1:] if f != "-"])
        self.assertGreater(real.count("left out"), 200)
        self.assertGreater(len([r for r in real if r.startswith("/")]), 200)

    def test_the_folder_of_a_repository_is_one_folder_in_the_work_folder(self):
        (self.base / "mine.txt").write_text("mine")
        for link in ("o/..", "o/.", "o/...", "o/a/tree/../../x", "o/a/tree/..", "o/a/tree/%2e%2e", "o/a%2f..%2fb", "o/.out", "o/.ssh", "o/.git", "o/k.pem", "../a", "o/-rf"):
            for again in range(2):              # the second time its folder is there
                try:
                    repo_fetch.get(f"https://github.com/{link}", self.base, lambda *a: packed("t/x/f"), sandbox.write_refusal)
                except (ValueError, PermissionError):
                    continue
                new = {Path(f).relative_to(self.base) for f in self.files()} - {Path("mine.txt")}
                self.assertEqual([len(f.parts) for f in new], [3] * len(new), (link, again))
                self.assertEqual(list((self.around / "elsewhere").iterdir()), [], link)


if __name__ == "__main__":
    unittest.main()
