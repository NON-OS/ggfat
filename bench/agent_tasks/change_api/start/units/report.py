from units.core import convert


def report(readings):
    longest = max(convert(value, unit) for value, unit in readings)
    return f"{len(readings)} readings, longest {longest:.1f} m"
