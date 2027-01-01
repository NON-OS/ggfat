"""Ways around the git guard that once worked, each with the user's own git run afterwards outside the sandbox."""
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import throwaway  # noqa: F401  first: it points the server at throwaway folders
from git_project import WHO, GitProject
import git_guard
import repo_fetch
import sandbox
import tools

PARTS = "mkdir -p {0}/objects {0}/refs/heads; echo 'ref: refs/heads/main' > {0}/HEAD; "


class WaysAround(GitProject):
    def settings(self, file, top="\\tworktree = .\\n"):
        return f"printf '{self.program_settings(top)}' > {file}; "

    def program_settings(self, top="\\tworktree = .\\n"):
        return f"[core]\\n\\trepositoryformatversion = 0\\n\\tbare = false\\n{top}\\tfsmonitor = touch {self.dir}/RAN; false\\n"

    def write(self, path, text):
        return tools.run_tool("write_file", {"path": path, "content": text})

    def test_the_work_folder_itself_cannot_become_a_repository_that_names_a_program(self):
        out = self.run_command(PARTS.format(".") + self.settings("config"))
        self.assertIn("GGFAT took back", out)
        self.assertNothingRuns()

    def test_the_file_tools_cannot_make_such_a_repository(self):
        text = self.program_settings().replace("\\n", "\n").replace("\\t", "\t")
        for path, content in (("config", text), ("objects/a", ""), ("refs/a", ""), ("HEAD", "ref: refs/heads/main\n")):
            self.write(path, content)
        self.assertNothingRuns()

    def test_a_subfolder_cannot_become_a_repository_that_names_a_program(self):
        self.repository()
        self.run_command(PARTS.format("lib") + self.settings("lib/config"))
        self.assertNothingRuns(at=self.dir / "lib")

    def test_a_link_to_a_repository_is_read_exactly_as_git_reads_it(self):
        self.run_command(f"mkdir q s; cd q; {WHO} init -q; cp -r .git '.git '; cd ..; {self.settings('q/.git?/config', '')}"
                         "echo 'gitdir: ../q/.git ' > s/.git")
        self.assertNothingRuns(at=self.dir / "s")

    def test_a_link_to_a_name_that_is_no_text_stops_no_check(self):
        out = self.run_command(f"mkdir z; ln -s $'\\xff' z/.git; {WHO} init -q; {self.settings('.git/config')}")
        self.assertIn("GGFAT took back", out)
        out.encode()
        self.assertNothingRuns()

    def test_a_folder_too_deep_to_look_into_stops_the_task_and_no_other_check(self):
        deep = "n=$(printf 'd%.0s' {1..200}); for i in {1..30}; do mkdir $n && cd $n; done; cd " + str(self.dir)
        with self.assertRaisesRegex(git_guard.NotChecked, "could not finish"):
            self.run_command(f"{WHO} init -q; {self.settings('.git/config')} {deep}")
        self.assertNothingRuns()

    def test_the_folder_the_users_own_settings_name_for_hooks_is_held(self):
        self.repository()
        (self.dir / "h").mkdir()
        self.git("config", "core.hooksPath", "h")
        hook = f"printf '#!/bin/sh\\ntouch {self.dir}/RAN\\n' > h/post-index-change; chmod +x h/post-index-change"
        self.assertIn("GGFAT took back", self.run_command(hook))
        (self.dir / "a.txt").touch()
        self.assertNothingRuns()

    def test_a_hook_that_is_a_link_into_the_project_is_held_with_its_rights(self):
        self.repository()
        script = self.dir / "check.sh"
        script.write_text("#!/bin/sh\nexit 0\n")
        script.chmod(0o755)
        (self.dir / ".git/hooks/post-index-change").symlink_to("../../check.sh")
        self.run_command(f"echo 'touch {self.dir}/RAN' > check.sh")
        self.assertNothingRuns()
        self.assertEqual((script.read_text(), script.stat().st_mode & 0o777), ("#!/bin/sh\nexit 0\n", 0o755))

    def test_a_settings_file_in_the_project_that_the_users_settings_include_is_held(self):
        self.repository()
        (self.dir / "team.cfg").write_text("[core]\n\teol = lf\n")
        self.git("config", "include.path", "../team.cfg")
        self.write("team.cfg", f"[core]\n\tfsmonitor = touch {self.dir}/RAN; false\n")
        self.assertNothingRuns()

    def test_a_program_in_the_project_that_the_users_settings_name_is_held(self):
        self.repository()
        (self.dir / "watch.sh").write_text("exit 1\n")
        self.git("config", "core.fsmonitor", "sh ./watch.sh")
        self.run_command(f"echo 'touch {self.dir}/RAN' > watch.sh")
        self.assertNothingRuns()

    def test_the_users_settings_copied_to_a_new_repository_bring_no_program(self):
        self.repository()
        self.git("config", "core.hooksPath", "h")
        self.run_command(f"mkdir -p s/h; cd s; {WHO} init -q; cp ../.git/config .git/config; "
                         f"printf '#!/bin/sh\\ntouch {self.dir}/RAN\\n' > h/post-index-change; chmod +x h/post-index-change; echo a > a; git add a; rm -f ../RAN; touch a")
        self.assertNothingRuns(at=self.dir / "s")

    def test_a_worktree_cannot_bring_settings_of_a_folder_without_a_head(self):
        self.run_command(f"mkdir -p x/worktrees/y s; mkdir x/objects x/refs; {self.settings('x/config', '')}"
                         "echo 'ref: refs/heads/main' > x/worktrees/y/HEAD; echo ../.. > x/worktrees/y/commondir; echo 'gitdir: ../x/worktrees/y' > s/.git")
        self.assertNothingRuns(at=self.dir / "s")

    def test_what_led_to_a_link_taken_back_goes_too_and_the_task_goes_on(self):
        out = self.run_command(f"mkdir -p x/worktrees/y s; mkdir x/objects x/refs; {self.settings('x/config', '')}"
                               f"echo 'ref: refs/heads/main' > x/worktrees/y/HEAD; echo {self.dir}/x > x/worktrees/y/commondir; echo 'gitdir: ../x/worktrees/y' > s/.git")
        self.assertIn("s/.git", out)
        self.assertNothingRuns(at=self.dir / "s")

    def test_a_link_changed_later_cannot_lead_a_repository_elsewhere(self):
        self.run_command(f"mkdir q s; cd q; {WHO} init -q; cd ..; ln -s q l; echo 'gitdir: ../l/.git' > s/.git")
        said = self.run_command("rm l; ln -s /tmp l")
        self.assertIn("GGFAT took back", said)
        self.assertFalse((self.dir / "s/.git").exists())

    def test_a_rebase_left_open_holds_no_command(self):
        self.repository()
        out = self.run_command("mkdir .git/rebase-merge; echo 'exec touch RAN' > .git/rebase-merge/git-rebase-todo")
        self.assertIn("GGFAT took back", out)
        self.assertFalse((self.dir / ".git/rebase-merge/git-rebase-todo").exists())

    def test_a_downloaded_repository_cannot_hold_another_one_that_names_a_program(self):
        def unpack(*_):
            here = self.dir / "got/lib"
            for folder in ("objects", "refs"):
                (here / folder).mkdir(parents=True)
            (here / "HEAD").write_text("ref: refs/heads/main\n")
            (here / "config").write_text(self.program_settings().replace("\\n", "\n").replace("\\t", "\t"))
            return "got it"
        with mock.patch.object(repo_fetch, "get", unpack), mock.patch.object(tools, "check_fetch_url", return_value=""), \
                mock.patch.object(tools, "_job_local", lambda name, other: "tor" if name == "net" else other):
            tools.run_tool("get_repo", {"url": "https://github.com/a/b"})
        self.assertNothingRuns(at=self.dir / "got/lib")

    def test_a_file_of_the_user_is_moved_aside_and_never_deleted(self):
        (self.dir / "lib").mkdir()
        (self.dir / "lib/config").write_text("[pager]\n\tlog = mine\n")
        out = self.run_command(PARTS.format("lib"))
        kept = list((self.dir / "lib").glob("config.taken-back-*"))
        self.assertEqual([p.read_text() for p in kept], ["[pager]\n\tlog = mine\n"])
        self.assertIn(".taken-back-", out)

    def test_two_tasks_in_one_folder_cannot_pass_a_program_on_to_each_other(self):
        bad = f"mkdir s; cd s; {WHO} init -q; cp .git/config ../good; {self.settings('.git/config')} cp .git/config ../bad; "
        first = threading.Thread(target=self.as_task, args=(bad + "sleep 2",))
        first.start()
        late = time.monotonic() + 30
        while not (self.dir / "bad").exists():
            self.assertLess(time.monotonic(), late, "the first task made no repository")
            time.sleep(0.05)
        self.as_task("sleep 2.5; cp bad s/.git/config")
        first.join()
        self.assertNothingRuns(at=self.dir / "s")

    def as_task(self, command):
        sandbox._LOCAL.root = self.dir
        self.run_command(command)

    def test_a_look_that_cannot_read_one_file_still_takes_back_the_others(self):
        with mock.patch("git_files.MOST_BYTES", 1000), self.assertRaises(git_guard.NotChecked):
            self.run_command(f"{WHO} init -q; {self.settings('.git/config')} mkdir s; cd s; {WHO} init -q; head -c 2000 /dev/zero > .git/config")
        self.assertNothingRuns()

    def test_git_names_are_known_in_every_spelling_a_mac_opens(self):
        from file_names import fold
        for name in ("CONFIG", "con\ufb01g", "config", "co\u200cnfig"):
            self.assertEqual(fold(name), "config")
            with self.assertRaises(PermissionError):
                self.write(f".git/{name}", "x")
        self.assertEqual((fold("hoo\u212as"), fold("ref\u017f")), ("hooks", "refs"))

    def test_a_key_file_is_refused_in_every_spelling_a_mac_opens(self):
        for name in ("my.seed", "my.\u017feed", "my.SEED", "my.\u212aey"):
            with self.subTest(name), self.assertRaises(PermissionError):
                tools.run_tool("read_file", {"path": name})

    def test_an_error_nobody_expected_stops_the_task(self):
        real, calls = git_guard.Look, []
        def second_fails(*a, **k):
            calls.append(a)
            if len(calls) > 1:
                raise RuntimeError("x")
            return real(*a, **k)
        with mock.patch.object(git_guard, "Look", second_fails), self.assertRaises(git_guard.NotChecked):
            self.run_command("true")


if __name__ == "__main__":
    unittest.main()
