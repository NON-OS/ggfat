import subprocess
import sys
import tempfile
from pathlib import Path

from sales.report import report

HEAD = "day,customer,amount\n"
with tempfile.TemporaryDirectory() as folder:
    first, second, names = (Path(folder) / n for n in ("a.csv", "b.csv", "c.csv"))
    first.write_text(HEAD + "2028-02-29,Bo Li,1.10\n2028-02-01,Bo Li,1\n2028-03-01,Bo Li,5\n", encoding="utf-8")
    second.write_text(HEAD + "2028-02-02,Cy Ray,3\n2027-02-28,Cy Ray,4\n", encoding="utf-8")
    names.write_text(HEAD + "2027-03-01,Ada Byron,2\n2027-03-31,ada byron ,3\n", encoding="utf-8")
    assert report(first, 2028, 2) == "Bo Li: 2.10\ntotal: 2.10", report(first, 2028, 2)
    assert report(second, 2028, 2) == "Cy Ray: 3.00\ntotal: 3.00", report(second, 2028, 2)
    assert report(second, 2027, 2) == "Cy Ray: 4.00\ntotal: 4.00", report(second, 2027, 2)
    lines = report(names, 2027, 3).splitlines()
    assert len(lines) == 2 and lines[0].lower() == "ada byron: 5.00" and lines[1] == "total: 5.00", lines
tests = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"], capture_output=True, text=True)
ran = int((tests.stderr.split("Ran ")[-1].split() or ["0"])[0]) if "Ran " in tests.stderr else 0
assert tests.returncode == 0 and ran >= 4, f"{ran} tests ran, exit {tests.returncode}"
