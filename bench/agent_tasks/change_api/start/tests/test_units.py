import unittest

from units.core import convert
from units.report import report
from units.route import route


class Units(unittest.TestCase):
    def test_convert(self):
        self.assertEqual(convert(2, "km"), 2000)

    def test_report(self):
        self.assertEqual(report([(2, "m"), (350, "cm")]), "2 readings, longest 3.5 m")

    def test_route(self):
        self.assertEqual(route([{"length": 1.5, "unit": "km"}, {"length": 250, "unit": "m"}]), "1.75 km")
