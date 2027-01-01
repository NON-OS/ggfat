"""What one pass of each model in the catalog moves out of the memory at the very least, from the headers of the published files.

    python3 tests/model_sizes.py        reads the headers from Hugging Face again and writes model_sizes.json

Left out is what a pass may do without: the lookup tables and the table of words, of which a token needs one row, and the
layers that only guess ahead.
"""

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import throwaway  # noqa: F401  first: it points the server at throwaway folders
import gguf_source
from gguf_header import read_header
from model_fit import TABLE_NAMES

SIZES = Path(__file__).with_name("model_sizes.json")
CATALOG = json.loads((Path(__file__).resolve().parent.parent / "server" / "catalog.json").read_text())


def least_moved(sources):
    """Bytes of the weights that one token needs."""
    settings, tensors = {}, {}
    for read, size in sources:
        known, listed = read_header(read, size)
        settings.update(known)
        tensors.update((t["name"], t["bytes"]) for t in listed)

    def setting(name):
        return settings.get(f"{settings['general.architecture']}.{name}", 0)
    guessing = setting("block_count") - setting("nextn_predict_layers") if setting("nextn_predict_layers") else 1 << 30
    always = experts = 0
    for name, size in tensors.items():
        layer = re.match(r"blk\.(\d+)\.", name)
        if layer and int(layer[1]) >= guessing:
            continue
        if layer and "_exps" in name:
            experts += size
        elif not TABLE_NAMES.search(name) and not (name == "token_embd.weight" and "output.weight" in tensors):
            always += size
    return always + (experts * setting("expert_used_count") // setting("expert_count") if experts else 0)


def main():
    sizes = {}
    for model in CATALOG["models"]:
        first = model.get("file") or model["files"][0]["name"]
        sources = gguf_source.open_repo(model["repo"], first)
        sizes[model["id"]] = {"file": first, "file_bytes": [size for _, size in sources], "pass_bytes": least_moved(sources)}
        print(model["id"], sizes[model["id"]]["pass_bytes"])
    SIZES.write_text(json.dumps(sizes, indent=1) + "\n")


if __name__ == "__main__":
    main()
