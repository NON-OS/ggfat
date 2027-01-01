import sys

from sales.report import report

path, year, month = sys.argv[1:]
print(report(path, int(year), int(month)))
