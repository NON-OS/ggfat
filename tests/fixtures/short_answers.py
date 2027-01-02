"""A right answer to every task in bench/short_tasks, to see that its checks accept one."""
import functools
import heapq
import itertools
import re
from collections import Counter, OrderedDict, deque

ROMAN = [(1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"), (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")]


def to_roman(n):
    out = ""
    for size_, letters in ROMAN:
        out += letters * (n // size_)
        n %= size_
    return out


def from_roman(text):
    rest, n = text, 0
    for size_, letters in ROMAN:
        while rest.startswith(letters):
            n, rest = n + size_, rest[len(letters):]
    if not 1 <= n <= 3999 or to_roman(n) != text:
        raise ValueError(text)
    return n


def merge_spans(spans):
    out = []
    for start, end in sorted(spans):
        if out and start <= out[-1][1]:
            out[-1] = (out[-1][0], max(end, out[-1][1]))
        else:
            out.append((start, end))
    return out


class Kept:
    def __init__(self, room):
        self.room, self.data = room, OrderedDict()

    def get(self, key):
        if key not in self.data:
            return None
        self.data.move_to_end(key)
        return self.data[key]

    def put(self, key, value_):
        self.data[key] = value_
        self.data.move_to_end(key)
        if len(self.data) > self.room:
            self.data.popitem(last=False)


def seconds(text):
    found = re.fullmatch(r" *(?:(\d+)d *)?(?:(\d+)h *)?(?:(\d+)m *)?(?:(\d+)s *)?", text)
    if not found or not any(found.groups()):
        raise ValueError(text)
    return sum(int(n or 0) * unit for n, unit in zip(found.groups(), (86400, 3600, 60, 1), strict=True))


def top_words(text, n):
    return sorted(Counter(re.findall(r"[^\W\d_]+(?:'[^\W\d_]+)*", text.lower())).items(), key=lambda p: (-p[1], p[0]))[:n]


def value(text):
    parts = re.findall(r"\d+|\S", text)
    if re.search(r"\d\s+\d", text):
        raise ValueError(text)

    def take(wanted):
        return parts.pop(0) if parts and parts[0] in wanted else None

    def total():
        n = product()
        while sign := take("+-"):
            n = n + product() if sign == "+" else n - product()
        return n

    def product():
        n = single()
        while sign := take("*/"):
            n = n * single() if sign == "*" else n / single()
        return n

    def single():
        if take("-"):
            return -single()
        if take("("):
            n = total()
            if not take(")"):
                raise ValueError(text)
            return n
        if not parts or not parts[0].isdigit():
            raise ValueError(text)
        return float(parts.pop(0))

    n = total()
    if parts:
        raise ValueError(text)
    return n


def fields(line):
    out, quoted, i = [""], False, 0
    while i < len(line):
        c = line[i]
        if quoted and line[i:i + 2] == '""':
            out[-1] += '"'
            i += 1
        elif c == '"':
            quoted = not quoted
        elif c == "," and not quoted:
            out.append("")
        else:
            out[-1] += c
        i += 1
    return out


def order(needs):
    left = {job: set(before) for job, before in needs.items()}
    for before in needs.values():
        for job in before:
            left.setdefault(job, set())
    ready, out = [job for job, before in left.items() if not before], []
    heapq.heapify(ready)
    while ready:
        done = heapq.heappop(ready)
        out.append(done)
        for job, before in left.items():
            if done in before:
                before.discard(done)
                if not before:
                    heapq.heappush(ready, job)
    if len(out) < len(left):
        raise ValueError("a circle")
    return out


def wrap(text, width):
    lines = []
    for word in text.split():
        if lines and len(lines[-1]) + 1 + len(word) <= width:
            lines[-1] += " " + word
        else:
            lines.append(word)
    return lines


def first_at_least(items, x):
    low, high = 0, len(items)
    while low < high:
        middle = (low + high) // 2
        if items[middle] < x:
            low = middle + 1
        else:
            high = middle
    return low


def flat(data, path=""):
    out = {}
    for key, inner in data.items() if isinstance(data, dict) else enumerate(data):
        if isinstance(inner, (dict, list)) and inner:
            out.update(flat(inner, f"{path}{key}."))
        else:
            out[f"{path}{key}"] = inner
    return out


def size(n):
    if n < 1024:
        return f"{n} B"
    for unit in ("KB", "MB", "GB", "TB"):
        n /= 1024
        if unit == "TB" or float(f"{n:.1f}") < 1024:
            return f"{n:.1f} {unit}"


def coins(amount, values):
    best = [0] + [None] * amount
    for n in range(1, amount + 1):
        before = [best[n - v] for v in values if 0 < v <= n and best[n - v] is not None]
        best[n] = min(before) + 1 if before else None
    return best[amount]


def again(times, errors):
    def around(work):
        @functools.wraps(work)
        def call(*args, **more):
            for n in range(1, times + 1):
                try:
                    return work(*args, **more)
                except errors:
                    if n == times:
                        raise
        return call
    return around


def steps(grid):
    start = next((r, row.index("S")) for r, row in enumerate(grid) if "S" in row)
    far, line = {start: 0}, deque([start])
    while line:
        r, c = line.popleft()
        if grid[r][c] == "E":
            return far[r, c]
        for at in ((r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)):
            if 0 <= at[0] < len(grid) and 0 <= at[1] < len(grid[0]) and grid[at[0]][at[1]] != "#" and at not in far:
                far[at] = far[r, c] + 1
                line.append(at)
    return -1


def changes(old, new):
    return {"added": {k: v for k, v in new.items() if k not in old}, "removed": {k: v for k, v in old.items() if k not in new},
            "changed": {k: (v, new[k]) for k, v in old.items() if k in new and new[k] != v}}


def newest(versions):
    def place(version):
        numbers_, dash, suffix = version.partition("-")
        parts = [int(n) for n in numbers_.split(".")]
        while parts and parts[-1] == 0:
            parts.pop()
        return parts, not dash, suffix
    return max(versions, key=place)


def averages(numbers_, n):
    if n < 1:
        raise ValueError(n)

    def each():
        held = deque(maxlen=n)
        for number in numbers_:
            held.append(number)
            if len(held) == n:
                yield sum(held) / n
    return each()


def fill(text, values):
    return re.sub(r"\{\{\s*(\w+)\s*\}\}", lambda m: str(values[m[1]]), text)


def closes(text):
    waiting, quote, skip = [], "", False
    for c in text:
        if skip:
            skip = False
        elif quote:
            skip, quote = c == "\\", "" if c == quote else quote
        elif c in "'\"":
            quote = c
        elif c in "([{":
            waiting.append(")]}"["([{".index(c)])
        elif c in ")]}" and (not waiting or waiting.pop() != c):
            return False
    return not waiting and not quote


def numbers(text):
    out = set()
    for part in text.split(","):
        found = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+)\s*)?", part)
        if not found or int(found[2] or found[1]) < int(found[1]):
            raise ValueError(part)
        out |= set(range(int(found[1]), int(found[2] or found[1]) + 1))
    return sorted(out)


