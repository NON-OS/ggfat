"""Write `top_words(text, n)` that returns the n most frequent words of a text as a list of (word, count) pairs. Case does not matter and words come back
in lower case. A word is a run of letters, and an apostrophe inside it belongs to it, as in don't. Words with the same count are in alphabetical
order."""
from answer import top_words

assert [tuple(p) for p in top_words("The cat. the DOG, a cat; 'the' end", 3)] == [("the", 3), ("cat", 2), ("a", 1)]
assert [tuple(p) for p in top_words("Don't stop, don't! b a", 9)] == [("don't", 2), ("a", 1), ("b", 1), ("stop", 1)]
assert list(top_words("", 5)) == []
