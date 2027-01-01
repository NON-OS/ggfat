def fmt(t, a, lo, hi):
    return "%-10s %5.1f  (%.1f to %.1f)" % (t, a, lo, hi)

def warmest(rows):
    return max(rows, key=lambda r: r[2])

def fmt_old(t, a):
    return t + " " + str(a)
