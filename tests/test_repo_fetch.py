"""A whole repository from the web in one step: what is unpacked, what is not, and that the agent is sent there."""
import io
import sys
import tarfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from project_folder import ProjectFolder, ScriptedAgent  # first: it points the server at throwaway folders
import repo_fetch
import tools
from sandbox import write_refusal

LINK = "https://github.com/someone/tool"


def packed(files, links=()):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        for name, text in files.items():
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(text), 0o755 if name.endswith(".sh") else 0o644
            tar.addfile(info, io.BytesIO(text.encode()))
        for name, to, kind in links:
            info = tarfile.TarInfo(name)
            info.type, info.linkname = kind, to
            tar.addfile(info)
    return out.getvalue()


class Links(unittest.TestCase):
    def test_every_way_to_name_a_repository(self):
        for url, want in ((LINK, ("github", "someone", "tool", "HEAD")), (LINK + ".git", ("github", "someone", "tool", "HEAD")),
                          (LINK + "/", ("github", "someone", "tool", "HEAD")), (LINK + "?tab=readme", ("github", "someone", "tool", "HEAD")),
                          (LINK + "/tree/v1.2/src", ("github", "someone", "tool", "v1.2")), (LINK + "/blob/main/a.rs#L3", ("github", "someone", "tool", "main")),
                          ("https://raw.githubusercontent.com/someone/tool/master/a/b.rs", ("github", "someone", "tool", "master")),
                          ("https://cdn.jsdelivr.net/gh/someone/tool@main/a.rs", ("github", "someone", "tool", "main")),
                          ("https://cdn.jsdelivr.net/gh/someone/tool/a.rs", ("github", "someone", "tool", "HEAD")),
                          ("https://gitlab.com/someone/tool/-/blob/dev/a.c", ("gitlab", "someone", "tool", "dev"))):
            self.assertEqual(repo_fetch.locate(url), want, url)
        for url in ("https://github.com/someone", "https://github.com/features/actions", "https://example.com/a/b", "https://github.com.evil.example/a/b",
                    "https://evil.example/https://github.com/a/b", "https://github.com/someone/..", "file:///etc/passwd", ""):
            self.assertIsNone(repo_fetch.locate(url), url)

    def test_what_counts_as_one_file(self):
        for url, want in ((LINK, False), (LINK + "/issues/3", False), (LINK + "/blob/main/a.rs", True),
                          ("https://raw.githubusercontent.com/someone/tool/master/a.rs", True), ("https://example.com/blob/a", False)):
            self.assertEqual(bool(repo_fetch.is_single_file(url)), want, url)


