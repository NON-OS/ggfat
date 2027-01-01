"""Takes a model's own repeated replies out of its conversation.

A model goes on as the text before it went. On 1 January the 35B had its report written, said "the one call: report DONE", and sent
its old plan instead, 20 times to the letter. Each copy made the next one more likely, and no advice got through between them."""
from __future__ import annotations

TELL_NOTHING = ("plan", "note")  # their answers hold nothing the model needs again


def _said(message: dict) -> tuple | None:
    """What a reply with a tool call says, whatever number the call has. None for every other message."""
    calls = message.get("tool_calls")
    if message["role"] != "assistant" or not calls:
        return None
    return message.get("content") or "", *((c["function"]["name"], c["function"]["arguments"]) for c in calls)


def _last_ones(msgs: list[dict]) -> list[int]:
    """Where the replies at the end stand that are the same to the letter, the newest first."""
    found: list[int] = []
    for n in range(len(msgs) - 1, -1, -1):
        if msgs[n]["role"] == "assistant":
            if (said := _said(msgs[n])) is None or (found and said != _said(msgs[found[0]])):
                break
            found.append(n)
    return found


def forget(msgs: list[dict], fewest: int) -> int:
    """Removes `fewest` or more copies with their answers, and returns how many: a model that said less of the same may still turn by
    itself, and then its conversation stays as it is. The first stays when its answer tells something. What the user
    and GGFAT said in between stays too."""
    found = _last_ones(msgs)
    if len(found) < max(fewest, 2):
        return 0
    if msgs[found[-1]]["tool_calls"][0]["function"]["name"] not in TELL_NOTHING:
        found.pop()
    gone = {call["id"] for n in found for call in msgs[n]["tool_calls"]}
    first = found[-1]
    msgs[first:] = [m for m in msgs[first:] if _said(m) is None or not gone & {c["id"] for c in m["tool_calls"]}]
    msgs[first:] = [m for m in msgs[first:] if m["role"] != "tool" or m.get("tool_call_id") not in gone]
    return len(found)
