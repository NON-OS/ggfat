#!/usr/bin/env python3
"""Records which experts a mixture-of-experts model uses, for a model that fits neither the memory nor the disk.

    research/stream/record.py OWNER/REPO FIRST_SHARD.gguf OUT_FOLDER TOKENS TEXT_FILE...

Every text is cut to TOKENS tokens. The weights come from Hugging Face while the model runs, one layer at a time, so
this asks for a download as big as the model without its lookup table. Writes OUT_FOLDER/TEXT-N.trace for
N = 1, 2 and 4 tokens per pass, ready for research/eviction/replay.sh. LLAMA_SRC is a built llama.cpp."""
from __future__ import annotations

import os
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from feed import Feed

TOKENS_PER_PASS = (1, 2, 4)
NO_BUDGET = bytes(5 * 8 + 4)                # fields of the trace header that a replay does not read
HERE = Path(__file__).resolve().parent


def build(source: Path, out: Path) -> Path:
    """The walker, linked with that llama.cpp. CalledProcessError when it does not compile."""
    libraries = sorted((source / "build").rglob("*.a"))
    wanted = [p for p in libraries if p.name.startswith(("libllama.a", "libggml", "libvendor-hash"))]
    vulkan = ["-lvulkan"] if any("vulkan" in p.name for p in wanted) else []
    subprocess.run([os.environ.get("CXX", "c++"), "-O2", "-std=c++17", f"-I{source}/include", f"-I{source}/ggml/include",
                    str(HERE / "walk.cpp"), str(HERE / "parent.cpp"), "-Wl,--start-group", *map(str, wanted),
                    "-Wl,--end-group", *vulkan, "-lpthread", "-ldl", "-lgomp", "-o", str(out)], check=True)
    return out


def serve(walker: subprocess.Popen, feed: Feed) -> None:
    """Answers the walker's requests until it ends."""
    pages, shard_of = [], {str(path.resolve()): shard for shard, path in enumerate(feed.paths)}
    for line in walker.stdout:
        word, _, rest = line.rstrip("\n").partition(" ")
        if word == "page":
            offset, length, path = rest.split(" ", 2)
            pages.append((shard_of[path], int(offset), int(length)))
            continue
        began = time.time()
        if word == "layer":
            feed.get_layer(int(rest))
        elif word == "go":
            feed.get_pages(pages)
        else:
            raise ValueError(f"the walker said {line!r}")
        print(f"{word} {rest or len(pages)}: waited {time.time() - began:.1f} s", flush=True)
        walker.stdin.write(".")
        walker.stdin.flush()


def read_choices(path: Path) -> dict[int, tuple[int, list[tuple[int, ...]]]]:
    """Layer -> (experts per token, one tuple of experts per token)."""
    data, at, layers = path.read_bytes(), 0, {}
    while at < len(data):
        layer, used, tokens = struct.unpack_from("<3i", data, at)
        ids = struct.unpack_from(f"<{used * tokens}i", data, at + 12)
        layers[layer] = used, [ids[i:i + used] for i in range(0, len(ids), used)]
        at += 12 + 4 * len(ids)
    return layers


def write_trace(out: Path, layers: dict, together: int, experts: int) -> None:
    """One text's choices in the engine's trace format, `together` tokens per pass."""
    used, tokens = next((used, len(choices)) for used, choices in layers.values())
    with open(out, "wb") as f:
        f.write(b"MCT1" + struct.pack(f"<6I{len(layers)}I", max(layers) + 1, used, 1, 0, experts, len(layers), *sorted(layers)))
        f.write(NO_BUDGET)
        for token in range(0, tokens - together + 1, together):
            for layer in sorted(layers):
                ids = [e for choice in layers[layer][1][token:token + together] for e in choice]
                f.write(struct.pack(f"<3i{len(ids)}i", layer, used, len(ids), *ids))


def main(argv: list[str]) -> int:
    if len(argv) < 5 or not argv[3].isdigit():
        print(__doc__, file=sys.stderr)
        return 2
    (repo, file), out, tokens, texts = argv[:2], Path(argv[2]), int(argv[3]), [Path(t) for t in argv[4:]]
    source = Path(os.environ.get("LLAMA_SRC", Path.home() / "local-ai/src/llama.cpp"))
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as work:
        walk = build(source, Path(work) / "walk")
        feed = Feed(repo, file, Path(work) / "model")
        print(f"weights every token needs: {feed.get_always() / 1e9:.1f} GB", flush=True)
        ids = Path(work) / "choices.ids"
        command = [str(walk), str(feed.paths[0].resolve()), str(ids), str(tokens), *map(str, texts)]
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as walker:
            serve(walker, feed)
        if walker.returncode:
            return 1
        layers = read_choices(ids)
        for number, text in enumerate(texts):
            mine = {layer: (used, choices[number * tokens:(number + 1) * tokens]) for layer, (used, choices) in layers.items()}
            for together in TOKENS_PER_PASS:
                write_trace(out / f"{text.stem}-{together}.trace", mine, together, feed.expert_count)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
