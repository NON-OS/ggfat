import unittest

from weather.summary import summary


class SummaryTest(unittest.TestCase):
    def test_every_town_has_a_line_and_the_warmest_comes_last(self):
        self.assertEqual(summary([("2027-06-01", "Oslo", 14.0)]), ["Oslo        14.0  (14.0 to 14.0)", "warmest: Oslo on 2027-06-01"])