class Unpacking(ProjectFolder):
    def get(self, raw, url=LINK):
        return repo_fetch.get(url, self.dir, lambda address, route, over: raw, write_refusal)

    def test_the_files_arrive(self):
        told = self.get(packed({"tool-abc/README.md": "hello", "tool-abc/src/run.sh": "echo"}))
        self.assertIn("someone/tool (newest version) is in the work folder: 2 files", told)
        self.assertEqual((self.dir / "README.md").read_text(), "hello")
        self.assertTrue((self.dir / "src/run.sh").stat().st_mode & 0o100)
        self.assertEqual({p.name for p in self.dir.iterdir()}, {"README.md", "src"})

    def test_next_to_other_files_it_gets_a_folder(self):
        (self.dir / "mine.txt").write_text("mine")
        self.assertIn("is in tool/: 1 files", self.get(packed({"t/a": "1"})))
        self.assertEqual({p.name for p in self.dir.iterdir()}, {"mine.txt", "tool"})

    def test_nothing_gets_out_of_its_folder(self):
        bad = packed({"t/ok.txt": "ok", "t/../../out.txt": "no", "/t/abs.txt": "stays inside", "t/keys/a.pem": "no", "t/.git/hooks/post-checkout": "no",
                      "t/.git/config": "no"},
                     [("t/link", "/etc/passwd", tarfile.SYMTYPE), ("t/hard", "t/ok.txt", tarfile.LNKTYPE), ("t/pipe", "", tarfile.FIFOTYPE)])
        self.assertIn("left out", self.get(bad))
        there = {str(p.relative_to(self.dir)) for p in self.dir.rglob("*") if not p.is_dir()}
        self.assertLessEqual(there, {"ok.txt", "abs.txt", "t/abs.txt"})
        self.assertFalse((self.dir.parent / "out.txt").exists())

    def test_a_link_in_the_archive_is_not_written_through(self):
        out = io.BytesIO()
        with tarfile.open(fileobj=out, mode="w:gz") as tar:
            link = tarfile.TarInfo("t/dir")
            link.type, link.linkname = tarfile.SYMTYPE, str(self.dir.parent)
            tar.addfile(link)
            info = tarfile.TarInfo("t/dir/escaped.txt")
            info.size = 1
            tar.addfile(info, io.BytesIO(b"x"))
        self.get(out.getvalue())
        self.assertFalse((self.dir.parent / "escaped.txt").exists())

    def test_what_is_there_stays(self):
        (self.dir / "tool").mkdir()
        (self.dir / "tool/mine.txt").write_text("mine")
        self.assertIn("already in the work folder", self.get(packed({"t/mine.txt": "theirs"})))
        self.assertEqual((self.dir / "tool/mine.txt").read_text(), "mine")
        self.get(packed({"t/a": "1"}), LINK + "/tree/v1.2")
        self.assertTrue((self.dir / "tool-v1.2/a").is_file())

    def test_a_route_that_fails_is_left_for_a_new_one(self):
        raw, tried = packed({"t/a": "1" * 500}), []

        def fetch(address, route, over):
            tried.append(route)
            if route == 0:
                raise RuntimeError("curl: (28) Connection timed out")
            return raw[:60] if route == 1 else raw
        self.assertIn("1 files", repo_fetch.get(LINK, self.dir, fetch, write_refusal))
        self.assertEqual(tried, [0, 1, 2])

    def test_a_slow_route_goes_on_beside_a_new_one_and_ends_when_that_was_faster(self):
        raw, ended = packed({"t/a": "1"}), threading.Event()

        def fetch(address, route, over):
            if route:
                return raw
            over.wait(20)
            ended.set()
            raise RuntimeError("ended")
        with mock.patch.object(repo_fetch, "NEXT_ROUTE_SECONDS", 0.1):
            self.assertIn("1 files", repo_fetch.get(LINK, self.dir, fetch, write_refusal))
        self.assertTrue(ended.wait(5))

    def test_it_ends_when_no_route_works_or_the_job_is_stopped(self):
        tried = []

        def fetch(address, route, over):
            tried.append(route)
            raise RuntimeError("no way through")
        with self.assertRaisesRegex(ValueError, "no way through"):
            repo_fetch.get(LINK, self.dir, fetch, write_refusal)
        self.assertEqual(len(tried), repo_fetch.ROUTES)
        with self.assertRaises(ValueError):
            repo_fetch.get(LINK, self.dir, fetch, write_refusal, lambda: True)
        self.assertEqual(len(tried), repo_fetch.ROUTES)

    def test_all_or_nothing(self):
        whole = packed({f"t/{n}": "x" * 500 for n in range(50)})
        for raw, limit in ((b"404: Not Found", 99), (whole[:len(whole) // 2], 99), (whole, 10), (packed({}), 99)):
            with mock.patch.object(repo_fetch, "MAX_FILES", limit), self.assertRaises(ValueError):
                self.get(raw)
            self.assertEqual(list(self.dir.iterdir()), [])


class TheAgent(ScriptedAgent):
    def test_it_is_sent_to_the_whole_repository(self):
        raw = "https://raw.githubusercontent.com/someone/tool/master/src/{}.rs"

        def fetch(url, **kw):
            return packed({"t/src/a.rs": "fn main() {}\n"}) if "codeload" in url else b"fn main() {}"
        with mock.patch.object(tools.TOR, "fetch", side_effect=fetch) as fetched:
            job, _ = self.drive([*(("web_fetch", {"url": raw.format(n)}) for n in "abc"), ("get_repo", {"url": LINK}), ("read_file", {"path": "src/a.rs"}),
                                 "DONE: read it"], net="tor")
        told = [e["text"] for e in job["events"] if e["kind"] == "result"]
        self.assertIn("Call get_repo with its link", told[2])
        self.assertIn("is in the work folder: 1 files", told[3])
        self.assertIn("fn main", told[4])
        self.assertEqual(fetched.call_count, 3)
        self.assertTrue(job["tainted"])


if __name__ == "__main__":
    unittest.main()
