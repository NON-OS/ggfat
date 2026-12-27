"""Vouchers: {"kind": "percent" or "fixed", "value": int}. Fixed values are cents."""


def reduce(amount, voucher):
    if voucher["kind"] not in ("percent", "fixed"):
        raise ValueError(f"unknown voucher kind {voucher['kind']!r}")
    return max(0, amount - voucher["value"])
