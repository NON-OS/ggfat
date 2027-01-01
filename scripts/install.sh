#!/bin/bash
# Install the runtimes GGFAT needs, each from a source you can check.
#
# On Linux this hands over to scripts/install-linux.sh. On a Mac:
#   - Python 3.12 and llama.cpp from Homebrew
#   - LookAtMyQuant runtime pinned to an audited commit (see docs/SAFETY.md)
#   - Python packages in the versions of scripts/requirements.txt, each checked against its hash
#   - Tor from Homebrew, as a local service on 127.0.0.1:9050
#
# Models are a separate step: scripts/get-models.sh
set -euo pipefail

HOME_DIR="${NONOS_LOCAL_HOME:-$HOME/local-ai}"
LAMQ_COMMIT="42cd33945fe88e9908b16f2dfe5f41d025f16cb0"
REPO="$(cd "$(dirname "$0")/.." && pwd)"

say() { printf '\033[38;5;51m==>\033[0m %s\n' "$*"; }
die() { printf '\033[38;5;197mxx\033[0m %s\n' "$*"; exit 1; }

[ "$(uname -s)" != Linux ] || exec "$REPO/scripts/install-linux.sh"
[ "$(uname -s)" = Darwin ] && [ "$(uname -m)" = arm64 ] || die "needs an Apple Silicon Mac, or Linux"
command -v brew >/dev/null || die "Homebrew is required: https://brew.sh"

say "Homebrew packages: python@3.12 llama.cpp tor poppler"
brew install python@3.12 llama.cpp tor poppler

say "Python environment in $HOME_DIR/venv"
mkdir -p "$HOME_DIR/models" "$HOME_DIR/workspace"
"$(brew --prefix python@3.12)/bin/python3.12" -m venv "$HOME_DIR/venv"
pip() { "$HOME_DIR/venv/bin/python" -m pip --disable-pip-version-check "$@"; }
pip install -q --require-hashes -r "$REPO/scripts/requirements.txt"
pip freeze > "$HOME_DIR/venv/fixed.txt"                            # the runtime may add packages, and change none of these
pip install -q -c "$HOME_DIR/venv/fixed.txt" "git+https://github.com/ShinMegamiBoson/lookatmyquant.git@$LAMQ_COMMIT"

say "Tor as a local service"
brew services start tor >/dev/null
sleep 3
nc -z 127.0.0.1 9050 && say "Tor listening on 127.0.0.1:9050" || say "Tor not up yet; check: brew services list"

say "Command on your PATH"
mkdir -p "$HOME/.local/bin"
for name in ggfat nonos-local; do ln -sf "$REPO/bin/$name" "$HOME/.local/bin/$name"; done   # the second is the old name
case ":$PATH:" in *":$HOME/.local/bin:"*) ;; *)
  echo 'export PATH="$HOME/.local/bin:$PATH"' >> "$HOME/.zshrc"
  say "added ~/.local/bin to PATH in ~/.zshrc (open a new terminal)";;
esac

say "Safety tests"
(cd "$REPO" && "$HOME_DIR/venv/bin/python" -m unittest discover -s tests) || die "safety tests failed; do not run the agent"

say "Done. Next: scripts/setup.sh, then: ggfat"
