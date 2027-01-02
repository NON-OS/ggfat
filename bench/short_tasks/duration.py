"""Write `seconds(text)` that turns texts such as `1h30m`, `45s`, `2d 4h` or `90m` into a whole number of seconds. The units are d, h, m and s, each at
most once and from large to small, with spaces allowed between the parts. Anything else, such as `5`, `1m2h`, `3x` or an empty text, raises
ValueError."""
from answer import seconds

assert [seconds(t) for t in ("1h30m", "45s", "2d 4h", "90m", "1d1h1m1s", "0s")] == [5400, 45, 187200, 5400, 90061, 0]
for wrong in ("5", "1m2h", "3x", "", "1h1h", "h", "1h 5"):
    try:
        seconds(wrong)
    except ValueError:
        continue
    raise AssertionError(f"{wrong!r} was accepted")
