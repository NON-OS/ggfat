"""Trimming keeps the rules, the task, what the user wrote and the newest result: server/context.py against formal/NonosFormal/Fit.lean.

The real `fit` trims conversations that grow step by step, as in the agent loop, so most of them were trimmed before.
"""

import copy
import itertools
import json
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import throwaway  # noqa: F401  first: it points the server at throwaway folders
import context
import prompts
from lean_model import verdicts

LINE = 16 + len(context.DROPPED.format(n=""))


def chars(m):
    return len(str(m.get("content") or "")) + 16 + sum(len(c["function"]["arguments"]) + 32 for c in m.get("tool_calls") or [])


def described(m):
    """A message for the model, and the three texts it can have: as it is, cut to head and tail, cut to a stub."""
    forms = [copy.deepcopy(m) for _ in range(3)]
    context._cut_message(forms[1], context.shrink)
    context._cut_message(forms[2], context._stub)
    text = str(m.get("content") or "")
    if gone := context.DROPPED_MARK.match(text):
        return f"g:{chars(m)}:{gone[1]}:0", forms
    role = "r" if m["role"] == "tool" else "c" if m.get("tool_calls") else "u" if text.startswith("Message from the user") else "o"
    return ":".join([role, *(str(chars(f)) for f in forms)]), forms


class Fit(unittest.TestCase):
    def conversation(self, rng):
        def text(most):
            return "".join(rng.choices("abc \n\"\\é", k=rng.choice([rng.randrange(60), rng.randrange(400), rng.randrange(most)])))
        msgs = [{"role": "system", "content": text(3000)}, *({"role": "user", "content": text(2000)} for _ in range(rng.choice([1, 1, 2])))]
        yield msgs, len(msgs)
        talk = rng.choice([1, 1, 3])           # in some of them the newest result is a long way back
        for n in range(rng.randint(5, 30)):
            what = 1 - rng.random() / talk if n > 4 else rng.random()
            if what < 0.7:
                args = {"path": f"{n}.py", "content": text(6000)} if rng.random() < 0.3 else {"path": f"{n}.py", "start": n}
                msgs.append({"role": "assistant", "content": text(300), "tool_calls": [{"id": f"c{n}", "function": {"name": "x", "arguments": json.dumps(args)}}]})
                msgs.append({"role": "tool", "tool_call_id": f"c{n}", "content": text(9000)})
            elif what < 0.8:
                msgs.append({"role": "user", "content": prompts.USER_SAID.format(text=text(500))})
            else:
                msgs.append({"role": rng.choice(["assistant", "user"]), "content": text(800)})
            yield msgs, None

    def test_the_same_messages_stay_as_in_the_model(self):
        rng = random.Random(20270108)
        cases, real, seen = [], [], dict.fromkeys(("taken out", "newest cut", "stub"), 0)
        for _ in range(120):
            ctx = rng.choice([3000, 5000, 8192, 16384])
            keep = 0
            for msgs, first in self.conversation(rng):
                keep = first or keep
                before, described_all = list(msgs), [described(m) for m in msgs]
                context.fit(msgs, ctx, keep=keep)
                place = {id(m): i for i, m in enumerate(before)}
                left = []
                for m in msgs:
                    if gone := context.DROPPED_MARK.match(str(m["content"])):
                        left.append("+" + gone[1])
                    else:
                        i = place[id(m)]
                        left.append(f"{i}:{described_all[i][1].index(m)}")
                cases.append(f"F {ctx - context.reply_room(ctx) - 1200} {LINE} {keep} {','.join(d for d, _ in described_all)}")
                real.append(",".join(left))
                seen["taken out"] += "+" in real[-1]
                seen["stub"] += ":2" in real[-1]
                seen["newest cut"] += before[-1]["role"] == "tool" and left[-1].endswith(":1")
                for a, b in itertools.pairwise(msgs):          # a result without its call makes the engine refuse everything
                    self.assertEqual(b["role"] == "tool", bool(a.get("tool_calls")), real[-1])
        for case, got, lean in zip(cases, real, verdicts(cases), strict=True):
            self.assertEqual(got, lean, case[:1500])
        self.assertGreater(min(seen.values()), 20, seen)


if __name__ == "__main__":
    unittest.main()
