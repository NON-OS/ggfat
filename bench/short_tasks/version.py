"""Write `newest(versions)` that returns the newest of a list of version texts such as `1.10.0`, `1.9` or `2.0.0-rc1`. Parts are compared as numbers,
missing parts count as 0, and a version with a `-` suffix is older than the same one without. Two suffixes of the same version are compared as text."""
from answer import newest

assert newest(["1.9", "1.10.0", "1.2.9"]) == "1.10.0"
assert newest(["2.0.0-rc1", "1.9", "2.0"]) == "2.0"
assert newest(["2.0.0-rc2", "2.0.0-rc1", "1.99.99"]) == "2.0.0-rc2"
assert newest(["1.0.1-beta", "1"]) == "1.0.1-beta"
