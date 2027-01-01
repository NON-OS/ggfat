"""The engine's expert cache (src/llama-moe-cache.cpp) as one file that a test program can include."""

import re
from pathlib import Path

import engine_code

FILES = ["ggml/src/ggml.c", "ggml/src/ggml-threading.cpp", "src/llama-mmap.cpp", "src/llama-impl.cpp"]       # what it needs beside it
VERSION = "".join(f"#define GGML_{n}\n" for n in ('VERSION "test"', 'COMMIT "test"', "VERSION_MAJOR 1", "VERSION_MINOR 1", "VERSION_PATCH 1"))
AFTER = ["int32_t llama_moe_cache::route_protect() {", "float llama_moe_cache::route_need() {", "bool llama_moe_fast_upload("]


def cache_code(source: Path, instead: str = "    impl() {}\n") -> str:
    """The file up to the end of struct impl, word for word, with `instead` for the constructor, which needs a loaded model."""
    path = source / "src" / "llama-moe-cache.cpp"
    text = path.read_text()
    text = text[:text.index(impl := engine_code.function(path, "struct llama_moe_cache::impl {")) + len(impl)]
    text, n = re.subn(r"^    impl\(const llama_model & model.*?^    }\n", lambda _: instead, text, flags=re.M | re.S)
    if n != 1:
        raise AssertionError("the constructor of the cache was not found")
    return '#define private public\n#include "llama-moe-cache.h"\n' + text + "#undef private\n" + "".join(engine_code.function(path, h) for h in AFTER)


def write(source: Path, into: Path, **instead):
    (into / "moe_cache_impl.inc").write_text(cache_code(source, **instead))
    (into / "ggml-version.h").write_text(VERSION)
