"""Starts a model that goes round in circles again, with its task, what it changed and what fails, and nothing of how it got there.

A model goes on as the text before it went. On 2 January the 35B sent one edit that changed nothing 14 times while the failing test
stood in front of it. Asked again at that point it never got out, in 12 of 12 tries, with thinking or advice. After a start like this
it named the cause in each of the 6 tries where it thought or was asked to write it down."""
from __future__ import annotations

from prompts import FRESH_START, REPORT_FROM_CHANGES, USER_SAID
from safety import fence, redact

_SAID = USER_SAID.split("{", 1)[0]


def report_request(task: str, changes: str, verified: str) -> list[dict]:
    """A short conversation of its own that asks for the report a model never gave: inside its circle it would only repeat itself."""
    return [{"role": "user", "content": REPORT_FROM_CHANGES.format(task=task, changes=fence("diff", "", redact(changes)[0]), tests=verified)}]


def begin(msgs: list[dict], keep: int, changes: str, told: str) -> None:
    """Keeps the first `keep` messages and every word of the user, and puts the state of the work in place of the rest."""
    said = [m for m in msgs[keep:] if m["role"] == "user" and str(m["content"]).startswith(_SAID)]
    state = FRESH_START.format(changes=fence("diff", "", redact(changes)[0]))
    msgs[keep:] = [*said, {"role": "user", "content": f"{state}\n\n{told}"}]
