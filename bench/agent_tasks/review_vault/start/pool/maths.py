BPS = 10_000


def mul_div_down(a, b, c):
    return a * b // c


def mul_div_up(a, b, c):
    return -(-a * b // c)


def fee_of(amount, bps):
    """The fee on an amount, rounded up so that small amounts pay one too."""
    return mul_div_up(amount, bps, BPS)
