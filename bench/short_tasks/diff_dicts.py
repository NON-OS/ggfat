"""Write `changes(old, new)` for two dicts. It returns a dict with three keys: `added`, a dict of the entries only in new; `removed`, a dict of the
entries only in old; and `changed`, a dict from each key whose value differs to a pair (old value, new value). A value None is a value like any other."""
from answer import changes

r = changes({"a": 1, "b": 2, "n": None}, {"b": 3, "c": None, "n": None})
assert r["added"] == {"c": None} and r["removed"] == {"a": 1}
assert {k: tuple(v) for k, v in r["changed"].items()} == {"b": (2, 3)}
assert changes({"x": None}, {})["removed"] == {"x": None}
assert {k: tuple(v) for k, v in changes({"x": None}, {"x": 0})["changed"].items()} == {"x": (None, 0)}
