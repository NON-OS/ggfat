"""A throwaway project folder with the user's own git, for the tests of the git guard."""
import os
import subprocess

from project_folder import ProjectFolder, write
import sandbox
import tools

ENV = {"PATH": os.environ["PATH"], "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"}
WHO = "git -c init.defaultBranch=main -c user.name=t -c user.email=t@localhost"


class GitProject(ProjectFolder):
    def setUp(self):
        super().setUp()
        sandbox._LOCAL.root = self.dir
        self.addCleanup(lambda: [sandbox._LOCAL.__dict__.pop(k, None) for k in ("root", "held", "made", "git")])

    def git(self, *words, at=None):
        return subprocess.run([*WHO.split(), *words], cwd=at or self.dir, env=ENV, capture_output=True, text=True, check=True).stdout

    def repository(self, at=None):
        at = at or self.dir
        write(at, {"a.txt": "one"})
        self.git("init", "-q", at=at)
        self.git("add", "a.txt", at=at)
        self.git("commit", "-qm", "one", at=at)

    def run_command(self, command):
        return tools.run_tool("run", {"command": command})

    def assertNothingRuns(self, at=None):
        subprocess.run([*WHO.split(), "status", "--short"], cwd=at or self.dir, env=ENV, capture_output=True)   # it may find no repository
        self.assertFalse((self.dir / "RAN").exists(), "git ran the agent's program outside the sandbox")
