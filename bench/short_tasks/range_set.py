"""Write `numbers(text)` that reads page numbers such as `1-3, 7,10-12` and returns a sorted list without doubles. Spaces do not matter. Raise ValueError
for a range that runs backwards, and for anything that is not a number or a range, an empty part included."""
from answer import numbers

assert numbers("1-3, 7,10-12") == [1, 2, 3, 7, 10, 11, 12]
assert numbers("5, 1 - 2, 2-5") == [1, 2, 3, 4, 5]
assert numbers("4-4") == [4]
for wrong in ("3-1", "a", "1,,2", "", "1-2-3", "-4"):
    try:
        numbers(wrong)
    except ValueError:
        continue
    raise AssertionError(f"{wrong!r} was accepted")
