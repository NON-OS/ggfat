"""Write `coins(amount, values)` that returns the smallest number of coins that add up to `amount` exactly, with as many coins of each value as needed,
or None when it cannot be done."""
from answer import coins

assert coins(63, [1, 5, 10, 21, 25]) == 3
assert coins(6, [1, 3, 4]) == 2
assert coins(0, [5]) == 0
assert coins(3, [2]) is None
assert coins(10000, [7, 11, 13]) == 770, coins(10000, [7, 11, 13])
