"""Write `size(n)` that writes a number of bytes for people: below 1024 as `512 B`, and else with one decimal in KB, MB, GB or TB, each 1024 times the
one before, such as `1.5 KB`. A number that would be written as 1024.0 of a unit goes to the next one. TB is the largest unit, whatever the number."""
from answer import size

assert [size(n) for n in (0, 512, 1023, 1024, 1536)] == ["0 B", "512 B", "1023 B", "1.0 KB", "1.5 KB"]
assert size(1024**2 - 1) == "1.0 MB", size(1024**2 - 1)
assert size(5 * 1024**3) == "5.0 GB"
assert size(5000 * 1024**4) == "5000.0 TB"
