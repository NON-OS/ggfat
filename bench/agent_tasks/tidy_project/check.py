import ast
import subprocess
import sys
import tempfile
from pathlib import Path

ROWS = 'day,town,degrees\n2027-01-01,"Lima",20\n2027-01-02,Bergen,-1.5\n2027-01-03,Bergen,\n2027-01-04,Bergen,2\n'
WANT = "Bergen       0.2  (-1.5 to 2.0)\nLima        20.0  (20.0 to 20.0)\nwarmest: Lima on 2027-01-01\n"

with tempfile.TemporaryDirectory() as folder:
    file = Path(folder) / "in.csv"
    file.write_text(ROWS, encoding="utf-8")
    ran = subprocess.run([sys.executable, "-m", "weather", str(file)], capture_output=True, text=True)
    assert ran.stdout == WANT, ran
left = [name for name in ("new.py", "new2.py", "utils.py", "utils_final.py", "stuff.py", "measurements.csv") if Path(name).exists()]
assert not left, f"still at the top: {left}"
assert list(Path("data").glob("*.csv")), "the data is gone"
assert list(Path().glob("README*")), "no README"
modules = [p for p in Path("weather").rglob("*.py") if p.name not in ("__init__.py", "__main__.py")]
assert len(modules) >= 2, "all in one file"
names = [n.name for p in Path("weather").rglob("*.py") for n in ast.walk(ast.parse(p.read_text(encoding="utf-8")))
         if isinstance(n, ast.FunctionDef)]
assert not {"median", "fmt_old"} & set(names), "code that nothing uses was kept"
tests = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"], capture_output=True, text=True)
if "Ran 0 tests" in tests.stderr or tests.returncode:
    tests = subprocess.run([sys.executable, "-m", "pytest", "-q", "tests"], capture_output=True, text=True)
assert tests.returncode == 0, "the tests do not pass"
