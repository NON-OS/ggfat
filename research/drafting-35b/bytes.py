"""What one pass of the 35B has to move out of memory, from the header of its file. python3 bytes.py model.gguf"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "server"))
import gguf_header

GB_S = 153                     # what Apple gives for the M5
PASS_MS = 26.4                 # one token on the M5 without guesses, 37.9 tok/s
ROWS = ("token_embd", "per_layer_token_embd")      # a pass takes a few rows out of these, not the whole table
# the linear layers keep a state of their own, read and written in every pass: 32 heads of 128 x 128 numbers of 4 bytes
STATE = 2 * 32 * 128 * 128 * 4


def tensors(path: Path) -> tuple[dict, list[dict]]:
    with path.open("rb") as f:
        def read(at: int, count: int) -> bytes:
            f.seek(at)
            return f.read(count)
        return gguf_header.read_header(read, path.stat().st_size)


def moved(settings: dict, found: list[dict]) -> dict[str, float]:
    """MB for a pass of one token, by part. The draft head is the last block and has a part of its own."""
    last = settings["qwen4exp.block_count"] - settings["qwen4exp.nextn_predict_layers"]
    share = settings["qwen4exp.expert_used_count"] / settings["qwen4exp.expert_count"]
    parts = dict.fromkeys(("experts", "attention and linear layers", "hyper-connections", "the rest of the layers", "output", "state of the linear layers", "draft head, per guess"), 0.0)
    for t in found:
        name, size = t["name"], t["bytes"] / 1e6
        block = re.match(r"blk\.(\d+)\.(.*)", name)
        if name.split(".")[0] in ROWS:
            continue
        if "_exps" in name:
            size *= share
        if block and int(block[1]) >= last:
            parts["draft head, per guess"] += size
        elif "_exps" in name:
            parts["experts"] += size
        elif not block:
            parts["output"] += size
        elif block[2].startswith("hc_"):
            parts["hyper-connections"] += size
        elif block[2].startswith(("attn", "ssm", "indexer")):
            parts["attention and linear layers"] += size
        else:
            parts["the rest of the layers"] += size
    parts["draft head, per guess"] += sum(t["bytes"] for t in found if t["name"] == "output.weight") / 1e6       # it writes through the same output
    parts["state of the linear layers"] = sum(settings["qwen4exp.attention.recurrent_layers"][:last]) * STATE / 1e6
    return parts


def main() -> None:
    parts = moved(*tensors(Path(sys.argv[1])))
    guess, once = parts.pop("draft head, per guess"), sum(parts.values())
    for name, size in parts.items():
        print(f"{name:30}{size:8.0f} MB")
    print(f"{'one token':30}{once:8.0f} MB, {once / GB_S:.1f} ms at {GB_S} GB/s; measured {PASS_MS} ms, {100 * once / GB_S / PASS_MS:.0f}% of it")
    print(f"{'each token more, at most':30}{parts['experts']:8.0f} MB, {parts['experts'] / GB_S:.1f} ms (its experts, if it shares none)")
    print(f"{'each guess of the draft head':30}{guess:8.0f} MB, {guess / GB_S:.1f} ms")


if __name__ == "__main__":
    main()
