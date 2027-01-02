"""Write `fields(line)` that splits one line of a CSV file into a list of texts, without the csv module. A field in double quotes can hold commas, and
two double quotes in a row inside it stand for one. Spaces are kept."""
from answer import fields

assert fields("a,b,c") == ["a", "b", "c"]
assert fields('1,"x, y",3') == ["1", "x, y", "3"]
assert fields('"he said ""no""",') == ['he said "no"', ""]
assert fields('"",b, c ') == ["", "b", " c "]
assert fields(",,") == ["", "", ""]
