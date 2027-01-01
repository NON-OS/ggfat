"""Keeps the whole Mac cool, or under a power limit, while a model writes.

The battery controller says what the machine draws. While that is above the limit, the model's process is paused for
part of every half second, and the part follows the reading. The answer is the same, only slower. Nothing is paused
while the machine is under the limit, so an idle model still answers at once.

With the limit set to COOL there is no number to choose: the part follows the heat that macOS itself reports."""
from __future__ import annotations

import signal
import subprocess
import threading
from collections.abc import Callable

import group_signal
import power
from config import HOME, log

LIMIT_FILE = HOME / "watt-limit"
MIN_WATTS, MAX_WATTS = 6, 60
PERIOD_SECONDS = 0.5
READ_SECONDS = 2.0
LEAST_SHARE = 0.2             # the model always runs at least this part of the time
COOL = "cool"
COOLER = (1.05, 0.95, 0.8, 0.5, 0.5)      # what one reading does to the share when macOS says cool, warm, hot, critical
MOST_CHANGE = 0.8             # one reading moves the share by at most this factor: readings lag behind the load


def limit() -> int | str | None:
    """The limit in watts for the whole machine, COOL to follow its heat, or None for full speed."""
    try:
        saved = LIMIT_FILE.read_text().strip()
        if saved == COOL:
            return COOL
        watts = int(saved)
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        log(f"power limit not readable, running at full speed: {type(e).__name__}")
        return None
    return watts if MIN_WATTS <= watts <= MAX_WATTS else None


def set_limit(watts: int | str | None) -> None:
    """Saves the limit; None or 0 takes it away. ValueError when it is out of range or the machine cannot be measured."""
    if not watts:
        LIMIT_FILE.unlink(missing_ok=True)
        return
    if watts == COOL:
        if power.thermal_level() is None:
            raise ValueError("this machine does not report its heat, so it cannot be kept cool")
        LIMIT_FILE.write_text(COOL)
        return
    if not MIN_WATTS <= watts <= MAX_WATTS:
        raise ValueError(f"a power limit is {MIN_WATTS} to {MAX_WATTS} watts")
    if not (power.read() or {}).get("watts"):
        raise ValueError("this machine does not report what it draws, so it cannot be limited")
    LIMIT_FILE.write_text(str(watts))


def next_share(share: float, watts: float | None, most: int | None) -> float:
    """The part of the time the model may run, after a reading of `watts` under a limit of `most`."""
    if most is None or not watts:
        return 1.0
    change = min(1 / MOST_CHANGE, max(MOST_CHANGE, most / watts))
    return min(1.0, max(LEAST_SHARE, share * change))


def cooler_share(share: float, heat: int | None) -> float:
    """The part of the time the model may run, after macOS reported its heat (power.THERMAL_NAMES). Slowly up, quickly down."""
    if heat is None:
        return 1.0
    return min(1.0, max(LEAST_SHARE, share * COOLER[min(heat, len(COOLER) - 1)]))


class Governor:
    """Paces one process group from start() to stop()."""

    def __init__(self, reader: Callable[[], dict | None] = power.read, most: Callable[[], int | str | None] = limit,
                 heat: Callable[[], int | None] = power.thermal_level, period: float = PERIOD_SECONDS, read_every: float = READ_SECONDS) -> None:
        self.reader, self.most, self.heat, self.period, self.read_every = reader, most, heat, period, read_every
        self.share = 1.0
        self._end = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self, process: subprocess.Popen) -> None:
        self.stop()
        self.share, self._end = 1.0, threading.Event()
        self._thread = threading.Thread(target=self._pace, args=(process, self._end), daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Returns once the process runs freely again. A paused process would not hear a request to end."""
        self._end.set()
        if self._thread:
            self._thread.join()
            self._thread = None

    def _next(self) -> float:
        """The share after one more reading. One that is missing changes nothing: a limit is saved only where the machine can be
        measured, so the sensor only failed once, and full speed would heat a Mac that was being kept cool."""
        if (most := self.most()) is None:
            return 1.0
        if most == COOL:
            return self.share if (heat := self.heat()) is None else cooler_share(self.share, heat)
        watts = (self.reader() or {}).get("watts")
        return next_share(self.share, watts, most) if watts else self.share

    def _pace(self, process: subprocess.Popen, end: threading.Event) -> None:
        since_read = 0.0
        while not end.wait(self.period * self.share):
            if process.poll() is not None:       # ended: its number may belong to another program soon
                return
            if self.share < 1.0:
                try:
                    if heard := group_signal.send(process.pid, signal.SIGSTOP):
                        end.wait(self.period * (1 - self.share))
                finally:
                    group_signal.send(process.pid, signal.SIGCONT)
                if not heard:                    # it ended just now: nothing left to pace
                    self.share = 1.0
                    return
            since_read += self.period
            if since_read >= self.read_every:
                since_read = 0.0
                self.share = self._next()


GOVERNOR = Governor()
