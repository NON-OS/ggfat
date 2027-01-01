import tempfile
import unittest
from pathlib import Path

from store.keys import Store


class StoreTest(unittest.TestCase):
    def test_the_last_value_counts(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(Path(folder) / "log")
            store.set("a", "1")
            store.set("a", "2")
            self.assertEqual(store.get("a"), "2")
