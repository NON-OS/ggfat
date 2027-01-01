def load(p):
    out = []
    for l in open(p):
        out.append(l.strip().split(","))
    return out
