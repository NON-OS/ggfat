from sales.group import by_customer
from sales.reader import read_rows
from sales.select import in_month


def report(path, year, month):
    totals = by_customer(in_month(read_rows(path), year, month))
    lines = [f"{name}: {cents / 100:.2f}" for name, cents in sorted(totals.items())]
    return "\n".join([*lines, f"total: {sum(totals.values()) / 100:.2f}"])
