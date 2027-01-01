def town_line(town, degrees):
    return f"{town:<10} {sum(degrees) / len(degrees):5.1f}  ({min(degrees):.1f} to {max(degrees):.1f})"


def summary(readings):
    towns = {}
    for _, town, degrees in readings:
        towns.setdefault(town, []).append(degrees)
    day, town, _ = max(readings, key=lambda reading: reading[2])
    return [*(town_line(name, towns[name]) for name in sorted(towns)), f"warmest: {town} on {day}"]
