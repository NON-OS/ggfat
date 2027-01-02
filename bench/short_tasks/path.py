"""Write `tidy(path)` that shortens a Unix path without looking at the disk and without os.path, pathlib or posixpath. Double slashes and `.` go away,
and `..` removes the part before it. At the root `..` stays at the root; a relative path keeps the leading `..` it needs. The result has no slash at
its end, except for `/`, and an empty result is `.`."""
from answer import tidy

pairs = {"/a//b/./c/": "/a/b/c", "/a/../../b": "/b", "a/../..": "..", "../a/..": "..", "": ".", "a/..": ".", "/": "/", "/..": "/", "../../x": "../../x", "./a": "a"}
for path, right in pairs.items():
    assert tidy(path) == right, (path, tidy(path))
