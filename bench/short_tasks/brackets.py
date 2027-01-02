"""Write `closes(text)` that says whether all brackets ( ) [ ] { } in a piece of text open and close in the right order. Brackets inside single or double
quotes do not count, a backslash inside quotes skips the next character, and a quote that never closes makes the answer False."""
from answer import closes

assert all(closes(t) is True for t in ("", "a(b[c]{d})", "f('(')", '"]" + "\\"["', "('\\'(')"))
assert all(closes(t) is False for t in ("(", ")(", "(]", "([)]", "'(", '("\\")'))
