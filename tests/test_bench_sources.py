"""Tasks that start from a public package: only the archive they were made with is used, and their checks tell right work from wrong.
The tests with a real package need GGFAT_BENCH_SOURCES, the folder the archives were downloaded to: no test downloads anything."""
import hashlib
import io
import os
import shutil
import sys
import tarfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from project_folder import ProjectFolder, write  # first: it points the server at throwaway folders
import bench_agent
import bench_sources

REAL = os.environ.get("GGFAT_BENCH_SOURCES")
FOUND = ("h11/_headers.py:172", "h11/_connection.py:116", "h11/_receivebuffer.py:92", "h11/_writers.py:103")


def package(files):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz") as tar:
        for name, text in files.items():
            entry = tarfile.TarInfo(f"demo-1.0/{name}")
            entry.size = len(text)
            tar.addfile(entry, io.BytesIO(text.encode()))
    return data.getvalue()


class Sources(ProjectFolder):
    def setUp(self):
        super().setUp()
        self.data = package({"src/demo.py": "a = 1\n", "other.txt": "x"})
        self.source = {"url": "https://example.org/demo.tar.gz", "sha256": hashlib.sha256(self.data).hexdigest(), "keep": {"src/demo.py": "demo.py"}}
        patch = mock.patch.object(bench_sources, "KEPT", self.dir / "kept")
        patch.start()
        self.addCleanup(patch.stop)

    def unpack(self, data, **more):
        with mock.patch.object(bench_sources.TOR, "fetch", return_value=data) as fetch:
            bench_sources.unpack({**self.source, **more}, self.dir / "project")
        return fetch.call_count

    def test_only_what_the_task_names_is_used_and_it_is_downloaded_once(self):
        self.assertEqual([self.unpack(self.data, change=[["demo.py", "1", "2"]]), self.unpack(self.data)], [1, 0])
        self.assertEqual([p.name for p in (self.dir / "project").iterdir()], ["demo.py"])

    def test_another_archive_is_refused_and_not_kept(self):
        with self.assertRaisesRegex(ValueError, "not the file"):
            self.unpack(package({"src/demo.py": "evil"}))
        self.assertFalse((self.dir / "kept").exists())

    def test_a_change_that_does_not_fit_is_an_error(self):
        with self.assertRaisesRegex(ValueError, "0 times"):
            self.unpack(self.data, change=[["demo.py", "zzz", "2"]])


@unittest.skipUnless(REAL, "needs the downloaded packages")
class RealPackages(ProjectFolder):
    def check(self, name, files=None):
        task = bench_agent.TASKS / name
        bench_sources.start(task, self.dir)
        write(self.dir, files or {})
        return bench_agent.check(task, self.dir)

    def test_a_review_passes_with_real_faults_and_fails_with_guesses(self):
        review = "".join(f"- `{place}`: wrong\n" for place in FOUND)
        self.assertEqual(self.check("review_package", {"REVIEW.md": review}), "")
        self.assertIn("found 2 of 6", self.check("review_package", {"REVIEW.md": review.replace("_headers", "_util").replace("_writers", "_util")}))
        self.assertIn("at most", self.check("review_package", {"REVIEW.md": "".join(f"h11/_writers.py:{n} bad\n" for n in range(1, 40))}))

    def test_an_upgrade_passes_when_old_tokens_still_work(self):
        task = bench_agent.TASKS / "upgrade_package"
        bench_sources.start(task, self.dir)
        shutil.rmtree(self.dir / "vendor")
        (self.dir / "vendor_new").rename(self.dir / "vendor")
        self.assertTrue(bench_agent.check(task, self.dir))           # the old code with the new library
        shutil.copytree(Path(__file__).parent / "fixtures" / "package_answers" / task.name, self.dir, dirs_exist_ok=True)
        self.assertEqual(bench_agent.check(task, self.dir), "")

    def test_untouched_packages_do_not_pass(self):
        for task in sorted(bench_agent.TASKS.glob("*/source.json")):
            with self.subTest(task.parent.name):
                self.assertTrue(self.check(task.parent.name))


if __name__ == "__main__":
    unittest.main()
