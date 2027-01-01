import unittest

import shop


class Program(unittest.TestCase):
    def test_it_is_there(self):
        self.assertTrue(shop.__doc__)
