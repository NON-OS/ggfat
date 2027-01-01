"""The Linux jail for agent commands, built with bubblewrap: the counterpart of the macOS profile in sandbox.py.

It is a little stricter than the macOS one. Your home folder is not there at all, except for toolchains the
commands need to run; the work folder is the only place that can be written; there is no network, not even
loopback; and the sockets under /run (Docker, D-Bus, agents) are hidden, because a Unix socket would be a way out.
If bubblewrap is missing or refuses to start, commands do not run. There is no fallback without the jail."""
from __future__ import annotations

import os
import shutil
from pathlib import Path

# read-only inside the jail when they exist: compilers and language runtimes people install in their home
TOOLCHAINS = (".cargo/bin", ".rustup", ".local/bin", ".local/lib", ".local/share/uv", ".pyenv", ".nvm", ".volta",
              ".bun/bin", ".elan", ".sdkman/candidates", "go/bin", ".deno/bin")
GIT_PROGRAMS = ("hooks", "config", "config.worktree", "commondir")      # what git runs, or where it reads the names of programs


def bwrap_argv(folder: Path, cmd: list[str], hidden: list[Path], home: Path, workspace: Path, *,
               history: Path | None = None, cache: Path | None = None) -> list[str]:
    """cmd wrapped so that it can write only `folder` and see none of `hidden`. `history` is the undo history, which only
    GGFAT's own git may write, and `cache` what the compilers of this job keep."""
    bw = shutil.which("bwrap")
    if not bw:
        raise PermissionError("agent commands need bubblewrap on Linux: install the package named bubblewrap")
    folder, home = Path(os.path.realpath(folder)), Path(os.path.realpath(home))
    a = [bw, "--unshare-all", "--die-with-parent", "--new-session", "--cap-drop", "ALL",
         "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc",
         "--tmpfs", "/tmp", "--tmpfs", "/run", "--tmpfs", str(home)]
    if Path("/var/tmp").is_dir():
        a += ["--tmpfs", "/var/tmp"]
    for t in TOOLCHAINS:
        p = home / t
        if p.exists():
            a += ["--ro-bind", os.path.realpath(p), str(p)]
    a += ["--tmpfs", str(workspace)]               # HOME of the commands: empty and gone afterwards
    for p in hidden:
        r = Path(os.path.realpath(p))
        if home in r.parents or not r.exists():
            continue                                # already gone with the home folder
        a += ["--tmpfs", str(r)] if r.is_dir() else ["--ro-bind", "/dev/null", str(r)]
    # the work folder last: it may sit inside something hidden above. Then the empty stand-ins turn read-only, so a
    # write to the home folder fails instead of seeming to work and vanishing
    if history:
        a += ["--bind", os.path.realpath(history), os.path.realpath(history)]
    if cache:
        a += ["--bind", str(cache), str(cache)]
    a += ["--bind", str(folder), str(folder)]
    git = folder / ".git"
    if git.is_dir() and not git.is_symlink():
        a += ["--bind", str(git), str(git)]     # a mount cannot be renamed, so nobody swaps the whole .git for another
    elif git.is_file() and not git.is_symlink():
        a += ["--ro-bind", str(git), str(git)]  # it says where the repository is
    for name in GIT_PROGRAMS:                   # git runs what these name, later and outside the jail
        p = git / name
        if p.exists() and not p.is_symlink():
            a += ["--ro-bind", str(p), str(p)]
    a += ["--remount-ro", str(home), "--remount-ro", "/run"]
    return [*a, "--chdir", str(folder), "--", *cmd]
