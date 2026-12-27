"""A cart: a list of lines, each with a name, a price in cents and a count."""
from shop.voucher import reduce


def subtotal(lines):
    return sum(line["price"] for line in lines)


def total(lines, voucher=None):
    amount = subtotal(lines)
    return reduce(amount, voucher) if voucher else amount
