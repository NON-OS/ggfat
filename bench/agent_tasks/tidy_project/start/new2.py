import sys
from utils_final import load, avg
from stuff import fmt, warmest

def main():
    rows = load(sys.argv[1])
    towns = {}
    for r in rows:
        towns.setdefault(r[1], []).append(r[2])
    for t in sorted(towns):
        print(fmt(t, avg(towns[t]), min(towns[t]), max(towns[t])))
    w = warmest(rows)
    print("warmest: " + w[1] + " on " + w[0])

if __name__ == "__main__":
    main()
