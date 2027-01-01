"""The articles of a shop in a JSON file."""
import json
import os
from pathlib import Path

from money import Money


class OutOfStock(Exception):
    pass


class Stock:
    def __init__(self, path):
        self.path = Path(path)

    def _read(self):
        if not self.path.exists():
            return {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return {sku: (name, Money.parse(price), int(count)) for sku, (name, price, count) in data.items()}
        except (ValueError, AttributeError, TypeError) as error:
            raise ValueError(f"{self.path} is not a stock file") from error

    def _write(self, rows):
        part = self.path.with_name(self.path.name + ".part")
        part.write_text(json.dumps({sku: (name, str(price), count) for sku, (name, price, count) in rows.items()}), encoding="utf-8")
        os.replace(part, self.path)

    def add(self, sku, name, price, count):
        rows = self._read()
        rows[sku] = (name, price, count + (rows[sku][2] if sku in rows else 0))
        self._write(rows)

    def take(self, wanted):
        rows = self._read()
        for sku, count in wanted.items():
            name, price, left = rows.get(sku, ("", None, 0))
            if count > left:
                raise OutOfStock(f"{sku}: {count} wanted, {left} there")
            rows[sku] = (name, price, left - count)
        self._write(rows)

    def items(self):
        return [(sku, *row) for sku, row in sorted(self._read().items())]
