"""What the page shows while a model plans a project. The plan comes as one long reply of several minutes, and without this
nobody could tell a model at work from one that hangs."""
from __future__ import annotations

import re
import time

from backend import BACKEND

WAITING = "waiting for the model"
LOADING = {"loading": "loading the model into memory", "warming": "the model is loaded and warms up"}
_TITLE = re.compile(r'"title"\s*:\s*"((?:[^"\\]|\\.)+)"')


class PlanWatch:
    def __init__(self) -> None:
        self.started = self.heard = time.time()
        self.doing = "looking at the folder"
        self.reply = ""

    def say(self, doing: str) -> None:
        self.doing, self.heard = doing, time.time()

    def read(self, done: int, total: int, _seconds: float) -> None:
        self.say(f"reading the goal and the code, {100 * done // total}% of {total:,} tokens" if total > 0 else "reading the goal and the code")

    def ask(self, doing: str) -> None:
        """A new reply begins. What came of the last one was not usable."""
        self.reply = ""
        self.say(doing)

    def wrote(self, piece: str) -> None:
        self.reply += piece
        self.say(f"writing the plan, {len(self.reply.split()):,} words so far")

    def shown(self) -> dict:
        """What it does, for how long, since when nothing came, and the milestones it has named."""
        now = time.time()
        doing = LOADING.get(BACKEND.state, self.doing) if self.doing == WAITING else self.doing
        return {"doing": doing, "seconds": int(now - self.started), "quiet": int(now - self.heard), "titles": _TITLE.findall(self.reply)}
