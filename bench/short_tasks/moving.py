"""Write a generator `averages(numbers, n)` that yields the average of each run of n numbers next to each other in an iterable, in order. It must work on
an endless iterable and hold no more than about n numbers. Raise ValueError as soon as `averages` is called with n below 1, not at the first value."""
import itertools

from answer import averages

assert list(averages([1, 2, 3, 4], 2)) == [1.5, 2.5, 3.5]
assert list(averages([1], 2)) == []
assert list(itertools.islice(averages(itertools.count(), 3), 3)) == [1, 2, 3]
try:
    averages([1], 0)
except ValueError:
    pass
else:
    raise AssertionError("0 was accepted")
