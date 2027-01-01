"""Reads a macOS sandbox profile as the kernel does, as far as GGFAT's rules go: the last rule that fits decides."""
import re


def _parts(text):
    """The profile as nested lists. A string is ("text", it) and a regex ("regex", it)."""
    stack = [[]]
    for raw, quoted, mark, word in re.findall(r'#"([^"]*)"|"((?:\\.|[^"\\])*)"|([()])|([^\s()"]+)', text):
        if mark == "(":
            stack.append([])
        elif mark == ")":
            done = stack.pop()
            stack[-1].append(done)
        elif raw:
            stack[-1].append(("regex", raw))
        elif word:
            stack[-1].append(word)
        else:
            stack[-1].append(("text", re.sub(r"\\(.)", r"\1", quoted)))
    return stack[0]


def _fits(rule, path):
    kind, rest = rule[0], rule[1:]
    if kind in ("require-any", "require-all"):
        return (any if kind == "require-any" else all)(_fits(part, path) for part in rest)
    if kind == "require-not":
        return not _fits(rest[0], path)
    said = [text for _, text in rest]
    if kind == "literal":
        return path in said
    if kind == "subpath":
        return any(path == text or path.startswith(text + "/") for text in said)
    return kind == "regex" and any(re.search(text, path) for text in said)


def allows(profile, operation, path):
    """Whether `operation` (file-write-create, file-write-unlink, ...) on the real path is allowed."""
    answer = True
    for verdict, *what in (rule for rule in _parts(profile) if rule[0] in ("allow", "deny")):
        names = [word for word in what if isinstance(word, str)]
        filters = [part for part in what if isinstance(part, list)]
        if any(name == "default" or re.fullmatch(name.replace("*", ".*"), operation) for name in names) \
                and (not filters or any(_fits(part, str(path)) for part in filters)):
            answer = verdict == "allow"
    return answer
