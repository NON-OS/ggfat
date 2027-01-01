"""Versions and ranges as npm reads them, a port of the JavaScript library semver."""
import functools
import re

from .ranges import Range
from .version import Version


def _try(make, *args):
    try:
        return make(*args)
    except ValueError:
        return None


def parse(version):
    return _try(Version, version)


def valid(version):
    found = parse(version)
    return str(found) if found else None


def compare(a, b):
    return Version(a).compare(Version(b))


def compare_build(a, b):
    return Version(a).compare_build(Version(b))


def sort(versions):
    return sorted(versions, key=functools.cmp_to_key(compare_build))


def inc(version, release, identifier=None):
    return _try(lambda: str(Version(version).raised(release, identifier)))


def diff(a, b):
    a, b = Version(a), Version(b)
    way = a.compare(b)
    if way == 0:
        return None
    high, low = (a, b) if way > 0 else (b, a)
    if low.prerelease and not high.prerelease:
        return "major" if not low.patch and not low.minor else "patch" if high.patch else "minor" if high.minor else "major"
    pre = "pre" if high.prerelease else ""
    return next((pre + part for part in ("major", "minor", "patch") if getattr(a, part) != getattr(b, part)), "prerelease")


def satisfies(version, range_, include_prerelease=False):
    found, wanted = parse(version), _try(Range, range_, include_prerelease)
    return bool(found and wanted and wanted.test(found))


def _best(versions, range_, way):
    best = None
    for version in versions:
        if satisfies(version, range_) and (best is None or compare(version, best) == way):
            best = version
    return best


def max_satisfying(versions, range_):
    return _best(versions, range_, 1)


def min_satisfying(versions, range_):
    return _best(versions, range_, -1)


def valid_range(range_):
    found = _try(Range, range_)
    return (str(found) or "*") if found else None


def min_version(range_):
    wanted = Range(range_)
    for lowest in ("0.0.0", "0.0.0-0"):
        if wanted.test(Version(lowest)):
            return Version(lowest)
    best = None
    for comparators in wanted.sets:
        least = None
        for c in comparators:
            if c.sign in ("<", "<="):
                continue
            version = Version(str(c.version))
            if c.sign == ">" and version.prerelease:
                version.prerelease.append(0)
            elif c.sign == ">":
                version.patch += 1
            least = version if least is None or version.compare(least) > 0 else least
        if least and (best is None or best.compare(least) > 0):
            best = least
    return best if best and wanted.test(best) else None


def coerce(text):
    part = r"(\d{1,16})"
    found = re.search(rf"(?:^|[^\d]){part}(?:\.{part})?(?:\.{part})?(?:$|[^\d])", text, re.A)
    return parse(".".join(number or "0" for number in found.groups())) if found else None


def intersects(a, b):
    def possible(comparators):
        return all(x.meets(y) for i, x in enumerate(comparators) for y in comparators[:i])
    return any(possible(x) and possible(y) and all(c.meets(d) for c in x for d in y) for x in Range(a).sets for y in Range(b).sets)
