"""Write `first_at_least(items, x)` for a sorted list. It returns the index of the first item that is not smaller than x, or len(items) when there is
none. It must look at only about log2(len(items)) items, and not use the bisect module."""
from answer import first_at_least


class Counted(list):
    looks = 0

    def __getitem__(self, i):
        Counted.looks += 1
        return super().__getitem__(i)


assert [first_at_least([1, 3, 3, 3, 7], x) for x in (0, 1, 2, 3, 4, 7, 8)] == [0, 0, 1, 1, 4, 4, 5]
assert first_at_least([], 3) == 0
assert first_at_least(Counted(range(100000)), 77777) == 77777 and Counted.looks < 60, Counted.looks
