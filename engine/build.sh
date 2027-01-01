#!/usr/bin/env bash
# Builds the NØNOS engine: llama.cpp with fast expert reads for models bigger than your RAM.
#
# Mixture-of-experts models keep most of their weights on the SSD. When the experts a token
# needs are not in memory, stock llama.cpp copies them out of the memory-mapped file, one page
# fault at a time (about 0.2 GB/s on an M5). This patch reads them with parallel direct reads
# straight into the GPU's shared memory instead (about 7 GB/s from the same SSD).
#
# Measured on a MacBook Air M5, 24 GB, Qwen3.8-Flash-Next (125B MoE + 51B n-gram table):
#   stock     3.6 to 5.1 tok/s writing,  2.5 tok/s reading the prompt
#   patched  10.8 to 11.7 tok/s writing, 15.6 to 20.3 tok/s reading the prompt
#   + 10 GB cache, MTP draft, no residency sets: 16.1 to 16.7 tok/s
#
# Usage: engine/build.sh [--tor]  builds into ~/local-ai/engine/bin/llama-server
# Needs git, cmake, ninja and:
#   macOS   Xcode Command Line Tools, Apple Silicon (brew install cmake ninja)
#   Linux   a C++ compiler; CUDA (nvcc) or the Vulkan SDK (glslc, libvulkan-dev, spirv-headers) for a GPU.
#           Without a GPU it builds for the processor alone.
#           Windows: the same inside WSL2.
set -euo pipefail

COMMIT=1579b02545274244eb159d204218d8dfab37baf0                      # llama.cpp 1.1.1, the version the patch is written for
HERE=$(cd "$(dirname "$0")" && pwd)
OS=$(uname -s)
HOME_DIR=${NONOS_LOCAL_HOME:-$HOME/local-ai}
SRC=$HOME_DIR/src/llama.cpp
OUT=$HOME_DIR/engine/bin

# Tor only (set in the dashboard) or --tor: fetch llama.cpp through Tor, never directly
git_net=()
if [[ ${1:-} == --tor || -e "$HOME_DIR/tor-only" || ${NONOS_LOCAL_TOR_ONLY:-} == 1 ]]; then
  nc -z 127.0.0.1 9050 || { echo "Tor only is on but Tor is not running: brew services start tor"; exit 1; }
  git_net=(-c http.proxy=socks5h://127.0.0.1:9050 -c https.proxy=socks5h://127.0.0.1:9050)
  # anything else in the build that reaches the network (cmake downloads) goes through Tor as well
  export ALL_PROXY=socks5h://127.0.0.1:9050 HTTPS_PROXY=socks5h://127.0.0.1:9050 https_proxy=socks5h://127.0.0.1:9050
  echo "fetching through Tor"
fi

for tool in git cmake ninja; do
  command -v $tool >/dev/null || { echo "missing $tool: install git, cmake and ninja"; exit 1; }
done
case $OS in
  Darwin) [[ $(uname -m) == arm64 ]] || { echo "on a Mac this needs Apple Silicon"; exit 1; } ;;
  Linux) ;;
  *) echo "not supported on $OS (on Windows, use WSL2)"; exit 1 ;;
esac

if [[ ! -d "$SRC/.git" ]]; then
  mkdir -p "$(dirname "$SRC")"
  git ${git_net[@]+"${git_net[@]}"} clone --filter=blob:none https://github.com/ggml-org/llama.cpp.git "$SRC"
fi
cd "$SRC"
git cat-file -e "$COMMIT^{commit}" 2>/dev/null || git ${git_net[@]+"${git_net[@]}"} fetch -q origin "$COMMIT"

# llama.cpp as published. The checkout leaves files that the patch added, and then the patch does not apply a second time
as_published() {
  git checkout -q --force $COMMIT
  git apply --summary "$HERE/moe-fast-read.patch" | sed -n 's/^ create mode [0-9]* //p' | while IFS= read -r added; do rm -f -- "$added"; done
}
as_published
git apply --check "$HERE/moe-fast-read.patch"
git apply "$HERE/moe-fast-read.patch"

