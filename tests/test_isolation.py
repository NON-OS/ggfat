"""What a project's files, a model's reply or another program's page can make GGFAT do: nothing outside its fences."""
import http.client
import http.server
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from project_folder import ProjectFolder, ScriptedAgent, write  # first: it points the server at throwaway folders
import code_index
import gate
import loopback
import nonos_local as nl
import project_files
import sandbox
import tools
from backend import BACKEND, CLOSED_TO_WEB_PAGES
from checkpoints import Checkpoints
from safety import FetchRefused, plain_host
from tor import TOR

GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@localhost", "-c", "commit.gpgsign=false"]


class WorkFolder(ProjectFolder):
    def setUp(self):
        super().setUp()
        sandbox._LOCAL.root = self.dir
        self.addCleanup(lambda: sandbox._LOCAL.__dict__.pop("root", None))

    def repository(self, path):
        subprocess.run(["git", "init", "-q", str(path)], check=True)
        return path / ".git"


class Undo(WorkFolder):
    def test_a_repository_in_the_folder_cannot_run_programs_outside_the_sandbox(self):
        outside = Path(tempfile.mkdtemp(dir=Path.home())) / "ran"
        self.addCleanup(outside.parent.rmdir)
        self.addCleanup(outside.unlink, True)
        inner = self.repository(self.dir / "sub")
        subprocess.run([*GIT, "-C", str(self.dir / "sub"), "commit", "-q", "--allow-empty", "-m", "x"], check=True)
        history = Checkpoints(self.dir)
        history.snap("one")
        with (inner / "config").open("a") as config:
            config.write(f'[core]\n\tfsmonitor = "touch {outside}; false"\n')
        history.snap("two")
        history.snap("three")
        self.assertFalse(outside.exists())

    def test_undo_brings_files_back(self):
        write(self.dir, {"a.txt": "one"})
        history = Checkpoints(self.dir)
        before = history.snap("before")
        write(self.dir, {"a.txt": "two", "b.txt": "new"})
        history.restore(before)
        self.assertEqual((self.dir / "a.txt").read_text(), "one")
        self.assertFalse((self.dir / "b.txt").exists())

    def test_undo_covers_the_repositories_in_the_folder(self):
        for name, commits in (("with one", 1), ("without, *", 0)):
            with self.subTest(name):
                sub = self.dir / name / "deep"
                self.repository(sub)
                write(sub, {"a.txt": "one", ".gitignore": "*.log\n", "x.log": "1"})
                if commits:
                    subprocess.run([*GIT, "-C", str(sub), "add", "a.txt"], check=True)
                    subprocess.run([*GIT, "-C", str(sub), "commit", "-qm", "x"], check=True)
                history = Checkpoints(self.dir)
                before = history.snap("before")
                write(sub, {"a.txt": "two", "b.txt": "new", "x.log": "2"})
                history.snap("after")
                self.assertIn("deep/a.txt", history.diff(before))
                self.assertNotIn(".ggfat-opens", history.git("ls-tree", "-r", "--name-only", before))
                self.assertNotIn(".log", history.git("ls-files"))
                history.restore(before)
                self.assertEqual(((sub / "a.txt").read_text(), (sub / "b.txt").exists(), (sub / "x.log").read_text()), ("one", False, "2"))
                self.assertTrue((sub / ".git" / "HEAD").exists())

    def test_going_back_to_a_copy_that_only_noted_a_repository_deletes_nothing_in_it(self):
        sub = self.dir / "sub"
        self.repository(sub)
        write(sub, {"a.txt": "one"})
        subprocess.run([*GIT, "-C", str(sub), "add", "a.txt"], check=True)
        subprocess.run([*GIT, "-C", str(sub), "commit", "-qm", "x"], check=True)
        history = Checkpoints(self.dir)
        with mock.patch.object(Checkpoints, "_open_repositories"):
            old = history.snap("as GGFAT 0.6 kept it")
        self.assertIn("160000", history.git("ls-tree", old))
        history.restore(old)
        self.assertEqual((sub / "a.txt").read_text(), "one")
        write(sub, {"a.txt": "two"})
        history.restore(history.snap("now"))
        self.assertEqual((sub / "a.txt").read_text(), "two")

    def test_a_folder_with_odd_things_in_it_can_still_be_undone(self):
        write(self.dir, {"a.txt": "one", ".gitignore": ".env\n", ".env": "KEY=old"})
        self.repository(self.dir / "sub")                    # a repository without a commit: git refuses to add it
        history = Checkpoints(self.dir)
        (history.git_dir / "index.lock").touch()             # left by a git that was killed
        before = history.snap("before", self.dir / ".env")
        write(self.dir, {"a.txt": "two", ".env": "KEY=new"})
        history.restore(before)
        self.assertEqual(((self.dir / "a.txt").read_text(), (self.dir / ".env").read_text()), ("one", "KEY=old"))

    def test_a_command_cannot_see_the_undo_history(self):
        history = Checkpoints(self.dir)
        self.assertNotIn("exit 0", tools.run_tool("run", {"command": f"ls {history.git_dir}/HEAD"}))


