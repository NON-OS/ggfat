"""How often the project map shows the agent a file it will have to change.

The questions come from the project's own history: the first line of a commit is the task, the source files it changed
are the answer. The map is built from the files as they are now, so words added by the change itself can help a little.

    python3 bench/code_map.py ~/code/some-project [--tasks 100]"""
import argparse
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import code_index
import codemap
from code_languages import KNOWN

ROOM = 9830                   # characters, what a job with 32K tokens of context gives the map
MOST_FILES = 10               # a commit that changes more is no single task
MIN_WORDS = 4


def tasks(repo: Path, wanted: int) -> list[tuple[str, list[str]]]:
    log = subprocess.run(["git", "-C", str(repo), "log", "--no-merges", "-n", str(wanted * 20), "--format=%x01%s", "--name-only"],
                         capture_output=True, text=True, check=True).stdout
    found = []
    for commit in log.split("\x01")[1:]:
        task, *names = commit.split("\n")
        files = [n for n in names if n and Path(n).suffix in KNOWN and (repo / n).is_file()]
        if 1 <= len(files) <= MOST_FILES and len(task.split()) >= MIN_WORDS:
            found.append((task, files))
    return found[:: max(1, len(found) // wanted)][:wanted]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("repo", type=Path)
    parser.add_argument("--tasks", type=int, default=100)
    args = parser.parse_args()
    repo = args.repo.expanduser().resolve()
    start = time.time()
    total = len(code_index.index(repo))
    read, asked = time.time() - start, tasks(repo, args.tasks)
    if not asked:
        raise SystemExit("no usable commits: the project needs a git history")
    shown = first = 0
    start = time.time()
    for task, files in asked:
        paths = [line for line in codemap.project_map(repo, task, ROOM).split("\n")[1:] if line and line[0] not in " ["]
        shown += any(f in paths for f in files)
        first += any(f in paths[:5] for f in files)
    n = len(asked)
    print(f"{total} source files, read in {read:.1f} s, then {(time.time() - start) / n:.1f} s for a map")
    print(f"{n} tasks: a file to change is in the map for {shown / n:.0%}, among its first five for {first / n:.0%}")


if __name__ == "__main__":
    main()
