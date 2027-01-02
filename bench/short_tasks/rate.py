"""Write a class `Limit(most, seconds)`. `allow(now)` gets the time as a number that never falls, and returns True when fewer than `most` calls were
allowed in the last `seconds` seconds, else False. A call that was allowed exactly `seconds` ago no longer counts, and a call that was refused never
counts."""
from answer import Limit

limit = Limit(2, 10)
assert [limit.allow(t) for t in (0, 1, 2, 9.9, 10, 10.5, 11, 12)] == [True, True, False, False, True, False, True, False]
assert Limit(0, 5).allow(1) is False
