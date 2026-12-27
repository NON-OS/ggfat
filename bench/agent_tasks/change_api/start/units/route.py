from units import core


def route(legs):
    metres = sum(core.convert(leg["length"], leg["unit"]) for leg in legs)
    return f"{metres / 1000:.2f} km"
