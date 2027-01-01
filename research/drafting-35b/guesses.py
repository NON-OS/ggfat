"""What ways of guessing would bring, worked out from guesses.json. python3 guesses.py"""
import json
import statistics
from collections import Counter
from pathlib import Path

PASS = 26.4                   # ms for one token without guesses on the M5
LENGTHS, AHEAD = (300, 1000), (1, 2, 3, 4, 6, 8)
COSTS = (9.6, 5.0, 3.0, 2.0)  # ms a guess takes in all, making and checking it. 9.6 is the M5 with 2 ahead, see README.md
MAKE_CHECK = ((5.1, 4.5), (1.5, 2.0))      # as measured there, and about what the bytes would need with both switches
FLOORS = (0, .2, .3, .4, .5, .6)
WORDS = (65536, 32768, 16384)


def right(tokens: list[int], guesses: list, at: int) -> int:
    """How many guesses from this position on agree with the text before the first that does not."""
    n = 0
    for token, *_ in guesses[at]:
        if at + n + 1 >= len(tokens) or tokens[at + n + 1] != token:
            break
        n += 1
    return n


def passes(run: dict, length: int, how_many) -> list[tuple[int, int]]:
    """(guesses sent, right ones) for every pass of an answer of that length. `how_many` gets the chances of the guesses and says where to stop."""
    tokens, guesses = run["tokens"][:length], run["guesses"]
    at, out = 0, []
    while at < len(tokens) - 1:
        sent = how_many([g[1] for g in guesses[at]])
        good = min(sent, right(tokens, guesses, at))
        out.append((sent, good))
        at += good + 1
    return out


def per_pass(done: list[tuple[int, int]]) -> float:
    return sum(good + 1 for _, good in done) / len(done)


def speed(done: list[tuple[int, int]], cost: float) -> float:
    """tok/s when a pass takes PASS and every guess `cost` more."""
    return 1000 * sum(good + 1 for _, good in done) / sum(PASS + cost * sent for sent, _ in done)


def fixed(n: int):
    return lambda chances: n


def with_floor(run: dict, floor: float, most: int, make: float, check: float) -> float:
    """tok/s when guessing stops where the chance that all guesses so far are right falls below `floor`. The guess that is dropped was made, and paid for."""
    tokens, guesses = run["tokens"], run["guesses"]
    at, wrote, ms = 0, 0, 0.0
    while at < len(tokens) - 1:
        joint, sent, made = 1.0, 0, 0
        for _, chance in guesses[at][:most]:
            made += 1
            joint *= chance
            if joint < floor:
                break
            sent += 1
        good = min(sent, right(tokens, guesses, at))
        ms += PASS + make * made + check * sent
        wrote += good + 1
        at += good + 1
    return 1000 * wrote / ms


def knows_the_future(run: dict, cost: float) -> float:
    """tok/s of a guesser that sends the right guesses and no other. No rule for when to stop can beat it."""
    at, done = 0, []
    while at < len(run["tokens"]) - 1:
        good = right(run["tokens"], run["guesses"], at)
        done.append((good, good))
        at += good + 1
    return speed(done, cost)


def among_the_first(run: dict, words: int) -> dict:
    """The same guesses when only that many words can be guessed. One that is left out counts as wrong, though the head might name another right one."""
    return {**run, "guesses": [[[t if t < words else -1, p] for t, p in ahead] for ahead in run["guesses"]]}


def honest(runs: dict) -> list[str]:
    """For each step: what the heads said on average and how often it was right, given that all before it was right."""
    lines = []
    for low, high in ((0, .3), (.3, .5), (.5, .7), (.7, .9), (.9, .99), (.99, 1.01)):
        cells = []
        for step in (0, 1, 3):
            seen = [(g[step][1], right(r["tokens"], r["guesses"], i) > step) for r in runs.values() for i, g in enumerate(r["guesses"][:-9])
                    if right(r["tokens"], r["guesses"], i) >= step and low <= g[step][1] < high]
            cells.append(f"{statistics.mean(p for p, _ in seen):5.2f} {statistics.mean(ok for _, ok in seen):5.2f} {len(seen):5}" if len(seen) >= 20 else f"{'':17}")
        lines.append(f"{low:4.2f} to {min(high, 1):4.2f}   " + "   ".join(cells))
    return lines


def main() -> None:
    runs = json.loads((Path(__file__).parent / "guesses.json").read_text())
    ahead = "".join(f"{n:>3} ahead" for n in AHEAD)
    for length in LENGTHS:
        print(f"\ntokens a pass, answers of up to {length} tokens\n{'':16}{ahead}")
        for name, run in runs.items():
            print(f"{name:6}{min(length, len(run['tokens'])):5}     " + "".join(f"{per_pass(passes(run, length, fixed(n))):9.2f}" for n in AHEAD))
    print("\npasses with 0 to 8 right guesses when 8 are made")
    for name, run in runs.items():
        count = Counter(good for _, good in passes(run, 1000, fixed(8)))
        print(f"{name:8}" + "".join(f"{count[n]:5}" for n in range(9)))
    print("\nchance the heads gave, how often it was right, and how many: first guess, second, fourth")
    print("\n".join(honest(runs)))
    print(f"\ntok/s by what a guess costs in all\n{'':16}{ahead}  knows the future")
    for cost in COSTS:
        for name, run in runs.items():
            print(f"{cost:4.1f} ms {name:8}" + "".join(f"{speed(passes(run, 1000, fixed(n)), cost):9.1f}" for n in AHEAD) + f"{knows_the_future(run, cost):12.1f}")
    print("\ntok/s with at most 2 guesses that stop below a chance: " + ", ".join(str(f) for f in FLOORS))
    for make, check in MAKE_CHECK:
        for name, run in runs.items():
            print(f"make {make} ms, check {check} ms {name:6}" + "".join(f"{with_floor(run, f, 2, make, check):7.1f}" for f in FLOORS))
    print("\ntokens a pass with 2 ahead when only the first words can be guessed: all, " + ", ".join(f"{w:,}" for w in WORDS))
    for name, run in runs.items():
        print(f"{name:8}" + "".join(f"{per_pass(passes(r, 1000, fixed(2))):7.2f}" for r in (run, *(among_the_first(run, w) for w in WORDS))))


if __name__ == "__main__":
    main()
