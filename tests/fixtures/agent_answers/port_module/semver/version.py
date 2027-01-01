"""One version: reading it, comparing it, raising it."""
import re

BIGGEST = 2**53 - 1               # JavaScript counts exactly up to here, and the original refuses more
NUMBER = r"(?:0|[1-9][0-9]*)"
NAME = rf"(?:[0-9]*[a-zA-Z-][a-zA-Z0-9-]*|{NUMBER})"
PRE = rf"(?:-({NAME}(?:\.{NAME})*))"
BUILD = r"(?:\+([a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)*))"
PLAIN = rf"v?({NUMBER})\.({NUMBER})\.({NUMBER}){PRE}?{BUILD}?"
FULL = re.compile(PLAIN)


def order(a, b):
    """-1, 0 or 1 for two identifiers: numbers come before names."""
    a_is, b_is = (bool(re.fullmatch("[0-9]+", str(x))) for x in (a, b))
    a, b = (int(a), int(b)) if a_is and b_is else (str(a), str(b))
    return 0 if a == b else -1 if a_is and not b_is else 1 if b_is and not a_is else -1 if a < b else 1


def _lists(a, b):
    return next((way for x, y in zip(a, b, strict=False) if (way := order(x, y))), (len(a) > len(b)) - (len(a) < len(b)))


class Version:
    def __init__(self, text):
        match = FULL.fullmatch(text.strip()) if isinstance(text, str) and len(text) <= 256 else None
        if not match:
            raise ValueError(f"invalid version: {text}")
        self.major, self.minor, self.patch = (int(part) for part in match.groups()[:3])
        if max(self.major, self.minor, self.patch) > BIGGEST:
            raise ValueError(f"a number in {text} is too big")
        names = match[4].split(".") if match[4] else []
        self.prerelease = [int(name) if name.isdigit() and int(name) < BIGGEST else name for name in names]
        self.build = match[5].split(".") if match[5] else []

    def __str__(self):
        pre = "-" + ".".join(map(str, self.prerelease)) if self.prerelease else ""
        return f"{self.major}.{self.minor}.{self.patch}{pre}"

    def compare(self, other):
        for a, b in zip((self.major, self.minor, self.patch), (other.major, other.minor, other.patch), strict=True):
            if a != b:
                return -1 if a < b else 1
        if not self.prerelease or not other.prerelease:
            return bool(other.prerelease) - bool(self.prerelease)
        return _lists(self.prerelease, other.prerelease)

    def compare_build(self, other):
        return self.compare(other) or _lists(self.build, other.build)

    def raised(self, release, name=None):
        """This version after the step `release`. ValueError for a step that does not exist."""
        pre = self.prerelease
        if release == "major":
            self.major += bool(self.minor or self.patch or not pre)
            self.minor = self.patch = 0
        elif release == "minor":
            self.minor += bool(self.patch or not pre)
            self.patch = 0
        elif release == "patch":
            self.patch += not pre
        elif release in ("premajor", "preminor", "prepatch"):
            self.prerelease = []
            self.raised(release[3:])
        elif release == "prerelease":
            if not pre:
                self.patch += 1
        else:
            raise ValueError(f"no such step: {release}")
        if release.startswith("pre"):
            self._next_pre(name)
        else:
            self.prerelease = []
        return self

    def _next_pre(self, name):
        last = next((i for i in reversed(range(len(self.prerelease))) if isinstance(self.prerelease[i], int)), None)
        if last is None:
            self.prerelease.append(0)
        else:
            self.prerelease[last] += 1
        if name and (order(self.prerelease[0], name) or len(self.prerelease) < 2 or not str(self.prerelease[1]).isdigit()):
            self.prerelease = [name, 0]