if [[ $OS == Darwin ]]; then
  # The newest SDK that ships with the Command Line Tools can be ahead of the OS and fail to link.
  # Use the SDK that matches this macOS when there is one.
  os=$(sw_vers -productVersion | cut -d. -f1,2)
  sdk=$(ls -d /Library/Developer/CommandLineTools/SDKs/MacOSX[0-9]*.[0-9]*.sdk 2>/dev/null |
    sed -E 's/.*MacOSX([0-9]+)\.([0-9]+)\.sdk/\1 \2 &/' |
    awk -v os=$os 'BEGIN { split(os, v, ".") } $1 < v[1] || ($1 == v[1] && $2 <= v[2])' |
    sort -k1,1n -k2,2n | tail -1 | cut -d' ' -f3)
  [[ -n $sdk ]] || sdk=$(xcrun --show-sdk-path)
  export SDKROOT=$sdk
  gpu=(-DCMAKE_OSX_SYSROOT=$sdk -DGGML_METAL=ON -DGGML_METAL_EMBED_LIBRARY=ON)
  jobs=$(sysctl -n hw.perflevel0.physicalcpu)
else
  jobs=$(nproc)
  if command -v nvcc >/dev/null; then gpu=(-DGGML_CUDA=ON); echo "GPU: CUDA"
  elif command -v glslc >/dev/null; then gpu=(-DGGML_VULKAN=ON); echo "GPU: Vulkan"
  else
    gpu=()
    echo "no nvcc and no glslc: building for the processor only. Models that fit in memory run;"
    echo "the ones streamed from the SSD need a GPU for their expert cache. To build for one on Debian and Ubuntu:"
    echo "sudo apt install glslc libvulkan-dev spirv-headers, then run this again"
  fi
fi

# cmake refuses a build folder made under another path, as when the home folder has moved
cache=build/CMakeCache.txt
if [[ -f $cache ]] && ! grep -qxF "CMAKE_HOME_DIRECTORY:INTERNAL=$(pwd -P)" "$cache"; then
  echo "the build folder was made somewhere else: starting it afresh"
  rm -rf build
fi

# the engine runs with --no-webui: never download llama.cpp's prebuilt chat UI at build time
cmake -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=Release ${gpu[@]+"${gpu[@]}"} \
  -DLLAMA_CURL=OFF -DLLAMA_OPENSSL=OFF \
  -DBUILD_SHARED_LIBS=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_USE_PREBUILT_UI=OFF -DLLAMA_BUILD_UI=OFF
cmake --build build --target llama-server -j "$jobs"

mkdir -p "$OUT"
# the engine you had stays next to it: to go back, copy llama-server.previous over llama-server
[[ ! -f $OUT/llama-server ]] || cp "$OUT/llama-server" "$OUT/llama-server.previous"
cp build/bin/llama-server "$OUT/llama-server.new"
mv -f "$OUT/llama-server.new" "$OUT/llama-server"      # a model that is running keeps the file it started from
# lighter writes the tables that stay in memory in a lighter format, rows_bench times reading the one that stays on the SSD.
# ggml uses OpenMP where cmake found it
openmp=$(sed -n 's/^OpenMP_CXX_FLAGS:STRING=//p' build/CMakeCache.txt)
[[ $openmp == -* ]] || openmp=
for tool in lighter rows_bench; do
  # shellcheck disable=SC2086
  c++ -std=c++17 -O2 $openmp "$HERE/$tool.cpp" -I ggml/include -I src "$(find build -name libggml-base.a)" -lpthread -o "$OUT/$tool"
done
if [[ $OS == Darwin ]]; then      # for `ggfat speed --gpu`
  clang++ -std=c++17 -O2 "$HERE/skip_bench.cpp" -I ggml/include $(find build -name 'libggml*.a') \
    -framework Foundation -framework Metal -framework MetalKit -framework Accelerate -o "$OUT/skip_bench"
fi
as_published      # leave the clone clean; the patch lives in this repo
echo "built $OUT/llama-server"
