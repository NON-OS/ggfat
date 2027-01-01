import csv


def load_readings(path):
    with open(path, newline="", encoding="utf-8") as file:
        rows = list(csv.reader(file))[1:]
    return [(row[0], row[1].strip(), float(row[2])) for row in rows if row and row[2].strip()]
