import unittest

from billing import Invoice
from money import Money


class Totals(unittest.TestCase):
    def test_vat_is_added(self):
        self.assertEqual(str(Invoice([("Mug", Money(100, "EUR"), 1)]).total), "1.19 EUR")
