import csv

def load(p):
    with open(p, newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))[1:]
    return [(r[0], r[1].strip(), float(r[2])) for r in rows if r and r[2].strip()]

def avg(x):
    return sum(x) / len(x)

def median(x):
    x = sorted(x)
    return x[len(x) // 2]
