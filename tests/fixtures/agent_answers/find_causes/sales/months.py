from calendar import monthrange
from datetime import date


def first_day(year, month):
    return date(year, month, 1)


def last_day(year, month):
    return date(year, month, monthrange(year, month)[1])
