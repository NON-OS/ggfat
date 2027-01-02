"""Write `working_days(first, last, holidays)` that counts the days from `first` to `last`, both included, that are no Saturday, no Sunday and not in
`holidays`. All are datetime.date, `holidays` is any iterable. It returns 0 when last is before first. It must be quick for spans of thousands of
years."""
import time
from datetime import date

from answer import working_days

assert working_days(date(2026, 1, 1), date(2026, 1, 31), [date(2026, 1, 1), date(2026, 1, 3)]) == 21
assert working_days(date(2026, 1, 3), date(2026, 1, 4), []) == 0
assert working_days(date(2026, 1, 5), date(2026, 1, 5), iter([date(2026, 1, 5), date(2026, 1, 5)])) == 0
assert working_days(date(2026, 1, 5), date(2026, 1, 1), []) == 0
began = time.time()
assert working_days(date(1, 1, 1), date(9999, 12, 31), [date(2026, 1, 6)] * 3) == 2608614, working_days(date(1, 1, 1), date(9999, 12, 31), [date(2026, 1, 6)] * 3)
assert time.time() - began < 20
