"""Settings read once at start: where things live, ports, Tor, and the paths
and commands the agent may never touch. Every other module imports from here."""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

try:
    import receipt
except ImportError:          # cryptography missing: everything works, answers are just not signed
    receipt = None
try:
    import vault
except ImportError:          # cryptography missing: chats then live only in the browser
    vault = None


ROOT = Path(__file__).resolve().parent.parent
HOME = Path(os.environ.get("NONOS_LOCAL_HOME", Path.home() / "local-ai"))
WEB = ROOT / "web"


def ram_gb() -> float:
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30
    except (OSError, ValueError):
        return 0.0


def with_context(models: dict, ram: float, asked: str = "") -> dict:
    """The models with their long context where this computer has the memory for it. `asked` (NONOS_LOCAL_CONTEXT) is a
    number of tokens for all of them instead, or `long` to include the ones that wait to be asked."""
    out = {}
    size = int(asked) if asked.isdigit() and int(asked) >= 4096 else 0
    for key, spec in models.items():
        args, more = list(spec.get("args", [])), spec.get("long_context") or {}
        # a context no longer than the usual one keeps the usual, faster way to store it
        usual = int(args[args.index("-c") + 1]) if "-c" in args else 0
        cache = {}
        if more and ram >= more["from_ram_gb"] - 0.5 and not 0 < size <= usual and (size or asked == "long" or not more.get("when_asked")):
            args = _replaced(args, more["args"])
            if extra := more.get("reserve_gb"):          # its memory comes out of the expert cache
                cache = {"moe_cache": {**spec["moe_cache"], "reserve_gb": spec["moe_cache"]["reserve_gb"] + extra}}
        if size and spec.get("kind") == "llama":
            args = _replaced(args, ["-c", asked])
        out[key] = {**spec, **cache, "args": args} if args else spec
    return out


def _replaced(args: list[str], pairs: list[str]) -> list[str]:
    args = list(args)
    for flag, value in zip(pairs[::2], pairs[1::2], strict=True):
        if flag in args:
            args[args.index(flag) + 1] = value
        else:
            args += [flag, value]
    return args


def registry(shipped: Path = ROOT / "server" / "models.json", mine: Path = HOME / "models.json", catalog: Path = ROOT / "server" / "catalog.json") -> dict:
    """The models GGFAT knows: those it comes with, and in front, in their order, those setup put into the user's own
    models.json. An update brings new settings for the first kind, so for those the user's file only says the order.
    The others keep their entry, and get from the catalog what was found out about their template since."""
    known = json.loads(shipped.read_text())
    facts = {m["id"]: {k: m[k] for k in ("always_thinks", "steady_effort") if k in m} for m in json.loads(catalog.read_text())["models"]}
    try:
        own = json.loads(mine.read_text())
    except (OSError, ValueError):
        own = {}
    own = own if isinstance(own, dict) else {}
    return {**{key: known.get(key, {**facts.get(key, {}), **spec}) for key, spec in own.items() if isinstance(spec, dict)},
            **{key: spec for key, spec in known.items() if key not in own}}


MODELS = with_context(registry(), ram_gb(), os.environ.get("NONOS_LOCAL_CONTEXT", ""))
DEFAULT_MODEL = next(iter(MODELS))   # the first entry
HOST = "127.0.0.1"
PORT = int(os.environ.get("NONOS_LOCAL_PORT", "7777"))
BACKEND_PORT = int(os.environ.get("NONOS_LOCAL_BACKEND_PORT", "8801"))
SANDBOX = Path(os.environ.get("NONOS_LOCAL_SANDBOX", HOME / "workspace")).resolve()
# "Tor only": nothing GGFAT sends may leave this Mac except through Tor, and the Tor
# switch stays on. Kept as a file so the download and build scripts honour it too.
TOR_ONLY_FILE = HOME / "tor-only"


def tor_only() -> bool:
    return os.environ.get("NONOS_LOCAL_TOR_ONLY") == "1" or TOR_ONLY_FILE.exists()


TOR_PROXY = os.environ.get("NONOS_LOCAL_TOR", "socks5h://127.0.0.1:9050")
TOR_CONTROL_PORT = int(os.environ.get("NONOS_LOCAL_TOR_CONTROL", "9051"))

# Paths and commands the agent may never touch, whatever the model asks for.
# Add your own with NONOS_LOCAL_PROTECT="/path/one:/path/two".
FORBIDDEN_PATHS = [Path.home() / p for p in (
    ".ssh", ".gnupg", ".aws", ".config/gh", ".netrc", "Library/Keychains",
    ".git-credentials", ".npmrc", ".pypirc", ".kube", ".docker", ".azure", ".config/gcloud", ".cargo/credentials.toml",
    "Library/Application Support/Google/Chrome", "Library/Application Support/Firefox",
    "Library/Messages", "Library/Mail", "Library/Safari", "Library/Cookies",
    "Library/Application Support/BraveSoftware", "Library/Application Support/Arc",
    ".zsh_history", ".bash_history", ".python_history", ".lesshst", ".viminfo",
)] + [HOME / p for p in (
    "receipts", "agent-jobs", "agent-memory", "agent-projects", "parked", "checkpoints", "git-checks", "chats", "chats.key", "dashboard.log", "backend.log", "models",
)] + [Path(os.path.expanduser(p)) for p in os.environ.get("NONOS_LOCAL_PROTECT", "").split(":") if p]
_PROGRAMS = ("sudo|su|doas|bputil|csrutil|nvram|kmutil|diskutil|launchctl|security|osascript|shutdown|reboot|mkfs|dd")
# a Mac finds sudo under the name SUDO too. In other letter cases only where a command begins: "Security" is also a word
FORBIDDEN_CMD = re.compile(
    rf"\b({_PROGRAMS})\b|(?i:(?:^|[\n;&|(`/])\s*(?:{_PROGRAMS})\b)|"
    r"(?i:rm\s+-[a-z]*r[a-z]*f?\s+(/|~|\$HOME)(\s|$)|"
    r"curl[^|]*\|\s*(ba|z)?sh|wget[^|]*\|\s*(ba|z)?sh|\.keys|\.seed|\.pem|id_rsa|id_ed25519)"
)


def log(msg: str) -> None:
    print(time.strftime("[%H:%M:%S] ") + msg, flush=True)
