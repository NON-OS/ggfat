import unittest

from stock import OutOfStock, Stock


class Orders(unittest.TestCase):
    def test_nothing_is_taken_from_an_empty_stock(self):
        with self.assertRaises(OutOfStock):
            Stock("/no/such/file").take({"a": 1})
