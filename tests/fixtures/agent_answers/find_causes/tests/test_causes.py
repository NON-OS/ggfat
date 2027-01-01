import tempfile
import unittest
from pathlib import Path

from sales.clean import clean_row
from sales.months import last_day
from sales.reader import read_rows


class CausesTest(unittest.TestCase):
    def test_reading_twice_gives_the_same_rows(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "a.csv"
            file.write_text("day,customer,amount\n2027-03-01,Bo Li,2\n", encoding="utf-8")
            self.assertEqual(read_rows(file), read_rows(file))

    def test_february_of_a_leap_year_has_29_days(self):
        self.assertEqual(last_day(2028, 2).day, 29)

    def test_one_customer_has_one_name(self):
        names = {clean_row({"day": "2027-03-01", "amount": "1", "customer": name})["customer"] for name in ("Ada Byron", "ada byron ")}
        self.assertEqual(len(names), 1)
