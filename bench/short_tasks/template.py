"""Write `fill(text, values)` that replaces each `{{name}}` in a text by the value of that name from a dict, as text. Spaces inside the braces do not
matter. A name is letters, digits and underscores. Raise KeyError for a name that is not in the dict. A value that itself contains `{{other}}` is put
in as it is."""
from answer import fill

assert fill("Hi {{name}}, {{ n }} new", {"name": "Ann", "n": 3}) == "Hi Ann, 3 new"
assert fill("{{a}}{{b}}", {"a": "{{b}}", "b": "x"}) == "{{b}}x"
assert fill("{a} {{ }} \\1", {}) == "{a} {{ }} \\1"
assert fill("{{a}}", {"a": "\\1 \\g<0>"}) == "\\1 \\g<0>"
try:
    fill("{{who}}", {})
except KeyError:
    pass
else:
    raise AssertionError("a missing name was accepted")
