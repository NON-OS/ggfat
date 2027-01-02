"""Write `order(needs)`. `needs` maps the name of a job to a list of the jobs that must be done before it; those can also be missing as keys. Return a
list with every job once, each after all it needs. Among jobs that could come next, the alphabetically first one comes first. Raise ValueError when
jobs wait for each other in a circle."""
from answer import order

assert list(order({"c": ["b"], "b": ["a"], "d": ["a"]})) == ["a", "b", "c", "d"]
assert list(order({"b": [], "a": ["z"]})) == ["b", "z", "a"]
assert list(order({})) == []
for circle in ({"a": ["b"], "b": ["a"]}, {"a": ["a"]}):
    try:
        order(circle)
    except ValueError:
        continue
    raise AssertionError("a circle was accepted")
