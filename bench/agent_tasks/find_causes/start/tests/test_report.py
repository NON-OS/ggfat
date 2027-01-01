import tempfile
import unittest
from pathlib import Path

from sales.report import report


class ReportTest(unittest.TestCase):
    def test_one_month_is_added_up(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "a.csv"
            file.write_text("day,customer,amount\n2027-03-01,Bo Li,2.50\n2027-04-01,Bo Li,9\n", encoding="utf-8")
            self.assertEqual(report(file, 2027, 3), "Bo Li: 2.50\ntotal: 2.50")


if __name__ == "__main__":
    unittest.main()
