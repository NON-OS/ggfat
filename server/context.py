"""Keep an agent conversation inside the model's context window.

A long job adds a file or a test log at every step, and the server refuses a request bigger than its
context. Before each call the conversation is fitted: the system prompt, the task and the latest steps
stay whole, and older tool results, and the files the model wrote in older calls, shrink to their first and
last lines, oldest first.
"""
from __future__ import annotations

import json
import re

CHARS_PER_TOKEN = 3.2   # measured on code and logs with the Qwen tokenizers; errs on the side of more tokens
KEEP_LAST = 6           # the most recent messages are never shrunk
REPLY_ROOM = 4096       # tokens kept free for the model's own reply and tool call, on a context that has them to spare
SHRUNK_HEAD, SHRUNK_TAIL = 600, 400
REFIT = 0.6             # once over the budget, shrink to this share of it, so the next steps only append


def model_ctx(spec: dict, default: int = 32768) -> int:
    args = spec.get("args", [])
    if "-c" in args:
        try:
            return int(args[args.index("-c") + 1])
        except (IndexError, ValueError):
            pass
    return default


def reply_room(ctx: int) -> int:
    return min(REPLY_ROOM, ctx * 3 // 16)


def tokens(msgs: list[dict]) -> int:
    chars = 0
    for m in msgs:
        chars += len(str(m.get("content") or "")) + len(m.get("reasoning_content") or "") + 16
        for call in m.get("tool_calls") or []:
            chars += len(str(call.get("function", {}).get("arguments", ""))) + 32
    return int(chars / CHARS_PER_TOKEN) + 1


def shrink(text: str) -> str:
    if len(text) <= SHRUNK_HEAD + SHRUNK_TAIL + 80:
        return text
    cut = len(text) - SHRUNK_HEAD - SHRUNK_TAIL
    return f"{text[:SHRUNK_HEAD]}\n[... {cut} characters of this older text trimmed to fit the context ...]\n{text[-SHRUNK_TAIL:]}"


TRIM_MARK = re.compile(r"\[\.\.\. \d+ characters of this older text trimmed to fit the context \.\.\.\]|"
                       r"\[older text removed to fit the context; it began: ")


def _cut_message(m: dict, cut) -> bool:
    """Shorten one tool result, or the long texts inside one tool call, in place. Whether anything got shorter."""
    def shorter(text):
        if not isinstance(text, str) or text.startswith(STUB):
            return text
        new = cut(text)
        return new if len(new) < len(text) else text

    if m.get("role") == "tool":
        old = str(m.get("content", ""))
        m["content"] = shorter(old)
        return m["content"] != old
    changed = bool(m.pop("reasoning_content", ""))          # what it thought goes first: the steps that came of it are still there
    for call in m.get("tool_calls") or []:
        fn = call["function"]
        try:
            args = json.loads(fn["arguments"] or "{}")
        except ValueError:
            continue
        new = {k: shorter(v) for k, v in args.items()} if isinstance(args, dict) else args
        if new != args:
            fn["arguments"] = json.dumps(new, ensure_ascii=False)
            changed = True
    return changed


def fit(msgs: list[dict], ctx: int, tools_tokens: int = 1200, keep: int = 2) -> int:
    """Shrink older tool results and calls in place until the request fits. Returns how many were shrunk.

    Once over the budget it shrinks down to REFIT of it, not just under it. The server reuses its
    cache for the unchanged start of the conversation, and any edit to an old message makes it
    read everything after that message again: on the 180B, 5000 tokens at 25 tok/s, over three
    minutes. Shrinking a little at every step would pay that at every step; this pays it once and
    leaves room for several steps that only append. The first `keep` messages are never touched."""
    limit = budget = ctx - reply_room(ctx) - tools_tokens
    if tokens(msgs) <= budget:
        return 0
    start = tokens(msgs[:keep])                         # never shrunk, so the goal is a share of what is left after it
    budget = start + int(max(0, budget - start) * REFIT)
    shrunk = 0
    # the plan and notes come after the newest result, which is the one the model is about to work with
    newest = next((i for i in range(len(msgs) - 1, keep - 1, -1) if msgs[i].get("role") == "tool"), len(msgs) - 1)
    # 1. oldest results shrink to head and tail; 2. then the recent ones, not yet the newest;
    # 3. then the older ones drop to a one-line stub: the model still sees which tool ran and when;
    # 4. then the oldest steps go altogether; 5. last, the newest result shrinks to head and tail too, rather than the
    # request being refused
    stages = ((msgs[keep:-KEEP_LAST], shrink, budget), (msgs[keep:newest], shrink, budget), (msgs[keep:newest], _stub, budget))
    for window, cut, goal in stages:                    # system prompt, what is known of the project, the task
        for m in window:
            if tokens(msgs) <= goal:
                return shrunk
            shrunk += _cut_message(m, cut)
    shrunk += _drop_oldest(msgs, keep, budget)
    for m in msgs[keep:]:
        if tokens(msgs) <= limit:
            break
        shrunk += _cut_message(m, shrink)
    return shrunk


DROPPED = "[{n} earlier messages of this task removed to fit the context. Files on disk are as those steps left them.]"
DROPPED_MARK = re.compile(r"\[(\d+) earlier messages of this task removed")


def _drop_oldest(msgs: list[dict], keep: int, goal: int) -> int:
    """Takes out the oldest steps, a call always together with its result, until the request fits. What the user wrote
    stays. One line says how many messages are gone."""
    if tokens(msgs) <= goal:
        return 0
    rest, before = msgs[keep:], 0
    if rest and (m := DROPPED_MARK.match(str(rest[0].get("content") or ""))):
        before = int(m[1])
        rest = rest[1:]
    kept, gone, i = [], 0, 0
    room = tokens(msgs[:keep]) + tokens(rest)
    while i < len(rest) - KEEP_LAST and room > goal:
        end = i + 1
        while end < len(rest) and rest[end].get("role") == "tool":
            end += 1
        if end > len(rest) - 2:                         # the newest step always stays
            break
        if str(rest[i].get("content") or "").startswith("Message from the user"):
            kept += rest[i:end]
        else:
            room -= tokens(rest[i:end])
            gone += end - i
        i = end
    if gone:
        msgs[keep:] = [{"role": "user", "content": DROPPED.format(n=before + gone)}, *kept, *rest[i:]]
    return gone


STUB = "[older text removed to fit the context"


def _stub(text: str) -> str:
    return f"{STUB}; it began: {text[:120]!r}]"


def result_cap(ctx: int, most: int = 20000) -> int:
    """Characters one tool result may hold: a third of the context, so a single result can never fill it."""
    return min(most, int(ctx * CHARS_PER_TOKEN / 3))


def cut_result(name: str, text: str, cap: int) -> str:
    """One tool result cut to `cap` characters, and it says so. A command keeps its end, where the errors are."""
    if len(text) <= cap:
        return text
    if name == "run":
        head = text[: cap // 4]
        return f"{head}\n[... {len(text) - cap} characters in the middle not shown ...]\n{text[-(cap - cap // 4):]}"
    body = text[:cap].rsplit("\n", 1)[0]
    last = re.findall(r"^ *(\d+)  ", body, re.M) if name == "read_file" else []
    return body + (f"\n[cut here: the lines after {last[-1]} do not fit. Read on with start={int(last[-1]) + 1}]" if last else
                   f"\n[cut here: {len(text) - len(body)} more characters do not fit]")


def shrink_budget(budget_ctx: int, over, ctx: int) -> int:
    """The context to fit against after the server refused a request as too long.

    fit() estimated the request at or under budget_ctx, but the server counted over.n_prompt tokens against
    a context of over.n_ctx. Scale the budget by how far the estimate was off, with 10% more margin, and
    never below a quarter of the real context."""
    n_ctx = over.n_ctx or ctx
    if over.n_prompt <= 0:
        return max(ctx // 4, int(budget_ctx * 0.7))
    return max(ctx // 4, min(int(budget_ctx * 0.7), int(budget_ctx * n_ctx / over.n_prompt * 0.9)))


NEAR = 0.7   # past this share of the budget, the estimate is checked against the engine's exact count


def calibrated(msgs: list[dict], ctx: int, count) -> int:
    """The context to fit against, corrected by the engine's exact token count once the conversation nears the limit.

    tokens() estimates from characters, and code, logs and the chat template can run denser than it assumes.
    count(msgs) returns the exact length of the rendered request, or None. If the estimate is low by some
    factor, the context fit() sees shrinks by the same factor, so its trimming lands where the server counts."""
    est = tokens(msgs)
    if est < NEAR * ctx:
        return ctx
    exact = count(msgs)
    if not exact or exact <= est:
        return ctx
    return max(ctx // 4, int(ctx * est / exact))
