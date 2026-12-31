"""The parts of a long page that fit a question. Reading is what a slow computer spends its time on: 12,000 characters are
minutes on an old processor, and most of a page has nothing to do with the question."""
from __future__ import annotations

import math
import re
from collections import Counter

from code_search import asked_for, stems

PART = 350                       # characters of one part, about a paragraph
BEGINNING = 0.3                  # of the room goes to the start of the page: it says what the page is
LINK = re.compile(r"https?://\S+")
END = re.compile(r"(?<=[.!?:;])\s+")
GAP = " [...] "


def parts_of(text: str) -> list[str]:
    """The text in order, in parts that end where a sentence ends. A text without sentences is cut between words."""
    parts, now = [], ""
    for whole in END.split(text):
        sentence = whole
        while len(sentence) > 2 * PART:
            at = sentence.rfind(" ", 1, PART)
            at = at if at > 0 else PART
            parts += [now, sentence[:at]]
            now, sentence = "", sentence[at:].lstrip()
        if now and len(now) + len(sentence) > PART:
            parts.append(now)
            now = ""
        now = f"{now} {sentence}".strip()
    return [p for p in [*parts, now] if p]


def fitting(text: str, question: str, most: int) -> str:
    """At most `most` characters of the text: its beginning and the parts that share words with the question, in page order."""
    if len(text) <= most:
        return text
    parts = parts_of(text)
    wanted = asked_for(LINK.sub(" ", question))
    found = [Counter(s for word in re.findall(r"\w+", p) for s in stems(word) if s in wanted) for p in parts]
    spread = Counter(s for f in found for s in f)
    rare = {s: math.log(1 + len(parts) / n) for s, n in spread.items()}
    score = [sum(rare[s] * (1 + math.log(n)) for s, n in f.items()) for f in found]
    keep, room = set(), most
    for i, part in enumerate(parts):                      # the beginning, all of the room when no word of the question is on the page
        if most - room + len(part) > (most * BEGINNING if spread else most):
            break
        keep.add(i)
        room -= len(part) + len(GAP)
    for i in sorted(range(len(parts)), key=lambda i: (-score[i], i)):
        if not score[i]:
            break
        if i not in keep and len(parts[i]) + len(GAP) <= room:
            keep.add(i)
            room -= len(parts[i]) + len(GAP)
    for i in range(len(parts)):                           # room left: go on reading from the top
        if i not in keep and len(parts[i]) + len(GAP) <= room:
            keep.add(i)
            room -= len(parts[i]) + len(GAP)
    out, last = "", -1
    for i in sorted(keep):
        out += (("" if i == last + 1 else GAP) if last == -1 else " " if i == last + 1 else GAP) + parts[i]
        last = i
    return out[:most]
