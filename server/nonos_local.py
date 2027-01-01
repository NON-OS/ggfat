#!/usr/bin/env python3
"""GGFAT: a private AI dashboard for one Mac.

One process serves the dashboard on 127.0.0.1, starts and stops one model
backend at a time (24 GB holds one big model, not two), streams chat, runs a
draft-and-review "council" across two models, and drives an agent that works
inside a sandbox folder with tools you can watch, approve and stop.

Standard library only. Nothing here talks to the internet except the agent's
web tool and the Tor check, and both go through Tor when Tor is on.
"""

from __future__ import annotations

import contextlib
import os
import threading
import time
import signal
import socketserver
import sys
import types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer  # noqa: F401  kept as names of this module
from pathlib import Path

# Started with python -I, which leaves the script's folder off sys.path.
sys.path.insert(0, str(Path(__file__).resolve().parent))

import config        # settings, paths, the optional receipt and vault modules
import safety        # approval, taint, URL checks, redaction, fences
import tor           # Tor proxy, control port, the one fetch path
import sandbox       # work folders, path checks, the seatbelt profile
import tools         # the agent's tools
import leaktest      # POST /api/tor/leaktest
import backend       # the one model process
import signing       # receipts and model fingerprints
import chats         # the encrypted chat history
import prompts       # system prompts and tool schemas
import context       # fitting a long agent job into the context
import checkpoints   # undo: a private git history of each work folder
import agent         # the agent loop
import v1            # the OpenAI-compatible /v1 door
import temporary     # folders a killed GGFAT left
import orphan        # a model process whose GGFAT is gone
import chat_routes   # /api/chat and /api/council
import http_api      # the request handler
from backend import BACKEND
from config import HOME, HOST, MODELS, PORT, SANDBOX, log
from http_api import Handler
from signing import FINGERPRINTS, SIGNER, model_dir

PARTS = (config, safety, tor, sandbox, tools, leaktest, backend, signing, chats,
         prompts, context, checkpoints, agent, v1, chat_routes, http_api)

# Everything the parts define stays reachable as nonos_local.<name>, as it was
# when this was one file. The shared objects (BACKEND, AGENT, TOR, ...) are the
# same instances, not copies.
for _part in PARTS:
    globals().update({k: v for k, v in vars(_part).items() if not k.startswith("__")})
del _part


class _Shared(types.ModuleType):
    """Setting a name on this module (mock.patch.object(nl, "HOME", ...) in the
    tests) sets it in every part that uses it too, so the code sees the change
    just as it did when everything lived in one file."""

    def __setattr__(self, name, value):
        for part in PARTS:
            if name in vars(part):
                setattr(part, name, value)
        super().__setattr__(name, value)


if __name__ in sys.modules:
    sys.modules[__name__].__class__ = _Shared


def battery_watch() -> None:
    """On battery, a loaded model that nobody uses only costs memory and standby power.
    Free it after the profile's idle minutes; the next question loads it again."""
    import power
    while True:
        time.sleep(60)
        try:
            idle_min = power.cached_status()["idle_unload_min"]
            busy = any(not j["done"] for j in agent.AGENT.jobs.values()) or BACKEND.busy()
            idle = time.time() - getattr(BACKEND, "last_used", time.time())
            if idle_min and not busy and BACKEND.model and BACKEND.state == "ready" and idle > idle_min * 60:
                log(f"on battery and idle {int(idle // 60)} min: freeing {BACKEND.model}")
                BACKEND.stop()
        except Exception as e:
            log(f"battery watch: {e}")


def after_a_kill() -> None:
    """Ends the model of a killed GGFAT, which holds the memory, and then deletes what that one left on the disk."""
    orphan.end()
    try:
        temporary.clear()
    except OSError as e:
        log(f"what an earlier GGFAT left could not be deleted: {e.strerror}")


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def server_bind(self) -> None:
        """Python's own asks a name server what this computer is called. On a Mac without an answer that took 35 seconds, and with Tor
        only nothing may ask outside of Tor."""
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def main() -> None:
    SANDBOX.mkdir(parents=True, exist_ok=True)
    for private in ("dashboard.log", "backend.log", "checkpoints", "receipts"):
        if (HOME / private).exists():
            os.chmod(HOME / private, 0o700 if (HOME / private).is_dir() else 0o600)
    signing.seal_old_receipts()
    threading.Thread(target=battery_watch, daemon=True).start()
    srv = Server((HOST, PORT), Handler)
    threading.Thread(target=after_a_kill, daemon=True).start()
    log(f"GGFAT on http://{HOST}:{PORT}  (models in {HOME}, sandbox {SANDBOX})")
    if FINGERPRINTS:
        FINGERPRINTS.busy = BACKEND.busy
        FINGERPRINTS.warm([model_dir(k) for k in MODELS])   # hash the weights once, in the background
        log(f"receipts on, device key {SIGNER.pub_hex[:16]}…")
    else:
        log("receipts off: pip install cryptography to sign answers")

    def shutdown(number, _frame):
        # the log has to tell a stop from a crash, and one that was killed leaves no line at all
        print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} stopped by {signal.Signals(number).name}", file=sys.stderr, flush=True)
        # Never wait on the backend lock here: this runs on the serving thread,
        # and a model may be loading under that lock.
        proc = BACKEND.proc
        if proc and proc.poll() is None:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGTERM)
                os.killpg(proc.pid, signal.SIGCONT)     # paused to keep the Mac cool, it would never see the first one
        os._exit(0)

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    srv.serve_forever()


if __name__ == "__main__":
    main()
