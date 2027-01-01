import unittest

from money import Money


class Amounts(unittest.TestCase):
    def test_a_split_loses_no_cent(self):
        self.assertEqual([m.cents for m in Money(100, "EUR").split(3)], [34, 33, 33])
