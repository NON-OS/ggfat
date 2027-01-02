"""Write a class `Kept(room)`, a cache that holds at most `room` entries. `get(key)` returns the value, or None when it is not there. `put(key, value)`
stores it and, when there is no more room, drops the entry that was used longest ago. Both `get` and `put` count as use."""
from answer import Kept

k = Kept(2)
k.put("a", 1)
k.put("b", 2)
assert k.get("a") == 1
k.put("c", 3)
assert (k.get("a"), k.get("b"), k.get("c")) == (1, None, 3)
k.put("a", 9)
k.put("d", 4)
assert (k.get("a"), k.get("c"), k.get("d")) == (9, None, 4)
