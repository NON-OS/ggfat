"""Write `merge_spans(spans)`. It takes a list of (start, end) pairs of whole numbers, in any order, and returns a sorted list of pairs in which spans
that overlap or touch, such as (1, 3) and (3, 5), are one. The list that came in is not changed."""
from answer import merge_spans

given = [(8, 10), (1, 3), (3, 5), (2, 4), (20, 21)]
assert [tuple(s) for s in merge_spans(given)] == [(1, 5), (8, 10), (20, 21)]
assert given == [(8, 10), (1, 3), (3, 5), (2, 4), (20, 21)]
assert [tuple(s) for s in merge_spans([(1, 10), (2, 3)])] == [(1, 10)]
assert list(merge_spans([])) == []
