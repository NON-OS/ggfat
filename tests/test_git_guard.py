"""Whatever the agent does to git folders, the user's own git runs none of its programs."""
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import throwaway  # noqa: F401  first: it points the server at throwaway folders
from git_project import WHO, GitProject
import git_guard
import sandbox
import tools

INNER = f"mkdir s && cd s && {WHO} init -q && echo x > x && {WHO} add x && {WHO} commit -qm x && cd .. && git add s"


class GitGuard(GitProject):
    def settings_that_start_a_program(self, file):
        return f"printf '[core]\\n\\trepositoryformatversion = 0\\n\\tfsmonitor = touch {self.dir}/RAN; false\\n' > {file}"

    def test_the_repository_cannot_be_led_to_other_settings(self):
        self.repository()
        self.run_command(f"cp -r .git evil; {self.settings_that_start_a_program('evil/config')}; echo ../evil > .git/commondir")
        self.assertNothingRuns()
        for name in ("commondir", "config.worktree"):
            with self.subTest(name), self.assertRaises(PermissionError):
                tools.run_tool("write_file", {"path": f".git/{name}", "content": "../evil\n"})

    def test_settings_of_one_worktree_cannot_be_added(self):
        self.repository()
        self.git("config", "extensions.worktreeConfig", "true")
        self.run_command(self.settings_that_start_a_program(".git/config.worktree"))
        self.assertNothingRuns()

    def test_a_nested_repository_cannot_name_a_program(self):
        self.repository()
        out = self.run_command(f"{INNER}; {self.settings_that_start_a_program('s/.git/config')}")
        self.assertNothingRuns()
        self.assertIn("GGFAT took back", out)

    def test_a_nested_repository_cannot_hold_an_address_that_is_a_command(self):
        self.repository()
        for key in ("remote.o.url", "submodule.o.url", "branch.main.remote"):
            out = self.run_command(f"rm -rf s; {INNER}; git -C s config {key} 'ext::sh -c ./x'")
            self.assertIn("GGFAT took back", out, key)
            self.assertNotIn("ext::", "".join(f.read_text() for f in (self.dir / "s").rglob("config")), key)

    def test_a_nested_repository_may_have_an_ordinary_remote(self):
        self.repository()
        for url in ("https://example.org/x.git", "git@example.org:x/y.git", "ssh://git@[::1]/x", "../other"):
            out = self.run_command(f"rm -rf s; {INNER}; git -C s remote add o '{url}'; git -C s config branch.main.remote o")
            self.assertNotIn("GGFAT took back", out, url)
            self.assertIn(url, (self.dir / "s/.git/config").read_text())

    def test_a_nested_repository_cannot_live_in_a_folder_of_another_name(self):
        self.repository()
        self.run_command(f"{INNER}; mv s/.git g; {self.settings_that_start_a_program('g/config')}; echo 'gitdir: ../g' > s/.git")
        self.assertNothingRuns()
        self.run_command("mv g s/.git")
        self.assertNothingRuns()

    def test_a_new_repository_cannot_name_a_program(self):
        self.run_command(f"{WHO} init -q; {self.settings_that_start_a_program('.git/config')}")
        self.assertNothingRuns()

    def test_settings_cannot_be_changed_later_through_a_second_name(self):
        for how in ("ln", "ln -s"):
            with self.subTest(how):
                shutil.rmtree(self.dir / ".git", ignore_errors=True)
                self.run_command(f"rm -rf c; {WHO} init -q; mv .git/config c; {how} $PWD/c .git/config")
                tools.run_tool("write_file", {"path": "c", "content": f"[core]\n\tfsmonitor = touch {self.dir}/RAN; false\n"})
                self.assertNothingRuns()

    def test_a_worktree_keeps_its_place(self):
        main = self.dir / "main"
        main.mkdir()
        self.repository(main)
        self.git("worktree", "add", "-q", str(self.dir / "side"), at=main)
        sandbox._LOCAL.root = self.dir / "side"
        said = (self.dir / "side/.git").read_text()
        self.run_command("echo 'gitdir: elsewhere' > .git; rm -f .git; true")
        self.assertEqual((self.dir / "side/.git").read_text(), said)

    def test_a_hook_cannot_be_added_to_a_repository_without_hooks(self):
        self.repository()
        subprocess.run(["rm", "-rf", str(self.dir / ".git/hooks")], check=True)
        self.run_command("mkdir -p .git/hooks; echo x > .git/hooks/pre-commit")
        self.assertFalse((self.dir / ".git/hooks").exists())

    def test_taking_rights_away_hides_nothing(self):
        self.repository()
        self.run_command(f"{INNER}; {self.settings_that_start_a_program('s/.git/config')}; chmod 000 s/.git/config; chmod 311 s/.git; chmod 311 s")
        self.assertTrue((self.dir / "s/.git").stat().st_mode & 0o400)
        self.assertFalse((self.dir / "s/.git/config").exists())
        self.assertNothingRuns()

    def test_ordinary_work_with_git_is_left_alone(self):
        self.repository()
        before = {p: p.read_bytes() for p in (self.dir / ".git").glob("*") if p.is_file() and p.name != "index"}
        out = self.run_command(f"echo b > b.txt; git add b.txt; {WHO} stash -q; {WHO} stash pop -q; git log --oneline; {INNER}")
        out += self.run_command("cd s && git remote add origin https://example.org/x.git && git checkout -q -b topic")
        self.assertNotIn("GGFAT took back", out)
        self.assertEqual(before, {p: p.read_bytes() for p in before})
        self.assertEqual({p.name for p in (self.dir / ".git").glob("co*")} - {"config", "COMMIT_EDITMSG"}, set())
        self.assertIn("example.org", self.git("remote", "-v", at=self.dir / "s"))

    def test_ordinary_work_with_worktrees_submodules_and_a_rebase_is_left_alone(self):
        self.repository()
        self.git("branch", "topic")
        out = self.run_command(f"{WHO} worktree add -q side topic; cd side; git status; echo b > b; git add b; {WHO} commit -qm b; git log --oneline; git diff HEAD~1")
        out += self.run_command(f"echo c > c; git add c; {WHO} commit -qm c; cd side; {WHO} rebase main 2>&1; git log --format=%s")
        self.assertIn("c\n", out)
        out += self.run_command(f"mkdir lib; cd lib; {WHO} init -q; echo x > x; git add x; {WHO} commit -qm x; cd ..; "
                                f"{WHO} -c protocol.file.allow=always submodule add -q ./lib sub 2>&1; cd sub && git status && git log --oneline")
        self.assertIn(".gitmodules", self.git("status", "--short"))
        self.assertIn("nothing to commit", out)
        out += self.run_command("git init -q --bare store.git; git push -q $PWD/store.git main; git -C store.git log --oneline")
        self.assertNotIn("GGFAT took back", out)
        self.git("status", at=self.dir / "side")
        self.git("status", at=self.dir / "sub")

    def test_work_goes_on_in_a_worktree_and_in_a_submodule_of_the_user(self):
        main = self.dir / "main"
        main.mkdir()
        self.repository(main)
        self.git("worktree", "add", "-q", str(self.dir / "side"), at=main)
        self.git("-c", "protocol.file.allow=always", "submodule", "--quiet", "add", str(main), "sub", at=self.dir / "side")
        for place in ("side", "side/sub"):
            sandbox._LOCAL.root = self.dir / place
            out = self.run_command("echo two > a.txt; git --version")
            self.assertIn("exit 0", out)
            self.assertNotIn("GGFAT took back", out)
            self.assertIn("a.txt", self.git("status", "--short", at=self.dir / place))

    def test_the_users_own_settings_of_a_nested_repository_stay(self):
        inner = self.dir / "inner"
        inner.mkdir()
        self.repository(inner)
        self.git("config", "filter.big.clean", "big clean %f", at=inner)
        self.assertNotIn("GGFAT took back", self.run_command("echo two > inner/a.txt; mv inner moved"))
        at = "inner" if sys.platform == "darwin" else "moved"           # the sandbox of a Mac holds it in its place
        self.assertIn("big clean", (self.dir / at / ".git/config").read_text())

    def test_the_mac_profile_names_git_files_in_any_letter_case(self):
        self.repository()
        rule = next(line for line in sandbox.seatbelt_profile("off", self.dir).splitlines() if "[gG]" in line and "unlink" not in line)
        pattern = rule.split('#"')[1].split('"')[0].replace("\\\\", "\\")
        for path in ("/x/.git/hooks/pre-commit", "/x/.git/Hooks/pre-commit", "/x/.GIT/CONFIG", "/x/.git/commonDir", "/x/.git/modules/a/config"):
            with self.subTest(path):
                self.assertRegex(path, pattern)
        self.assertNotRegex("/x/.git/objects/ab/cdef", pattern)

    @unittest.skipUnless(sys.platform.startswith("linux"), "only the Linux jail needs them")
    def test_a_stand_in_left_by_a_killed_run_is_removed_and_a_file_of_the_user_is_not(self):
        self.repository()
        git = self.dir / ".git"
        shutil.rmtree(git / "hooks")
        was = sorted(p.name for p in git.iterdir())
        made = git_guard._stand_ins(self.dir)
        git_guard.git_turns.begin(git_guard.Look(self.dir), made)
        self.assertEqual({"commondir", "config.worktree", "hooks"}, {p.name for p in made})
        (git / "config.worktree").write_text("[core]\n\teol = lf\n")
        git_guard.clear_stand_ins(self.dir)
        self.assertEqual(sorted(p.name for p in git.iterdir()), sorted([*was, "config.worktree"]))


if __name__ == "__main__":
    unittest.main()
