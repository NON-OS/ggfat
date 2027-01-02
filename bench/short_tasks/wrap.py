"""Write `wrap(text, width)` that breaks a text into lines of at most `width` characters, without textwrap, and returns a list of lines. Break only
between words, join words with one space, and put as many words on a line as fit. A word longer than `width` gets a line of its own and is not cut."""
from answer import wrap

assert wrap("the quick  brown fox", 10) == ["the quick", "brown fox"]
assert wrap("a bb ccc dddd", 4) == ["a bb", "ccc", "dddd"]
assert wrap("hi extraordinary me", 5) == ["hi", "extraordinary", "me"]
assert wrap("   ", 5) == []
