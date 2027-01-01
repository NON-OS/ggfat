import csv

from sales.clean import clean_row


def read_rows(path, rows=[]):
    with open(path, encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            rows.append(clean_row(row))
    return rows
