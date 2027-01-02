"""Write `table(rows)` that lays out a list of rows (lists of texts, which can have different lengths) as one text. Each column is as wide as its widest
text, texts are left-aligned, columns are two spaces apart, no line ends with a space, and lines are joined with a newline. Missing texts at the end
of a row are empty."""
from answer import table

assert table([["name", "n"], ["a", "10"], ["long one"]]) == "name      n\na         10\nlong one"
assert table([["a", "", "c"], ["bb", "x", ""]]) == "a      c\nbb  x"
assert table([]) == ""
