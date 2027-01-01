from sales.months import first_day, last_day


def in_month(rows, year, month):
    first, last = first_day(year, month), last_day(year, month)
    return [row for row in rows if first <= row["day"] <= last]
