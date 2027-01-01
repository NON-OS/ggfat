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


def class_code(source: Path) -> str:
    """What src/llama-moe-cache.cpp puts between the class and struct impl, as far as a graph that runs needs it."""
    path = source / "src" / "llama-moe-cache.cpp"
    heads = ["int32_t llama_moe_cache::early_top(", "bool llama_moe_cache::copy(", "bool llama_moe_cache::take_ahead(",
             "void llama_moe_cache::read_ahead(", "int64_t llama_moe_cache::copy_experts("]
    return "llama_moe_cache::~llama_moe_cache() = default;\n" + "".join(engine_code.function(path, h) for h in heads)


def lending_code(source: Path) -> dict:
    """The pieces of src/llama-context.cpp and .h that lend the memory of the cache to a long prompt."""
    code, head = source / "src" / "llama-context.cpp", source / "src" / "llama-context.h"
    return {"state": engine_code.passage(head, "    struct {\n        uint32_t chunk = 0; // 0: off", "} reading;"),
            "start": engine_code.passage(code, "        if (cparams.moe_cache_size > 0) {\n            moe_cache = std::make_unique", "\n        }\n\n        sched_reserve();"),
            "switch": engine_code.passage(code, "    if (cparams.moe_cache_size > 0 && !moe_cache) {", "\n    }\n")
            + engine_code.passage(code, "    if (reading.chunk > 0) {\n        // the last chunks", "\n    }\n"),
            "stopped": engine_code.passage(code, "            if (status == GGML_STATUS_ABORTED && moe_cache) {", "\n            }\n"),
            "change": "".join(engine_code.function(code, f) for f in ("void llama_context::set_reading(bool on) {", "void llama_context::new_moe_cache(bool on) {"))}


def write(source: Path, into: Path, **instead):
    (into / "moe_cache_impl.inc").write_text(cache_code(source, **instead))
    (into / "ggml-version.h").write_text(VERSION)