class Files(WorkFolder):
    def test_the_projects_git_hooks_and_settings_cannot_be_written(self):
        git = self.repository(self.dir)
        (git / "hooks").mkdir(exist_ok=True)
        before = (git / "config").read_text()
        tools.run_tool("run", {"command": "echo x > .git/hooks/post-commit; echo '[a]' >> .git/config"})
        self.assertFalse((git / "hooks" / "post-commit").exists())
        self.assertEqual((git / "config").read_text(), before)
        for path in (".git/hooks/pre-commit", ".git/config", ".GIT/config", ".git"):
            with self.subTest(path), self.assertRaises(PermissionError):
                tools.run_tool("write_file", {"path": path, "content": "x"})

    def test_the_git_folder_cannot_be_swapped_for_another(self):
        config = self.repository(self.dir) / "config"
        before = config.read_text()
        tools.run_tool("run", {"command": "mv .git .g2 && cp -r .g2 .git; echo '[core]' >> .git/config; true"})
        self.assertEqual(config.read_text(), before)

    def test_git_itself_still_works_for_the_agent(self):
        self.repository(self.dir)
        out = tools.run_tool("run", {"command": f"echo x > a; git add a; {' '.join(GIT)} commit -qm t; git log --oneline"})
        self.assertIn("exit 0", out)

    def test_a_link_put_in_place_after_the_check_is_refused(self):
        other = Path(tempfile.mkdtemp())
        self.addCleanup(other.rmdir)
        (self.dir / "sub").symlink_to(other)
        with self.assertRaises(OSError):
            project_files.write_text(self.dir, self.dir / "sub" / "x.txt", "x")
        self.assertEqual(list(other.iterdir()), [])

    def test_a_pipe_neither_blocks_reading_nor_the_index(self):
        os.mkfifo(self.dir / "p.py")
        with self.assertRaises(PermissionError):
            tools.run_tool("read_file", {"path": "p.py"})
        self.assertEqual(code_index.index(self.dir), {})

    def test_search_leaves_key_files_out(self):
        write(self.dir, {"server.KEY": "needle", "wallet.seed": "needle", "a.txt": "needle"})
        found = tools.run_tool("search", {"pattern": "needle"})
        self.assertIn("a.txt", found)
        self.assertNotIn("KEY", found)
        self.assertNotIn("seed", found)

    def test_nothing_a_command_started_stays_behind(self):
        tools.run_tool("run", {"command": "(sleep 2; echo late > late.txt) >/dev/null 2>&1 &"})
        time.sleep(2.5)
        self.assertFalse((self.dir / "late.txt").exists())

    def test_a_command_that_hangs_shows_what_it_printed_and_counts_as_failed(self):
        out = tools.run_tool("run", {"command": "echo test_seven; sleep 30", "timeout": 1})
        self.assertIn("test_seven", out)
        self.assertEqual(gate.outcome(out), "fail")
        self.assertNotIn("bwrap", out)

    def test_a_command_that_prints_without_end_is_ended(self):
        with mock.patch.object(tools, "MAX_OUTPUT", 3 << 20):
            out = tools.run_tool("run", {"command": "yes"})
        self.assertIn("printed more than 3 MB", out)
        self.assertLess(len(out), 21000)

    def test_stop_ends_a_running_command(self):
        stop = threading.Event()
        sandbox._LOCAL.stop = stop
        self.addCleanup(lambda: sandbox._LOCAL.__dict__.pop("stop", None))
        threading.Timer(0.5, stop.set).start()
        begun = time.monotonic()
        self.assertIn("stopped by the user", tools.run_tool("run", {"command": "sleep 30"}))
        self.assertLess(time.monotonic() - begun, 5)


