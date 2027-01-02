"""Write `pack(text)` and `unpack(text)` that shorten runs of the same character: `aaab` becomes `3ab`. A single character has no number. Digits and
backslashes in the text are written with a backslash in front, so that `unpack(pack(text))` is always the text that went in."""
from answer import pack, unpack

assert pack("aaab") == "3ab"
assert pack("") == "" and unpack("") == ""
assert pack("11") == "2\\1", pack("11")
for text in ("aaab", "1", "111222", "a\\\\b", "3a", "\\1", "zzzzzzzzzzzz9", " \n\n"):
    assert unpack(pack(text)) == text, text
assert unpack("12z") == "z" * 12
