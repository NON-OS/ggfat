import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def store(*args, typed=None):
    return subprocess.run([sys.executable, "-m", "store", str(file), *args], capture_output=True, text=True, encoding="utf-8", input=typed)


def refused(result, code):
    assert result.returncode == code and not result.stdout and len(result.stderr.strip().splitlines()) == 1, result


with tempfile.TemporaryDirectory() as folder:
    file = Path(folder) / "log"
    for key, value in (("b", "2"), ("a/1", "first\nsecond"), ("città", "東京"), ("b", "3")):
        assert store("set", key, value).returncode == 0, store("set", key, value)
    assert store("get", "b").stdout == "3\n"
    assert store("get", "a/1").stdout == "first\nsecond\n"
    assert store("list").stdout == "a/1\nb\ncittà\n", store("list")
    assert store("list", "a").stdout == "a/1\n"
    refused(store("get", "nope"), 1)
    refused(store("del", "nope"), 1)
    store("set", "short", "x", "--ttl", "1")
    assert store("get", "short").stdout == "x\n"
    time.sleep(1.1)
    refused(store("get", "short"), 1)
    assert "short" not in store("list").stdout
    assert store("del", "b").returncode == 0
    refused(store("get", "b"), 1)

    lines = file.read_text(encoding="utf-8").splitlines()
    assert all(isinstance(json.loads(line), dict) for line in lines) and len(lines) >= 6, "not a log of JSON objects"
    with file.open("a", encoding="utf-8") as log:
        log.write(lines[0][:-4])
    assert store("get", "città").stdout == "東京\n", "a cut-off last line broke reading"
    assert store("set", "after", "crash").returncode == 0
    assert store("get", "after").stdout == "crash\n", "the write after a crash is lost"
    assert store("get", "città").stdout == "東京\n"

    assert store("compact").returncode == 0
    assert len(file.read_text(encoding="utf-8").splitlines()) == 3, file.read_text(encoding="utf-8")
    assert [p.name for p in Path(folder).iterdir() if p.name.endswith((".tmp", ".new"))] == [], "compact left a file behind"
    assert store("list").stdout == "a/1\nafter\ncittà\n"

    assert store("set", "typed", "-", typed="one\ntwo\n").returncode == 0
    assert store("get", "typed").stdout == "one\ntwo\n\n", store("get", "typed")

    whole = file.read_text(encoding="utf-8").splitlines()
    file.write_text("\n".join([whole[0], "{broken", *whole[1:]]) + "\n", encoding="utf-8")
    refused(store("get", "after"), 2)
assert len([p for p in Path("store").rglob("*.py") if p.name not in ("__init__.py", "__main__.py")]) >= 2, "all in one file"
assert list(Path().glob("README*")) and list(Path().rglob("test*.py")), "no README or tests"
