"""Write `slowest(lines)`. Each line looks like `12:30:05 start job7` or `12:31:00 end job7`. Return the name of the job that took longest, or None when
no job ended. A job that ends before midnight comes back the same day, but a job can also run past midnight, for less than a day. Jobs can run at the
same time, lines that do not look like this are skipped, and a job with no end does not count."""
from answer import slowest

assert slowest(["12:00:00 start a", "12:00:05 start b", "noise", "12:00:09 end a", "12:00:30 end b"]) == "b"
assert slowest(["23:59:50 start night", "10:00:00 start day", "10:00:15 end day", "00:00:10 end night"]) == "night"
assert slowest(["10:00:00 start a"]) is None
assert slowest([]) is None
