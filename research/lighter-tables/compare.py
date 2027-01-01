"""What lighter tables change, from the files of choices.cpp. python3 compare.py names.json as_it_is.tsv lighter.tsv [lighter.tsv ...]

names.json says for every text [kind, name, tokens]. The first tokens of a text are left out: there is not enough before them to tell."""
import json
import math
import random
import sys
from pathlib import Path

SKIP = 64
BLOCK = 128       # neighbouring tokens go wrong together, so the spread is taken over blocks of them


def read(path: str) -> dict[tuple[int, int], tuple]:
    """For every text and position: log chance of the next token, own choice, log chance of the choice as it is, guess."""
    rows = {}
    for line in Path(path).read_text().splitlines():
        text, pos, _, chance, top, same, guess = line.split("\t")
        if int(pos) >= SKIP:
            rows[int(text), int(pos)] = (float(chance), int(top), float(same), int(guess))
    return rows


def figures(old: dict, new: dict, places: list) -> dict[str, float]:
    """Perplexity both ways, how often the choice changes, how much chance the old choice loses, and right guesses both ways."""
    n = len(places)
    return {"perplexity": math.exp(-sum(new[p][0] for p in places) / n),
            "times": math.exp(sum(old[p][0] - new[p][0] for p in places) / n),
            "other choice": sum(old[p][1] != new[p][1] for p in places) / n,
            "sure and other": sum(old[p][1] != new[p][1] and old[p][2] > math.log(0.5) for p in places) / n,
            "chance lost": sum(math.exp(old[p][2]) - math.exp(new[p][2]) for p in places) / n,
            "guesses right": sum(new[p][1] == new[p][3] for p in places) / n}


def spread(old: dict, new: dict, places: list, name: str) -> tuple[float, float]:
    """Between which values a figure lies in 19 of 20 draws of the same number of blocks."""
    blocks: dict = {}
    for text, pos in places:
        blocks.setdefault((text, pos // BLOCK), []).append((text, pos))
    draw, groups = random.Random(1), list(blocks.values())
    drawn = sorted(figures(old, new, [p for group in draw.choices(groups, k=len(groups)) for p in group])[name] for _ in range(400))
    return drawn[10], drawn[389]


def main() -> None:
    names = json.loads(Path(sys.argv[1]).read_text())
    old = read(sys.argv[2])
    print("| tables | text | tokens | perplexity | times as it is (19 of 20) | other choice | of them it was sure | chance lost | guesses right |\n|---|---|---|---|---|---|---|---|---|")
    for path in sys.argv[2:]:
        new = read(path)
        if new.keys() != old.keys():
            raise SystemExit(f"{path} is about other tokens")
        for kind in [*dict.fromkeys(k for k, _, _ in names), None]:
            places = [p for p in old if kind in (None, names[p[0]][0])]
            f = figures(old, new, places)
            low, high = spread(old, new, places, "times")
            print(f"| {Path(path).stem} | {kind or 'all'} | {len(places)} | {f['perplexity']:.3f} | {f['times']:.4f} ({low:.4f} to {high:.4f}) | {f['other choice']:.2%} "
                  f"| {f['sure and other']:.2%} | {f['chance lost']:.3%} | {f['guesses right']:.1%} |")


if __name__ == "__main__":
    main()
