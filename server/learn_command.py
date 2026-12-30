"""`ggfat learn`: has a model read a project once, so that every later task in it starts from what it knows."""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import project_memory
from agent import AGENT
from backend import BACKEND
from config import MODELS
from sandbox import project_folder

BIG = "qwen38fn"


def main() -> None:
    parser = argparse.ArgumentParser(prog="ggfat learn", description=__doc__)
    parser.add_argument("folder", help="the project's folder")
    parser.add_argument("--model", default=BIG, choices=sorted(k for k, m in MODELS.items() if m["kind"] == "llama"))
    parser.add_argument("--forget", action="store_true", help="delete what was kept of this project")
    args = parser.parse_args()
    try:
        if args.forget:
            root = project_folder(args.folder).resolve()
            return print("forgotten" if project_memory.forget(root) else "nothing was kept of this project")
        start = time.time()
        files = AGENT.learn(args.folder, args.model, lambda line: print(f"  {line}", flush=True))
    except (OSError, ValueError, RuntimeError) as e:
        sys.exit(str(e))
    except KeyboardInterrupt:
        sys.exit("\nStopped. Nothing was kept.")
    finally:
        BACKEND.stop()
    if not files:
        sys.exit("Nothing was kept: the folder has no source files that fit, or the engine could not save what it read.")
    print(f"{args.model} knows {files} files, after {time.time() - start:.0f} s")


if __name__ == "__main__":
    main()