def table(rows):
    wide = [max(map(len, column)) for column in itertools.zip_longest(*rows, fillvalue="")]
    return "\n".join("  ".join(text.ljust(w) for text, w in zip(row, wide, strict=False)).rstrip() for row in rows)


class Limit:
    def __init__(self, most, seconds_):
        self.most, self.seconds, self.allowed = most, seconds_, deque()

    def allow(self, now):
        while self.allowed and self.allowed[0] <= now - self.seconds:
            self.allowed.popleft()
        if len(self.allowed) >= self.most:
            return False
        self.allowed.append(now)
        return True


def tidy(path):
    root, out = path.startswith("/"), []
    for part in path.split("/"):
        if part == ".." and out and out[-1] != "..":
            out.pop()
        elif (part == ".." and not root) or part not in ("", ".", ".."):
            out.append(part)
    return "/" * root + "/".join(out) or "."


def split(cents, shares):
    whole = sum(shares)
    out = [cents * share // whole for share in shares]
    most = sorted(range(len(shares)), key=lambda i: -(cents * shares[i] % whole))
    for i in most[:cents - sum(out)]:
        out[i] += 1
    return out


def slowest(lines):
    began, took = {}, {}
    for line in lines:
        if found := re.fullmatch(r"(\d\d):(\d\d):(\d\d) (start|end) (\S+)", line):
            at, job = int(found[1]) * 3600 + int(found[2]) * 60 + int(found[3]), found[5]
            if found[4] == "start":
                began[job] = at
            elif job in began:
                took[job] = max(took.get(job, 0), (at - began.pop(job)) % 86400)
    return max(took, key=took.get) if took else None


def next_bigger(n):
    d = list(str(n))
    i = next((i for i in range(len(d) - 2, -1, -1) if d[i] < d[i + 1]), None)
    if i is None:
        return None
    j = next(j for j in range(len(d) - 1, i, -1) if d[j] > d[i])
    d[i], d[j] = d[j], d[i]
    return int("".join(d[:i + 1] + d[:i:-1]))


def pack(text):
    out = ""
    for c, run in itertools.groupby(text):
        n = len(list(run))
        out += (str(n) if n > 1 else "") + ("\\" if c.isdigit() or c == "\\" else "") + c
    return out


def unpack(text):
    return "".join((m[2] or m[3]) * int(m[1] or 1) for m in re.finditer(r"(\d*)(?:\\(.)|([^\\]))", text, re.S))


def tree(paths):
    top = {}
    for path in paths:
        here = top
        *folders, name = path.split("/")
        for folder in folders:
            here = here.setdefault(folder, {})
        here[name] = None

    def lines(here, deep):
        for name, inner in sorted(here.items(), key=lambda p: (p[1] is None, p[0])):
            yield "  " * deep + name + ("" if inner is None else "/")
            yield from lines(inner or {}, deep + 1)
    return "\n".join(lines(top, 0))


def working_days(first, last, holidays):
    days = (last - first).days + 1
    if days < 1:
        return 0
    weeks, rest = divmod(days, 7)
    count = weeks * 5 + sum((first.weekday() + i) % 7 < 5 for i in range(rest))
    return count - sum(first <= day <= last and day.weekday() < 5 for day in set(holidays))