class Jobs(ScriptedAgent):
    def test_a_follow_up_to_a_task_that_read_outside_text_asks_again(self):
        job, _ = self.drive(["DONE: ok"])
        job.update(tainted=True, taint_reason="read a web page")
        with mock.patch.object(nl.AGENT, "_run"):
            following = nl.AGENT.get(nl.AGENT.start("go on", "driver", auto=True, follow=job["id"]))
        self.addCleanup(nl.AGENT.jobs.pop, following["id"], None)
        self.assertTrue(following["tainted"])

    def test_a_tool_that_does_not_exist_is_never_shown(self):
        job, seen = self.drive([("<img src=x>", {}), "DONE: ok"])
        self.assertFalse(any(e["kind"] == "tool" for e in job["events"]))
        self.assertIn("no such tool", str(seen[1][-1]["content"]))

    def test_a_folder_that_cannot_be_saved_ends_the_job_with_a_reason(self):
        with mock.patch.object(Checkpoints, "snap", side_effect=RuntimeError("no history")):
            job, _ = self.drive([])
        self.assertTrue(job["done"])
        self.assertIn("no history", next(e["text"] for e in job["events"] if e["kind"] == "error"))


class Pages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), nl.Handler)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def get(self, path, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        self.addCleanup(c.close)
        c.request("GET", path, headers=headers)
        return c.getresponse()

    def test_only_the_dashboards_own_page_is_answered(self):
        own = f"http://127.0.0.1:{self.port}"
        self.assertEqual(self.get("/api/project/current", Origin=own).status, 200)
        for other in ("http://localhost:3000", "http://127.0.0.1:1", "https://127.0.0.1", "null"):
            self.assertEqual(self.get("/api/project/current", Origin=other).status, 403, other)

    def test_a_request_that_makes_no_sense_gets_an_answer(self):
        def asked(text):
            with socket.create_connection(("127.0.0.1", self.port), timeout=5) as sock:
                sock.sendall(text.replace("HOST", f"Host: 127.0.0.1:{self.port}").encode())
                answer = b""
                while part := sock.recv(4096):
                    answer += part
                return answer.decode().split(" ")[1]
        for length in ("99999999999999", "-5", "many"):
            with self.subTest(length):
                self.assertEqual(asked(f"POST /api/unload HTTP/1.0\r\nHOST\r\nContent-Length: {length}\r\n\r\n{{}}"), "400")
        self.assertEqual(asked("GET /a\0b HTTP/1.0\r\nHOST\r\n\r\n"), "404")

    def test_no_page_can_frame_it(self):
        for path in ("/", "/api/project/current"):
            self.assertEqual(self.get(path).getheader("x-frame-options"), "DENY")
        self.assertIn("frame-ancestors 'none'", self.get("/").getheader("content-security-policy"))


class Network(unittest.TestCase):
    def test_a_prompt_never_goes_through_a_proxy(self):
        class Model(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()

            def log_message(self, *args):
                pass
        server = http.server.HTTPServer(("127.0.0.1", 0), Model)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.handle_request, daemon=True).start()
        with mock.patch.dict(os.environ, {"http_proxy": "http://127.0.0.1:9", "no_proxy": ""}), \
                loopback.open_local(f"http://127.0.0.1:{server.server_address[1]}/", 5) as answer:
            self.assertEqual(answer.status, 200)

    def test_a_host_is_checked_in_the_form_it_is_fetched(self):
        for url in ("http://x.\u24dbocalhost:8099/", "http://x.loc%61lhost/", "http://stra\u00dfe.de/"):
            with self.subTest(url), self.assertRaises(FetchRefused):
                TOR.fetch(url, via_tor=False)
        self.assertEqual(plain_host("https://b\u00fccher.example:8/a?b=1"), "https://xn--bcher-kva.example:8/a?b=1")

    def test_tor_is_used_whatever_the_environment_excludes(self):
        with mock.patch.object(TOR, "running", return_value=True), mock.patch("tor.subprocess.run") as run:
            run.return_value = mock.Mock(returncode=0, stdout=b"200 ", stderr=b"")
            TOR.fetch("https://example.com/", via_tor=True)
        command = run.call_args[0][0]
        self.assertEqual(command[:2], ["curl", "-q"])
        self.assertEqual(command[command.index("--noproxy") + 1], "")

    def test_the_model_process_is_closed_to_web_pages(self):
        started = mock.Mock(pid=1, poll=mock.Mock(return_value=1), returncode=1)
        spec = {"m": {"kind": "llama", "path": "x"}}
        with mock.patch.dict("backend.MODELS", spec), mock.patch.object(BACKEND, "command", return_value=["x"]), \
                mock.patch("backend.other_model_servers", return_value=[]), mock.patch.object(BACKEND, "_port_busy", return_value=False), \
                mock.patch("backend.orphan.note"), mock.patch("backend.subprocess.Popen", return_value=started) as popen, self.assertRaises(RuntimeError):
            nl.HOME.mkdir(parents=True, exist_ok=True)
            BACKEND.ensure("m")
        BACKEND.proc, BACKEND.state = None, "idle"
        self.assertLessEqual(CLOSED_TO_WEB_PAGES.items(), popen.call_args[1]["env"].items())


if __name__ == "__main__":
    unittest.main()
