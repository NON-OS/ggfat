"""What was fastest on this computer, measured by `ggfat speed` and switched on with `--use`.

The way of drafting replaces only that part of a model's settings, and only while the helper model it needs is still
there. The switches of the engine change its speed and never an answer, except LEAN and NEED."""
from __future__ import annotations

import json
from pathlib import Path

import safe_write
from config import HOME, log

FILE = HOME / "tuned.json"
UNPACK = "LLAMA_METAL_IQ"          # adds up in another order, so the last digits differ
JOINT = "LLAMA_SPEC_JOINT"        # the helper stops guessing where the chance that all of its guess is right falls below this
COPY = "LLAMA_SPEC_COPY"          # text of the prompt is copied on after a change, and a copy gets longer while it is right
WORDS = "LLAMA_DRAFT_VOCAB"        # the model's own draft heads look for their guess among the first words of the vocabulary only
SWITCHES = ("LLAMA_MOE_DIRECT_MAPS", "LLAMA_METAL_SPIN_US", "LLAMA_MOE_ALIGNED_READ", "LLAMA_MOE_FAST_READ_KB",
            "LLAMA_MOE_ZERO_ONCE", "LLAMA_MOE_EARLY", "LLAMA_METAL_CHUNK", "LLAMA_MOE_QUEUE", UNPACK, JOINT, COPY, WORDS)
LEAN = "LLAMA_MOE_ROUTE_BIAS"      # leans toward experts already in memory. It changes some words, so only the user switches it on

NEED = "LLAMA_MOE_ROUTE_NEED"      # the other way to lean: an expert is read only when the pass gives it this much weight in all
PROTECT = "LLAMA_MOE_ROUTE_PROTECT"   # and this many of the first choices for every token are never changed


def without_drafting(command: list[str]) -> list[str]:
    out, skip = [], False
    for part in command:
        if skip:
            skip = False
        elif part in ("-md", "--model-draft") or (part.startswith("--spec-") and part != "--spec-draft-n-ubatch"):      # that one is about memory, for any helper
            skip = True
        else:
            out.append(part)
    return out


def _all() -> dict:
    try:
        kept = json.loads(FILE.read_text())
        return kept if isinstance(kept, dict) else {}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        log(f"tuned.json is not readable, so the normal settings are used: {type(e).__name__}")
        return {}


def drafting(key: str) -> list[str] | None:
    """The measured drafting arguments for a model, or None to use its normal ones."""
    args = (_all().get(key) or {}).get("args")
    if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
        return None
    if "-md" in args[:-1] and not Path(args[args.index("-md") + 1]).is_file():
        return None
    return args


def switches(key: str) -> dict[str, str]:
    """The measured engine switches for a model, only ones GGFAT knows."""
    env = (_all().get(key) or {}).get("env")
    return {k: v for k, v in env.items() if k in (*SWITCHES, LEAN, PROTECT, NEED) and isinstance(v, str)} if isinstance(env, dict) else {}


def keep(key: str, tok_s: float, was: float, **what) -> None:
    """Keeps `args` (drafting) or `env` (switches) for a model, and leaves the other one as it was."""
    now = _all()
    safe_write.write(FILE, json.dumps({**now, key: {**(now.get(key) or {}), **what, "tok_s": round(tok_s, 1), "was": round(was, 1)}}, indent=1))


def reset() -> None:
    FILE.unlink(missing_ok=True)
