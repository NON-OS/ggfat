"""Write `tree(paths)` that draws file paths as an indented text. Each folder is on a line of its own with a slash at the end, before what is in it, two
spaces deeper for each level. In a folder, folders come before files, and both are in alphabetical order. Lines are joined with a newline."""
from answer import tree

assert tree(["b.txt", "src/main.py", "src/lib/x.py", "a/z"]) == "a/\n  z\nsrc/\n  lib/\n    x.py\n  main.py\nb.txt"
assert tree([]) == ""
assert tree(["a/b/c"]) == "a/\n  b/\n    c"
