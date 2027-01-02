"""Write `to_roman(n)` for whole numbers from 1 to 3999, and `from_roman(text)` for the way back. `from_roman` raises ValueError for text that `to_roman`
never returns, such as IIII, IC or an empty string."""
from answer import from_roman, to_roman

assert [to_roman(n) for n in (1, 4, 9, 14, 40, 90, 400, 1994, 3999)] == ["I", "IV", "IX", "XIV", "XL", "XC", "CD", "MCMXCIV", "MMMCMXCIX"]
assert all(from_roman(to_roman(n)) == n for n in range(1, 4000))
for wrong in ("IIII", "IC", "", "VX", "abc", "MMMM"):
    try:
        from_roman(wrong)
    except ValueError:
        continue
    raise AssertionError(f"{wrong!r} was accepted")
