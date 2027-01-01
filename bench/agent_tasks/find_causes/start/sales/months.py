from datetime import date

DAYS = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]


def is_leap(year):
    return year % 4 == 0 and year % 100 != 0 or year % 400 == 0


def first_day(year, month):
    return date(year, month, 1)


def last_day(year, month):
    return date(year, month, DAYS[month - 1])
