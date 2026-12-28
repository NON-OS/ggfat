"""Ranks the files of a project by how well they fit a task in plain words. Exact names are not needed: "after it was
revoked" finds `revoke_capability`."""
from __future__ import annotations

import math
import re
from collections import Counter

import code_index
from code_index import SourceFile

PART = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")
ENDINGS = ("ations", "ation", "ings", "ing", "ies", "ied", "ers", "er", "ed", "es", "s", "e", "y")
MIN_STEM = 3
COMMON = frozenset(re.findall(r"\w+", """a about add after again all also an and another any are as at be because been before being but by can change
code could do does each every file files fix for from get give had has have how if in into instead is it its keep let like
make more must need new no not now of off on once one only or other our out over own project program same say see set should
show so some still take task tell than that the their them then there these they this to too two under until up use used
uses using want was way we were what when where which while who why will with without work would write you your"""))
IN_PATH, IN_NAMES, IN_TEXT = 3.0, 2.0, 1.0      # how much a word of the task counts, by where it is found
TYPICAL_WORDS = 150               # a file with many more different words than this matches everything, so it counts less

_stems: dict[str, tuple[str, ...]] = {}


def _stem(part: str) -> str:
    for ending in ENDINGS:
        if part.endswith(ending) and len(part) - len(ending) >= MIN_STEM:
            part = part[: -len(ending)]
            break
    return part[:-1] if len(part) > MIN_STEM and part[-1] == part[-2] else part        # stopp(ed) is stop


def stems(name: str) -> tuple[str, ...]:
    """The parts of a name without their endings: `PageAllocators` gives pag, allocat."""
    if name not in _stems:
        _stems[name] = tuple(_stem(part.lower()) for part in PART.findall(name))
    return _stems[name]


def asked_for(task: str) -> set[str]:
    """What a task is about, without the words every task has."""
    parts = (part.lower() for part in PART.findall(task))
    return {_stem(part) for part in parts if len(part) > 1 and part not in COMMON}


def relevance(files: dict[str, SourceFile], task: str) -> dict[str, float]:
    """A score for every file that has something to do with the task."""
    wanted = asked_for(task)
    if not wanted:
        return {}
    meaning = {number: hit for word, number in code_index.number_of.items() if (hit := wanted.intersection(stems(word)))}
    numbers = set(meaning)
    found, spread = {}, Counter()
    for path, source in files.items():
        in_path = wanted.intersection(stems(path))
        in_text = set().union(*(meaning[n] for n in numbers.intersection(source.words))) | in_path
        if in_text:
            in_names = wanted.intersection(part for d in source.definitions for part in stems(d.name))
            found[path] = (in_path, in_names, in_text)
            spread.update(in_text)
    worth = {part: math.log(1 + len(files) / count) for part, count in spread.items()}
    return {path: sum(IN_PATH * worth[p] for p in in_path) + sum(IN_NAMES * worth[p] for p in in_names)
            + sum(IN_TEXT * worth[p] for p in in_text) / (0.5 + 0.5 * len(files[path].words) / TYPICAL_WORDS)
            for path, (in_path, in_names, in_text) in found.items()}
