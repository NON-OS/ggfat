import ast
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:                         # Python 3.10 has none of its own
    try:
        import tomli as tomllib
    except ModuleNotFoundError:
        from pip._vendor import tomli as tomllib

USES = {"money": set(), "stock": {"money"}, "billing": {"money"}, "shop": {"money", "stock", "billing"}}
ROOT = Path.cwd()
SOURCES = [str(ROOT / "packages" / name / "src") for name in USES]

for name, allowed in USES.items():
    home = ROOT / "packages" / name
    project = tomllib.loads((home / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    named = {re.match(r"[\w-]+", d)[0] for d in project.get("dependencies", [])}
    assert project["name"] == name and named == allowed, f"{name}: pyproject.toml names {sorted(named)}, not {sorted(allowed)}"
    used = set()
    for file in (home / "src" / name).rglob("*.py"):
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                used |= {alias.name.split(".")[0] for alias in node.names}
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                used.add(node.module.split(".")[0])
    assert used <= allowed | {name} | sys.stdlib_module_names, f"{name} uses {sorted(used - allowed - {name} - sys.stdlib_module_names)}"
    assert list((home / "tests").rglob("test*.py")), f"{name} has no tests"

sys.path[:0] = SOURCES
from billing import Invoice
from money import Money
from stock import OutOfStock, Stock


def refused(kind, call, *args):
    try:
        got = call(*args)
    except kind as error:
        return str(error)
    raise AssertionError(f"accepted {args}: {got}")


def euro(cents):
    return Money(cents, "EUR")


for cents, text in ((1234, "12.34 EUR"), (-5, "-0.05 EUR"), (0, "0.00 EUR"), (-1200, "-12.00 EUR"), (100000000, "1000000.00 EUR")):
    assert str(euro(cents)) == text and Money.parse(text) == euro(cents), f"{text}: {euro(cents)}"
assert euro(5) + euro(7) == euro(12) and euro(5) - euro(7) == euro(-2) and euro(5) != Money(5, "USD")
for text in ("", "12", "EUR", "1.2 EUR", "1.234 EUR", "a.bc EUR", "1,00 EUR"):
    refused(ValueError, Money.parse, text)
refused(ValueError, lambda: euro(1) + Money(1, "USD"))
refused(ValueError, lambda: euro(1) - Money(1, "USD"))
for cents, rate, want in ((50, 1, 1), (-50, 1, -1), (49, 1, 0), (1000, "7.5", 75), (1010, "2.5", 25), (1030, "2.5", 26), (115, "10", 12), (-115, 10, -12), (200, "0.25", 1)):
    assert euro(cents).percent(rate) == euro(want), f"{rate}% of {cents}: {euro(cents).percent(rate)}"
for cents, n, want in ((100, 3, [34, 33, 33]), (2, 4, [1, 1, 0, 0]), (-100, 3, [-33, -33, -34]), (90, 3, [30, 30, 30])):
    assert euro(cents).split(n) == [euro(c) for c in want], f"{cents} in {n}: {[str(m) for m in euro(cents).split(n)]}"

bill = Invoice([("Mug", euro(799), 3), ("Tea", euro(450), 1)], discount="10", vat="7")
assert [str(m) for m in (bill.net, bill.off, bill.tax, bill.total)] == ["28.47 EUR", "2.85 EUR", "1.79 EUR", "27.41 EUR"], bill.text()
assert all(word in bill.text() for word in ("Mug", "Tea", "28.47 EUR", "2.85 EUR", "1.79 EUR", "27.41 EUR")) and len(bill.text().strip().splitlines()) >= 6
assert Invoice([("Mug", euro(100), 1)]).total == euro(119)


def shop(*args):
    return subprocess.run([sys.executable, "-m", "shop", str(file), *args], capture_output=True, text=True, encoding="utf-8",
                          env={**os.environ, "PYTHONPATH": os.pathsep.join(SOURCES), "PYTHONUTF8": "1"})


with tempfile.TemporaryDirectory() as folder:
    file = Path(folder) / "stock.json"
    stock = Stock(file)
    stock.add("tea", "Grüner Tee", euro(450), 2)
    stock.add("mug", "Mug", euro(700), 1)
    Stock(file).add("mug", "Big mug", euro(799), 4)
    assert Stock(file).items() == [("mug", "Big mug", euro(799), 5), ("tea", "Grüner Tee", euro(450), 2)], Stock(file).items()
    json.loads(file.read_text(encoding="utf-8"))
    before = file.read_bytes()
    assert "tea" in refused(OutOfStock, Stock(file).take, {"mug": 1, "tea": 3})
    assert "cup" in refused(OutOfStock, Stock(file).take, {"mug": 1, "cup": 1})
    assert file.read_bytes() == before, "half an order was taken"
    stock.take({"mug": 2, "tea": 2})
    assert next(row[3] for row in Stock(file).items()) == 3

    ran = shop("add", "tea", "Grüner Tee", "4.50 EUR", "4")
    assert ran.returncode == 0, ran.stderr
    assert shop("list").stdout == "mug\tBig mug\t7.99 EUR\t3\ntea\tGrüner Tee\t4.50 EUR\t4\n", shop("list")
    ran = shop("buy", "mug=2", "tea=1", "--discount", "10")
    assert ran.returncode == 0 and "Big mug" in ran.stdout and "21.93 EUR" in ran.stdout, ran
    before = file.read_bytes()
    for wrong in (["buy", "mug=9"], ["buy", "mug=1", "cup=1"], ["buy", "mug"], ["buy", "mug=x"], ["buy", "mug=-1"], ["buy", "mug=0"], ["add", "x", "X", "cheap", "1"],
                  ["add", "x", "X", "1.00 EUR", "many"], ["buy", "mug=1", "--discount", "lots"]):
        ran = shop(*wrong)
        assert ran.returncode == 1 and not ran.stdout and len(ran.stderr.strip().splitlines()) == 1, f"{wrong}: {ran}"
        assert file.read_bytes() == before, f"{wrong} changed the file"
    file.write_text("{broken", encoding="utf-8")
    refused(ValueError, lambda: Stock(file).items())
    refused(ValueError, lambda: Stock(file).add("a", "A", euro(1), 1))
    assert shop("add", "a", "A", "1.00 EUR", "1").returncode == 1 and file.read_text(encoding="utf-8") == "{broken", "a broken file was overwritten"


def tests():
    clean = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    return subprocess.run([sys.executable, "test.py"], capture_output=True, text=True, env=clean).returncode


assert tests() == 0, "python3 test.py fails"
for name in USES:
    extra = ROOT / "packages" / name / "tests" / "test_zz_fails.py"
    extra.write_text("import unittest\n\n\nclass T(unittest.TestCase):\n    def test_it(self):\n        self.fail()\n")
    try:
        assert tests() != 0, f"python3 test.py does not see a failing test in {name}"
    finally:
        extra.unlink()
assert list(ROOT.glob("README*")), "no README"
