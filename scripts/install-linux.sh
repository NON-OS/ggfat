#!/usr/bin/env bash
# Install what GGFAT needs on Linux. scripts/install.sh calls this; run that one.
#
#   - compiler, cmake, bubblewrap, Tor and Python from your distribution (asks for sudo)
#   - a Python environment in ~/local-ai/venv
#   - llama.cpp built for this processor and its GPU, if it has one (engine/build.sh)
#
# Models are a separate step: scripts/setup.sh
set -euo pipefail

HOME_DIR="${NONOS_LOCAL_HOME:-$HOME/local-ai}"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
BIN="$HOME/.local/bin"

say() { printf '\033[38;5;51m==>\033[0m %s\n' "$*"; }
die() { printf '\033[38;5;197mxx\033[0m %s\n' "$*"; exit 1; }

if command -v apt-get >/dev/null; then
  install=(apt-get install -y)
  packages=(build-essential cmake ninja-build git bubblewrap tor netcat-openbsd curl python3 python3-venv poppler-utils)
elif command -v dnf >/dev/null; then
  install=(dnf install -y)
  packages=(gcc-c++ cmake ninja-build git bubblewrap tor nmap-ncat curl python3 poppler-utils)
elif command -v pacman >/dev/null; then
  install=(pacman -S --needed --noconfirm)
  packages=(base-devel cmake ninja git bubblewrap tor openbsd-netcat curl python poppler)
else
  die "no apt, dnf or pacman here: install a C++ compiler, cmake, ninja, git, bubblewrap, tor, nc and Python 3.10, then run engine/build.sh"
fi

missing=()
for tool in g++ cmake ninja git bwrap tor nc curl python3 pdftotext; do command -v $tool >/dev/null || missing+=("$tool"); done
python3 -c 'import ensurepip' 2>/dev/null || missing+=("python3-venv")
if [ ${#missing[@]} -gt 0 ]; then
  say "Missing: ${missing[*]}. Installing: ${packages[*]}"
  sudo=(); [ "$(id -u)" = 0 ] || sudo=(sudo)
  if [ "${install[0]}" = apt-get ]; then          # a fresh system has no list of packages yet
    "${sudo[@]}" apt-get update -q || say "The list of packages could not be renewed. Trying with the one that is there."
  fi
  "${sudo[@]}" "${install[@]}" "${packages[@]}"
fi
python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' || die "Python 3.10 or newer is needed, this is $(python3 --version)"

say "Agent sandbox"
jail=1
bwrap --ro-bind / / --unshare-net true || {
  jail=0
  say "bubblewrap cannot make a sandbox here. The chat works, the agent will not run a command without one."
  if [ -e /proc/sys/kernel/apparmor_restrict_unprivileged_userns ]; then
    say "Ubuntu 23.10 and newer allow it per program. Allow it for bubblewrap, then run this again:"
    echo "    sudo cp '$REPO/scripts/apparmor-bwrap' /etc/apparmor.d/bwrap && sudo systemctl reload apparmor"
  else
    say "Your system has user namespaces switched off: switch them on, then run this again."
  fi
}

say "Python environment in $HOME_DIR/venv"
mkdir -p "$HOME_DIR/models" "$HOME_DIR/workspace"
python3 -m venv "$HOME_DIR/venv"
"$HOME_DIR/venv/bin/python" -m pip install -q --upgrade pip
"$HOME_DIR/venv/bin/python" -m pip install -q cryptography huggingface_hub "httpx[socks]"

say "llama.cpp, built for this machine"
NONOS_LOCAL_HOME="$HOME_DIR" "$REPO/engine/build.sh"

say "Commands in $BIN"
mkdir -p "$BIN"
for name in ggfat nonos-local; do ln -sf "$REPO/bin/$name" "$BIN/$name"; done   # the second is the old name
have=$(command -v llama-server || true)
if [ -z "$have" ] || [ "$have" = "$BIN/llama-server" ]; then ln -sf "$HOME_DIR/engine/bin/llama-server" "$BIN/llama-server"
else say "keeping your own $have"; fi
case ":$PATH:" in *":$BIN:"*) ;; *)
  profile="$HOME/.bashrc"; [ "$(basename "${SHELL:-bash}")" = zsh ] && profile="$HOME/.zshrc"
  grep -qsF 'export PATH="$HOME/.local/bin:$PATH"' "$profile" || echo 'export PATH="$HOME/.local/bin:$PATH"' >> "$profile"
  say "added ~/.local/bin to PATH in $profile (open a new terminal)";;
esac

if nc -z 127.0.0.1 9050 2>/dev/null; then say "Tor listening on 127.0.0.1:9050"
else say "Tor is installed but not running. Web tools need it: sudo systemctl enable --now tor"; fi

say "Safety tests"
if [ $jail = 1 ]; then
  (cd "$REPO" && "$HOME_DIR/venv/bin/python" -m unittest discover -s tests) || die "safety tests failed; do not run the agent"
else say "Not run: they need the sandbox"; fi

say "Done. Next: scripts/setup.sh, then: ggfat"
