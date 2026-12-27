import subprocess
import sys
import tempfile
from pathlib import Path


def csvsum(*args):
    return subprocess.run([sys.executable, "-m", "csvsum", *args], capture_output=True, text=True)


with tempfile.TemporaryDirectory() as folder:
    file = Path(folder) / "a.csv"
    file.write_text('name,"unit price"\n"Smith, J",10.5\nx,\ny,-2\n', encoding="utf-8")
    good = csvsum(str(file), "unit price")
    assert (good.returncode, good.stdout) == (0, "8.50\n"), good
    file_bad = Path(folder) / "b.csv"
    file_bad.write_text("a\nten\n", encoding="utf-8")
    for args in ((str(file), "nope"), (str(file_bad), "a"), (str(Path(folder) / "none.csv"), "a")):
        bad = csvsum(*args)
        assert bad.returncode == 1 and not bad.stdout and len(bad.stderr.strip().splitlines()) == 1, bad
assert Path("README.md").is_file() and list(Path().rglob("test*.py")), "no README or tests"
