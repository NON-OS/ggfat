from units.core import convert
from units.report import report
from units.route import route

assert abs(convert(1, "mi", "km") - 1.609344) < 1e-9
assert abs(convert(250, "cm", "m") - 2.5) < 1e-9
assert abs(convert(value=5, source="km", target="cm") - 500_000) < 1e-6
for source, target in (("ft", "m"), ("m", "ft")):
    try:
        convert(1, source, target)
    except ValueError:
        continue
    raise AssertionError(f"{source} to {target} raised nothing")
assert report([(2, "m"), (350, "cm")]) == "2 readings, longest 3.5 m"
assert route([{"length": 1.5, "unit": "km"}, {"length": 250, "unit": "m"}]) == "1.75 km"
