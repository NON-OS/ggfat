import unittest

from shop.cart import total


class Cart(unittest.TestCase):
    def test_one_item(self):
        self.assertEqual(total([{"name": "mug", "price": 900, "count": 1}]), 900)

    def test_fixed_voucher(self):
        self.assertEqual(total([{"name": "mug", "price": 900, "count": 1}], {"kind": "fixed", "value": 200}), 700)
