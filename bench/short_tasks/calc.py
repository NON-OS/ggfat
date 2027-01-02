"""Write `value(text)` that works out an expression with whole numbers, + - * /, brackets and a minus in front, such as `-2 * (3 + 4)`. It returns a
float. Do not use eval, exec or ast. Raise ValueError when the text is not an expression, and ZeroDivisionError when it divides by zero."""
from answer import value

for text, right in (("1+2*3", 7), ("-2 * (3 + 4)", -14), ("8/4/2", 1), ("2-3-4", -5), ("2*-3", -6), ("((7))", 7), ("-(2+1)*2", -6)):
    assert abs(value(text) - right) < 1e-9, (text, value(text))
for wrong, error in (("1+", ValueError), ("(1", ValueError), ("1 2", ValueError), ("", ValueError), ("a", ValueError), ("1/0", ZeroDivisionError)):
    try:
        value(wrong)
    except error:
        continue
    raise AssertionError(f"{wrong!r} was accepted")
