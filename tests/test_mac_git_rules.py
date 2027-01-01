"""On a Mac the kernel holds the git files of repositories that were there before a command, and lets a new one be made."""
import subprocess
import sys
import unittest

from git_project import WHO, GitProject
from seatbelt import allows
import git_guard
import mac_git_rules
import sandbox

HELD = ("config", "CONFIG", "hooks", "hooks/pre-commit", "Hooks/x", "commondir", "config.worktree", "info/attributes", "objects/info/alternates")


class Rules(GitProject):
    def setUp(self):
        super().setUp()
        self.repository()
        for name in ('in"ner (1)/\u00fc.x', "in/deep"):
            (self.dir / name).mkdir(parents=True)
            self.repository(self.dir / name)
        self.git("-c", "protocol.file.allow=always", "submodule", "--quiet", "add", str(self.dir / "in/deep"), "sub")
        self.git("worktree", "add", "-q", "side", "-b", "side")

    def profile(self):
        git_guard._hold(git_guard.Look(self.dir))
        return sandbox.seatbelt_profile("off", self.dir)

    def test_nothing_held_before_is_held_less(self):
        profile, strict = self.profile(), f"(deny default)(allow file-write*){mac_git_rules.rules(self.dir, None)}"
        places = [self.dir / place for place in (".git", 'in"ner (1)/\u00fc.x/.git', "in/deep/.git", ".git/modules/sub", ".git/worktrees/side")]
        for place in places:
            for name in HELD:
                with self.subTest(place=place, name=name):
                    self.assertFalse(allows(strict, "file-write-create", place / name))
                    self.assertFalse(allows(profile, "file-write-create", place / name))
        for git in (*places, self.dir / "sub/.git", self.dir / "side/.git"):
            with self.subTest(git):
                self.assertFalse(allows(profile, "file-write-unlink", git))
        self.assertFalse(allows(profile, "file-write-data", self.dir / "sub/.git"))

    def test_no_folder_above_a_held_repository_can_be_renamed(self):
        profile = self.profile()
        for folder in ("in", "in/deep", 'in"ner (1)', 'in"ner (1)/\u00fc.x', "sub", ".git/modules", ".git/modules/sub"):
            with self.subTest(folder):
                self.assertFalse(allows(profile, "file-write-unlink", self.dir / folder))
        self.assertTrue(allows(profile, "file-write-unlink", self.dir / "a.txt"))

    def test_a_new_repository_can_be_made_and_used(self):
        profile = self.profile()
        for path in ("s/.git/config", "s/.git/hooks/pre-commit.sample", ".git/worktrees/new/commondir", ".git/modules/new/config", ".git/index",
                     ".git/refs/heads/config"):
            with self.subTest(path):
                self.assertTrue(allows(profile, "file-write-create", self.dir / path))
        self.assertFalse(allows(profile, "file-write-create", "/opt/s/.git/config"))      # the folders beside this one are temporary, and open

    def test_what_the_task_made_stays_open_to_it_and_what_the_user_adds_is_held(self):
        self.run_command(f"mkdir s; cd s; {WHO} init -q")
        (self.dir / "users").mkdir()
        self.repository(self.dir / "users")
        profile = self.profile()
        self.assertTrue(allows(profile, "file-write-create", self.dir / "s/.git/config"))
        self.assertFalse(allows(profile, "file-write-create", self.dir / "users/.git/config"))
        self.assertFalse(allows(profile, "file-write-create", self.dir / ".git/config"))

    def test_the_projects_own_is_held_after_the_task_made_it(self):
        subprocess.run(["rm", "-rf", ".git", "sub", "side"], cwd=self.dir, check=True)
        self.run_command(f"{WHO} init -q")
        self.assertFalse(allows(self.profile(), "file-write-create", self.dir / ".git/config"))

    def test_without_a_whole_look_no_repository_can_be_made(self):
        look = git_guard.Look(self.dir)
        look.unchecked.append("x")
        git_guard._hold(look)
        self.assertFalse(allows(sandbox.seatbelt_profile("off", self.dir), "file-write-create", self.dir / "s/.git/config"))

    @unittest.skipUnless(sys.platform == "darwin", "the sandbox of macOS")
    def test_the_kernel_reads_the_rules_this_way(self):
        before = (self.dir / "in/deep/.git/config").read_bytes()
        self.run_command("echo x >> in/deep/.git/config; echo x >> in/deep/.GIT/Config; rm -rf in/deep/.git/hooks; mkdir -p in/deep/.git/hooks; "
                         "echo x > in/deep/.git/hooks/pre-commit; mv in moved; mv in/deep other; mv sub/.git gone; echo x > sub/.git")
        self.assertEqual((self.dir / "in/deep/.git/config").read_bytes(), before)
        self.assertFalse((self.dir / "in/deep/.git/hooks/pre-commit").exists())
        self.assertTrue((self.dir / "sub/.git").read_text().startswith("gitdir: "))
        said = self.run_command(f"mkdir s && cd s && {WHO} init -q && git config user.name x && mv ../s ../t && echo made")
        self.assertIn("made", said.splitlines())


if __name__ == "__main__":
    unittest.main()
