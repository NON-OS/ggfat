import unittest

import semver


class Semver(unittest.TestCase):
    def test_a_caret_keeps_the_major(self):
        self.assertTrue(semver.satisfies("1.9.0", "^1.2.3"))
        self.assertFalse(semver.satisfies("2.0.0", "^1.2.3"))
