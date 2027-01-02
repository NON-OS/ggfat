"""Write `flat(data)` that turns nested dicts and lists into one dict with paths as keys: {'a': {'b': [1, 2]}} becomes {'a.b.0': 1, 'a.b.1': 2}. An empty
dict or list inside keeps its path, with itself as the value. Flattening an empty dict gives an empty dict."""
from answer import flat

assert flat({"a": {"b": [1, 2]}, "c": None}) == {"a.b.0": 1, "a.b.1": 2, "c": None}
assert flat({"a": {}, "b": [], "c": [{"d": "x"}]}) == {"a": {}, "b": [], "c.0.d": "x"}
assert flat({}) == {}
