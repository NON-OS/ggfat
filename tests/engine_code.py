"""The engine's own C++ for the differential tests: llama.cpp at the version of engine/build.sh, with engine/moe-fast-read.patch.

It comes from $LLAMA_SRC or from the folder engine/build.sh clones into. That folder is only read. Without one the tests
that need it are skipped and say so, because a test does not download anything.
"""

import os
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
REAL = REPO / "formal" / "real"
PATCH = REPO / "engine" / "moe-fast-read.patch"
FOLDERS = ["common", "include", "src", "ggml/include", "ggml/src", "tools/server", "vendor"]


def commit() -> str:
    return re.search(r"^COMMIT=([0-9a-f]{40})", (REPO / "engine" / "build.sh").read_text(), re.M)[1]


def patched_source(into: Path) -> Path:
    """The patched source files, written below `into`. Skips the test when there is no llama.cpp or no compiler."""
    home = os.environ.get("NONOS_LOCAL_HOME") or os.path.expanduser("~/local-ai")
    src = os.environ.get("LLAMA_SRC") or os.path.join(home, "src", "llama.cpp")
    if subprocess.run(["git", "-C", src, "cat-file", "-e", commit() + "^{commit}"], capture_output=True).returncode != 0:
        raise unittest.SkipTest(f"no llama.cpp {commit()[:9]} in {src}: run engine/build.sh or set LLAMA_SRC")
    if not shutil.which(os.environ.get("CXX", "c++")):
        raise unittest.SkipTest("no C++ compiler")
    out = into / "llama.cpp"
    out.mkdir()
    with subprocess.Popen(["git", "-C", src, "archive", commit(), *FOLDERS], stdout=subprocess.PIPE) as packed:
        subprocess.run(["tar", "-x", "-C", str(out)], stdin=packed.stdout, check=True)
    if packed.returncode != 0:
        raise RuntimeError("git archive failed in " + src)
    subprocess.run(["git", "init", "-q", "."], cwd=out, check=True)      # git apply takes its folder from the nearest repository
    subprocess.run(["git", "apply", str(PATCH)], cwd=out, check=True)
    return out


def function(path: Path, first_line: str) -> str:
    """A function or a struct of the engine, word for word, from its first line to the brace that closes it."""
    found = re.search("^" + re.escape(first_line) + r".*?^};?\n", path.read_text(), re.M | re.S)
    if not found:
        raise AssertionError(f"{path.name} has no '{first_line}' any more: the proof has to follow the code")
    return found[0]


def passage(path: Path, start: str, end: str) -> str:
    """A part of a longer function, word for word, from `start` up to and with the first `end` after it. `start` must be there once."""
    text = path.read_text()
    if text.count(start) != 1 or end not in text[text.index(start):]:
        raise AssertionError(f"{path.name} has no single '{start.strip()}' any more: the proof has to follow the code")
    at = text.index(start)
    return text[at:text.index(end, at) + len(end)]


def compile_program(source: Path, main: str, files: list, out: Path, flags=()) -> Path:
    """formal/real/<main> and the engine's <files>, compiled side by side and linked."""
    cxx = os.environ.get("CXX", "c++")
    inc = [f"-I{p}" for p in (REAL, out, *(source / d for d in ("common", "include", "src", "ggml/include", "ggml/src", "vendor")))]
    jobs = []
    for f in [REAL / main, *(source / f for f in files)]:
        obj = out / (Path(f).stem + ".o")
        language = ["-x", "c", "-std=gnu11"] if str(f).endswith(".c") else ["-std=c++17"]
        jobs.append((obj, subprocess.Popen([cxx, *language, "-O1", "-c", *flags, *inc, str(f), "-o", str(obj)],
                                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)))
    logs = [(job.communicate()[0], job.returncode) for _, job in jobs]
    for log, code in logs:
        if code != 0:
            raise AssertionError("the engine's code does not compile:\n" + log[-3000:])
    program = out / Path(main).stem
    link([cxx, *flags, *(str(o) for o, _ in jobs), "-pthread", "-o", str(program)], out)
    return program


def link(command: list, out: Path):
    """Links the program. A function of the engine that the program does not provide ends the test with its name when it is called."""
    if sys.platform == "darwin":
        subprocess.run([*command, "-Wl,-undefined,dynamic_lookup"], check=True)
        return
    first = subprocess.run([*command, "-Wl,--no-demangle"], capture_output=True, text=True, env={**os.environ, "LC_ALL": "C"})
    missing = sorted(set(re.findall(r"undefined reference to `([^']+)'", first.stderr)))
    if first.returncode != 0 and not missing:
        raise AssertionError("the engine's code does not link:\n" + first.stderr[-3000:])
    if missing:
        stubs = ["#include <stdio.h>", "#include <stdlib.h>"]
        stubs += [f'void missing_{i}(void) __asm__("{name}"); void missing_{i}(void) {{ fputs("not provided: {name}\\n", stderr); abort(); }}'
                  for i, name in enumerate(missing)]
        (out / "missing.c").write_text("\n".join(stubs) + "\n")
        subprocess.run([command[0], "-x", "c", "-c", str(out / "missing.c"), "-o", str(out / "missing.o")], check=True)
        subprocess.run([*command, str(out / "missing.o")], check=True)
