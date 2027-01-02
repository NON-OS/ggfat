"""Write `next_bigger(n)` that returns the next larger whole number with the same digits as n, or None when there is none. It must be quick for numbers
with 30 digits."""
from answer import next_bigger

assert [next_bigger(n) for n in (12, 21, 513, 2017, 1999, 534976, 7)] == [21, None, 531, 2071, 9199, 536479, None]
assert next_bigger(123456789012345678901234567890) == 123456789012345678901234567908
