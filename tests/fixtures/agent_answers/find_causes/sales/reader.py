import csv

from sales.clean import clean_row


def read_rows(path):
    with open(path, encoding="utf-8", newline="") as file:
        return [clean_row(row) for row in csv.DictReader(file)]
