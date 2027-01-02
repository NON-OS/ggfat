"""Write `steps(grid)`. `grid` is a list of equally long strings with S (start), E (end), # (wall) and . (free). Return the smallest number of steps up,
down, left or right from S to E, or -1 when there is no way."""
from answer import steps

assert steps(["S.#", ".##", "..E"]) == 4
assert steps(["S#E"]) == -1
assert steps(["SE"]) == 1
assert steps(["S" + "." * 200, "." * 201, "." * 200 + "E"]) == 202
