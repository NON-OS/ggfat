"""Amounts of money in whole cents."""
import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation


@dataclass(frozen=True)
class Money:
    cents: int
    currency: str

    @classmethod
    def parse(cls, text):
        match = re.fullmatch(r"(-?)([0-9]+)\.([0-9]{2}) ([A-Z]{3})", text)
        if not match:
            raise ValueError(f"not an amount like 12.34 EUR: {text}")
        return cls(int(match[1] + match[2] + match[3]), match[4])

    def __str__(self):
        whole, rest = divmod(abs(self.cents), 100)
        return f"{'-' if self.cents < 0 else ''}{whole}.{rest:02} {self.currency}"

    def _same(self, other):
        if self.currency != other.currency:
            raise ValueError(f"{self.currency} and {other.currency} do not add up")
        return other.cents

    def __add__(self, other):
        return Money(self.cents + self._same(other), self.currency)

    def __sub__(self, other):
        return Money(self.cents - self._same(other), self.currency)

    def percent(self, rate):
        try:
            part = self.cents * Decimal(str(rate)) / 100
            return Money(int(part.quantize(Decimal(1), ROUND_HALF_UP)), self.currency)
        except InvalidOperation as error:
            raise ValueError(f"not a rate: {rate}") from error

    def split(self, n):
        least, more = divmod(self.cents, n)
        return [Money(least + (i < more), self.currency) for i in range(n)]
