"""Write `split(cents, shares)` that divides a whole number of cents by a list of whole-number weights. It returns a list of whole numbers that add up to
exactly `cents`. Each gets its exact share rounded down, and the cents left over go one each to those with the largest remainders, the earlier one
first when they are equal."""
from answer import split

assert list(split(100, [1, 1, 1])) == [34, 33, 33]
assert list(split(10, [1, 2, 4])) == [1, 3, 6]
assert list(split(5, [0, 1])) == [0, 5]
assert list(split(10**17 + 1, [1, 1])) == [5 * 10**16 + 1, 5 * 10**16]
