"""Ranges such as ^1.2 || >=3: reading them and testing versions against them."""
import re

from .version import BUILD, NUMBER, PLAIN, PRE, Version

SIGN = r"((?:<|>)?=?)"
X = rf"({NUMBER}|x|X|\*)"
X_RANGE = rf"[v=\s]*{X}(?:\.{X}(?:\.{X}(?:{PRE})?{BUILD}?)?)?"
LOOSE = r"[v=\s]*[0-9]+\.[0-9]+\.[0-9]+(?:-?(?:[0-9]+|[0-9]*[a-zA-Z-][a-zA-Z0-9-]*)(?:\.(?:[0-9]+|[0-9]*[a-zA-Z-][a-zA-Z0-9-]*))*)?(?:\+[a-zA-Z0-9.-]+)?"
HYPHEN = re.compile(rf"\s*({X_RANGE})\s+-\s+({X_RANGE})\s*")
NOTHING = "<0.0.0-0"


def _x(part):
    return not part or part in "xX*"


def _hyphen(match, pre):
    low, a, b, c, c_pre, _, high, d, e, f, f_pre, _ = match.groups()
    z = "-0" if pre else ""
    low = "" if _x(a) else f">={a}.0.0{z}" if _x(b) else f">={a}.{b}.0{z}" if _x(c) else f">={low}" + ("" if c_pre else z)
    if _x(d):
        high = ""
    elif _x(e) or _x(f):
        high = f"<{int(d) + 1}.0.0-0" if _x(e) else f"<{d}.{int(e) + 1}.0-0"
    else:
        high = f"<={d}.{e}.{f}-{f_pre}" if f_pre else f"<{d}.{e}.{int(f) + 1}-0" if pre else f"<={high}"
    return f"{low} {high}".strip()


def _caret(text, pre):
    if not (match := re.fullmatch(rf"\^{X_RANGE}", text)):
        return text
    a, b, c, name, _ = match.groups()
    z = "-0" if pre else ""
    if _x(a):
        return ""
    if _x(b):
        return f">={a}.0.0{z} <{int(a) + 1}.0.0-0"
    top = f"{int(a) + 1}.0.0-0" if a != "0" else f"{a}.{int(b) + 1}.0-0" if b != "0" or _x(c) else f"{a}.{b}.{int(c) + 1}-0"
    if _x(c):
        return f">={a}.{b}.0{z} <{top}"
    return f">={a}.{b}.{c}" + (f"-{name}" if name else z if a == "0" else "") + f" <{top}"


def _tilde(text):
    if not (match := re.fullmatch(rf"~>?{X_RANGE}", text)):
        return text
    a, b, c, name, _ = match.groups()
    if _x(a):
        return ""
    if _x(b):
        return f">={a}.0.0 <{int(a) + 1}.0.0-0"
    return f">={a}.{b}.{0 if _x(c) else c}" + (f"-{name}" if name else "") + f" <{a}.{int(b) + 1}.0-0"


def _x_range(text, pre):
    if not (match := re.fullmatch(rf"{SIGN}\s*{X_RANGE}", text)):
        return text
    sign, a, b, c, _, _ = match.groups()
    z = "-0" if pre else ""
    if not _x(a) and not _x(b) and not _x(c):
        return text
    if _x(a):
        return NOTHING if sign in ("<", ">") else "*"
    if sign in ("", "="):
        return f">={a}.0.0{z} <{int(a) + 1}.0.0-0" if _x(b) else f">={a}.{b}.0{z} <{a}.{int(b) + 1}.0-0"
    major, minor = int(a), 0 if _x(b) else int(b)
    if sign in (">", "<="):
        major, minor = (major + 1, 0) if _x(b) else (major, minor + 1)
    sign = {">": ">=", "<=": "<"}.get(sign, sign)
    return f"{sign}{major}.{minor}.0{'-0' if sign == '<' else z}"


class Comparator:
    def __init__(self, text):
        match = re.fullmatch(rf"{SIGN}\s*({PLAIN})|", text.strip())
        if not match:
            raise ValueError(f"invalid comparator: {text}")
        self.sign = (match[1] or "").replace("=", "") if match[1] == "=" else match[1] or ""
        self.version = Version(match[2]) if match[2] else None

    def __str__(self):
        return f"{self.sign}{self.version}" if self.version else ""

    def test(self, version):
        if not self.version:
            return True
        way = version.compare(self.version)
        return {"": way == 0, "<": way < 0, "<=": way <= 0, ">": way > 0, ">=": way >= 0}[self.sign]

    def meets(self, other):
        for one, two in ((self, other), (other, self)):
            if not one.sign:
                return not one.version or Range(str(two)).test(one.version)
        if str(self).startswith("<0.0.0") or str(other).startswith("<0.0.0"):
            return False
        way = self.version.compare(other.version)
        return (self.sign[0] == other.sign[0] or (way == 0 and "=" in self.sign and "=" in other.sign)
                or (way < 0 and self.sign[0] == ">") or (way > 0 and self.sign[0] == "<"))


class Range:
    def __init__(self, text, pre=False):
        self.pre = pre
        found = [self._set(" ".join(part.split())) for part in " ".join(text.split()).split("||")]
        if len(found) > 1:
            found = [s for s in found if str(s[0]) != NOTHING] or found[:1]
            found = next(([s] for s in found if len(s) == 1 and not str(s[0])), found)
        self.sets = found

    def _set(self, text):
        if match := HYPHEN.fullmatch(text):
            text = _hyphen(match, self.pre)
        text = re.sub(rf"(\s*){SIGN}\s*({LOOSE}|{X_RANGE})", r"\1\2\3", text)
        text = re.sub(r"(\s*)(?:~>?)\s+", r"\1~", text)
        text = re.sub(r"(\s*)\^\s+", r"\1^", text)
        parts = []
        for word in text.split(" "):
            plain = " ".join(_tilde(w) for w in _caret(word, self.pre).split(" "))
            plain = " ".join(_x_range(w, self.pre) for w in plain.split(" "))
            parts += re.sub(r"(<|>)?=?\s*\*", "", plain.strip(), count=1).split(" ")
        zero = ">=0.0.0-0" if self.pre else ">=0.0.0"
        kept = {str(c): c for c in (Comparator("" if part == zero else part) for part in parts)}
        if NOTHING in kept:
            return [kept[NOTHING]]
        if len(kept) > 1:
            kept.pop("", None)
        return list(kept.values())

    def __str__(self):
        return "||".join(" ".join(map(str, s)) for s in self.sets)

    def test(self, version):
        return any(self._fits(s, version) for s in self.sets)

    def _fits(self, comparators, version):
        if not all(c.test(version) for c in comparators):
            return False
        here = (version.major, version.minor, version.patch)
        return (not version.prerelease or self.pre
                or any(c.version and c.version.prerelease and (c.version.major, c.version.minor, c.version.patch) == here for c in comparators))
