#!/usr/bin/env bash
# What a short prompt costs on the SSD when its experts stay in the cache, and when they do not.
#
#   research/short-prompts/replay.sh picks.bin 256 0.29     a file of picks.cpp, the experts of a layer, and the share the cache holds
#
# The cache code is cut out of a patched llama.cpp, so this measures what ships, not a copy of it.
set -euo pipefail
SRC=${LLAMA_SRC:-${NONOS_LOCAL_HOME:-$HOME/local-ai}/src/llama.cpp}
HERE=$(cd "$(dirname "$0")" && pwd)
[ $# -eq 3 ] || { sed -n '2,6p' "$0" | sed 's/^# \{0,1\}//'; exit 1; }
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
COMMIT=1579b0254
git -C "$SRC" show "$COMMIT:src/llama-moe-cache.cpp" > "$TMP/llama-moe-cache.cpp"
mkdir -p "$TMP/src"; mv "$TMP/llama-moe-cache.cpp" "$TMP/src/"
(cd "$TMP" && git init -q . && git apply --include=src/llama-moe-cache.cpp "$HERE/../../engine/moe-fast-read.patch")
F=$TMP/src/llama-moe-cache.cpp
{
  cat <<'H'
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <vector>
#define GGML_ASSERT(x) do { if (!(x)) { fprintf(stderr, "assert %s\n", #x); abort(); } } while (0)
#define GGML_ABORT(...) do { fprintf(stderr, __VA_ARGS__); abort(); } while (0)
H
  sed -n '/^static bool moe_follow_enabled/,/^}/p' "$F"
  sed -n '/^struct moe_cache_lru {/,/^};/p' "$F"
  cat "$HERE/replay_main.cpp"
} > "$TMP/replay.cpp"
"${CXX:-c++}" -O2 -std=c++17 -o "$TMP/replay" "$TMP/replay.cpp"
"$TMP/replay" "$@"
