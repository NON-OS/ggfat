"""Lets the chip cool down before a measurement, so that every setup starts as cool as the first one.

macOS calls a Mac cool while its GPU is at 100 C and has already slowed down, so its own heat level cannot decide this.
The temperature comes from macmon. Without it only the level of macOS is left."""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import chip
import power

COOL = 55.0              # an M5 Air without a fan that has done nothing for a while reads 52 to 55 C
CLOSE = 2.0              # two starts this near to each other count as the same
SECONDS = 600            # a warm room may never let it get there
LOOK, SETTLED = 5, 60    # seconds between two readings, and how long it has to stay level to be as cool as it gets
FAR = 5.0                # starts this far apart make the numbers say more about the heat than about the setups


class CoolStart:
    def __init__(self, seconds: float = SECONDS) -> None:
        self.seconds, self.bar = seconds, None

    def wait(self) -> float | None:
        """Waits, and gives the temperature the next setup starts at. None when nobody can tell it."""
        start, told, seen = time.monotonic(), False, []
        while True:
            heat, now = chip.gpu_celsius(), time.monotonic() - start
            seen.append((now, heat))
            if now >= self.seconds or self._cool(heat, seen):
                if heat is not None and self.bar is None:
                    self.bar = max(COOL, heat)
                return heat
            if not told:
                told = True
                at = "" if heat is None else f" from {heat:.0f} C"
                print(f"    letting the machine cool down{at}, {self.seconds / 60:.0f} minutes at most. Ctrl-C stops and shows what is measured so far", flush=True)
            time.sleep(LOOK)

    def _cool(self, heat: float | None, seen: list[tuple[float, float | None]]) -> bool:
        if power.thermal_level():
            return False
        if heat is None:
            return True
        if heat <= (COOL if self.bar is None else self.bar) + CLOSE:
            return True
        # only the first start may take what it gets: the others have to come down to it, or they are not comparable
        before = [h for at, h in seen if at <= seen[-1][0] - SETTLED and h is not None]
        return self.bar is None and bool(before) and before[-1] - heat < 1


def uneven(rows: list[dict]) -> str:
    """Why answers that were measured in another state of the machine cannot be compared, or nothing. Said after the last one: the
    charger can go in at any time, and on 1 January it doubled the clock in the middle of a table."""
    states = {"plugged" if r.get("charger") else "on battery" for r in rows if "charger" in r}
    if len(states) > 1:
        return "the charger was in for some answers and not for others, and macOS gives the chip less power on battery"
    if len({r["saver"] for r in rows if "saver" in r}) > 1:
        return "macOS saved power during some answers and not during others"
    known = [r["start_C"] for r in rows if r.get("start_C") is not None]
    if known and max(known) - min(known) > FAR:
        return f"the setups started between {min(known):.0f} and {max(known):.0f} C, and a warm chip is slower"
    return ""
