"""The dashboard's HTTP handler: local-only checks, the JSON API, the web UI
files, and the agent's event stream."""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler

from agent import AGENT
from project import PROJECTS
from backend import BACKEND, memory, too_big
from chat_routes import ChatRoutes
import chats
import erase
import file_text
import governor
import peer
import power
import reasons
import speeds
from chats import chat_vault
from config import DEFAULT_MODEL, HOME, MODELS, SANDBOX, WEB, receipt, TOR_ONLY_FILE, tor_only
from leaktest import leak_checks
from sandbox import NET_MODES
from signing import SIGNER
from tor import TOR
from v1 import V1Routes, v1_models

MOST_BYTES = 256 * 2**20       # of one request: a PDF or a long chat fits, and nobody can fill the memory


def set_tor_only(on: bool) -> None:
    if on:
        TOR_ONLY_FILE.write_text("Everything GGFAT sends goes through Tor. Delete this file to allow direct.\n")
        TOR.enabled = True
    else:
        TOR_ONLY_FILE.unlink(missing_ok=True)


class Handler(ChatRoutes, V1Routes, BaseHTTPRequestHandler):
    server_version = "nonos-local"

    def log_message(self, fmt, *a):  # quiet
        pass

    def _local_only(self) -> bool:
        address = self.headers.get("Host") or ""
        host = address.split(":")[0]
        origin = self.headers.get("Origin", "")
        if not peer.is_ours(self.client_address, self.connection.getsockname()):
            self.send_error(403, "another user of this computer")
            return False
        if host not in ("127.0.0.1", "localhost"):
            self.send_error(403, "local only")
            return False
        if origin and origin != f"http://{address}":        # another port is another program's page
            self.send_error(403, "cross-origin refused")
            return False
        return True

    def end_headers(self) -> None:
        self.send_header("x-frame-options", "DENY")
        self.send_header("x-content-type-options", "nosniff")
        super().end_headers()

    def _json(self, obj, code: int = 200) -> None:
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self) -> dict:
        n = int(self.headers.get("content-length") or 0)
        if not 0 <= n <= MOST_BYTES:
            raise ValueError("too long")
        return json.loads(self.rfile.read(n) or b"{}") if n else {}

    def _sse_start(self) -> None:
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.send_header("cache-control", "no-cache")
        self.end_headers()

    def _sse(self, obj, number: int | None = None) -> None:
        self.wfile.write((f"id: {number}\n" if number is not None else "").encode() + b"data: " + json.dumps(obj).encode() + b"\n\n")
        self.wfile.flush()

    def do_GET(self):
        if not self._local_only():
            return
        try:
            self._get()
        except RuntimeError as e:            # the key of the chats cannot be used, or a part is not installed: the page says so
            self._json({"error": str(e)}, 500)

    def _get(self) -> None:
        path = self.path.split("?")[0]
        if "\0" in path:                      # no file has such a name, and asking for one is an error
            return self.send_error(404)
        if path in ("/v1/models", "/v1/models/"):
            return self._json(v1_models())
        if path == "/api/status":
            return self._json({
                "model": BACKEND.model, "state": BACKEND.state, "error": BACKEND.error,
                "model_rss_gb": round(BACKEND.rss_gb(), 1), "tok_s": round(BACKEND.last_tok_s, 1),
                "memory": memory(), "tor": TOR.status(), "sandbox": str(SANDBOX),
                "chats_key": chats.STORE.key_where, "power": power.cached_status(), "watt_limit": governor.limit(),
            })
        if path == "/api/models":
            out, ran = {}, speeds.seen()
            for k, m in MODELS.items():
                out[k] = {**m, "installed": (HOME / m["path"]).exists(), "too_big": too_big(k), "here": ran.get(k, {})}
            return self._json(out)
        if path.startswith("/api/receipt/"):
            r = SIGNER.load(path.rsplit("/", 1)[1]) if SIGNER else None
            if not r:
                return self.send_error(404)
            if self.path.endswith("?check=1"):
                rows = receipt.verify(r, HOME / "models")
                return self._json({"id": r["id"], "valid": all(p for _, p, _ in rows),
                                   "checks": [{"check": c, "pass": p, "detail": d} for c, p, d in rows]})
            return self._json(r)
        if path == "/api/tor/status":
            return self._json(TOR.full_status())
        if path == "/api/chats":
            try:
                return self._json({"chats": chat_vault().list()})
            except RuntimeError as e:                   # the key is not to be had now: the page says so, and nothing looks deleted
                return self._json({"error": str(e)}, 500)
        if path.startswith("/api/chats/"):
            try:
                return self._json(chat_vault().get(path.rsplit("/", 1)[1]))
            except (ValueError, FileNotFoundError):
                return self.send_error(404)
        if path == "/api/setup":
            try:
                import setup_plan
                found = setup_plan.plan_json()
                return self._json({**found, "plan": speeds.onto(found["plan"])})
            except Exception as e:  # detection is best effort; the UI falls back to the CLI hint
                return self._json({"error": str(e)})
        if path == "/api/agent/current":
            return self._json(AGENT.current())
        if path == "/api/project/current":
            return self._json({"project": PROJECTS.current()})
        if path == "/api/kept":
            return self._json(erase.kept())
        if path == "/api/agent/sessions":
            rows = AGENT.sessions()
            return self._json({"sessions": [{**s, "made": erase.made_by_ggfat(s["folder"], rows)} for s in rows]})
        if path.startswith("/api/agent/events/"):
            return self._agent_events(path.rsplit("/", 1)[1])
        f = (WEB / ("index.html" if path == "/" else path.lstrip("/"))).resolve()
        if WEB not in f.parents or not f.is_file():
            return self.send_error(404)
        types = {".html": "text/html", ".js": "text/javascript", ".css": "text/css",
                 ".svg": "image/svg+xml", ".png": "image/png", ".ttf": "font/ttf", ".txt": "text/plain"}
        body = f.read_bytes()
        self.send_response(200)
        self.send_header("content-type", types.get(f.suffix, "application/octet-stream") + "; charset=utf-8")
        self.send_header("cache-control", "no-cache")  # an update shows on the next reload
        self.send_header("content-security-policy",
                         "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; "
                         "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if not self._local_only():
            return
        path = self.path
        try:
            body = self._body()
        except ValueError:
            self.close_connection = True
            return self._json({"error": "bad json"}, 400)
        if path in ("/v1/chat/completions", "/v1/completions", "/v1/embeddings"):
            return self._v1_proxy(path, body)
        try:
            if path == "/api/load":
                if body.get("if_idle") and BACKEND.state != "idle":       # someone started to type: only a free computer gets ahead
                    return self._json({"ok": True, "model": BACKEND.model})
                BACKEND.ensure(body["model"])
                return self._json({"ok": True, "model": BACKEND.model})
            if path == "/api/power":
                try:
                    watts = body.get("watts") or 0
                    governor.set_limit(watts if watts == governor.COOL else int(watts))
                except (TypeError, ValueError) as e:
                    return self._json({"error": str(e)}, 400)
                return self._json({"watts": governor.limit()})
            if path == "/api/unload":
                BACKEND.stop()
                return self._json({"ok": True})
            if path == "/api/chats/save":
                try:
                    return self._json(chat_vault().save(body["messages"], body.get("id"), body.get("title"), seen=body.get("updated")))
                except RuntimeError as e:               # another window deleted it, or wrote to it
                    if not getattr(e, "changed", False):
                        raise
                    return self._json({"error": str(e), "changed": True, "gone": e.gone}, 409)
            if path == "/api/chats/rename":
                chat_vault().rename(body["id"], str(body.get("title", "")))
                return self._json({"ok": True})
            if path == "/api/chats/delete":
                return self._json({"ok": True, "receipts": erase.chat(body["id"])})
            if path == "/api/chats/delete-all":
                return self._json({"ok": True, "chats": erase.all_chats()})
            if path == "/api/agent/rename":
                AGENT.rename(body["id"], str(body.get("title", "")))
                return self._json({"ok": True})
            if path == "/api/agent/delete":
                try:
                    erase.session(body["id"], files=bool(body.get("files")))
                except (KeyError, ValueError) as e:
                    return self._json({"error": str(e) if isinstance(e, ValueError) else "no such session"}, 409)
                return self._json({"ok": True})
            if path == "/api/agent/clean":
                try:
                    return self._json(erase.old_sessions(max(0.0, float(body["days"])), files=body.get("files") is True, only_look=body.get("look") is not False))
                except (KeyError, TypeError, ValueError) as e:
                    return self._json({"error": f"not cleaned: {e}"}, 409)
            if path == "/api/agent/delete-all":
                try:
                    return self._json({"ok": True, "sessions": erase.all_sessions()})
                except ValueError as e:
                    return self._json({"error": str(e)}, 409)
            if path == "/api/file-text":
                try:
                    return self._json({"text": file_text.pdf_text(str(body.get("data", "")))})
                except ValueError as e:
                    return self._json({"error": str(e)})
            if path == "/api/chat":
                return self._chat(body)
            if path == "/api/council":
                return self._council(body)
            if path == "/api/agent/start":
                net = str(body.get("net", "off"))
                if net not in NET_MODES:
                    return self._json({"error": f"net must be one of {list(NET_MODES)}"}, 400)
                model = body.get("model", DEFAULT_MODEL)
                if model not in MODELS:
                    return self._json({"error": f"unknown model {model}" if model else
                                       "no model is installed yet: open MACHINE to pick one"}, 400)
                jid = AGENT.start(str(body.get("task", "")), model, again=body.get("again") is True, auto=bool(body.get("auto")),
                                  max_steps=int(body.get("max_steps", 60)), folder=body.get("folder", "").strip(),
                                  net=net, follow=str(body.get("follow", "")), brain=str(body.get("brain", "")))
                return self._json({"id": jid, "folder": str(AGENT.jobs[jid]["root"])})
            if path.startswith("/api/project/"):
                return self._project(path.rsplit("/", 1)[1], body)
            if path == "/api/agent/undo":
                return self._json({"ok": True, "text": AGENT.undo(body["id"])})
            if path == "/api/agent/stop":
                AGENT.jobs[body["id"]]["stop"].set()
                return self._json({"ok": True})
            if path == "/api/agent/say":
                try:
                    AGENT.say(body["id"], str(body.get("text", "")))
                except (KeyError, ValueError) as e:
                    return self._json({"error": str(e) if isinstance(e, ValueError) else "no such job"})
                return self._json({"ok": True})
            if path == "/api/agent/approve":
                AGENT.approve(body["id"], body["approval"], bool(body.get("ok")))
                return self._json({"ok": True})
            if path == "/api/tor/leaktest":
                checks = leak_checks()
                return self._json({"pass": all(c["pass"] for c in checks), "checks": checks})
            if path == "/api/tor/newnym":
                return self._json(TOR.newnym())
            if path == "/api/tor":
                if "tor_only" in body:
                    set_tor_only(bool(body["tor_only"]))
                if "enabled" in body:
                    if not body["enabled"] and tor_only():
                        return self._json({"error": "Tor only is on: turn it off first to allow direct connections"}, 409)
                    TOR.enabled = bool(body["enabled"])
                if body.get("check"):
                    TOR.check()
                return self._json(TOR.status())
        except Exception as e:
            return self._json({"error": reasons.why(e)}, 500)
        self.send_error(404)

    def _project(self, action: str, body: dict) -> None:
        """Start, resume or stop a project of several milestones."""
        try:
            if action == "start":
                model, net = str(body.get("model") or DEFAULT_MODEL), str(body.get("net", "off"))
                brain = str(body.get("brain", ""))
                if model not in MODELS or (brain and brain not in MODELS):
                    return self._json({"error": "that model is not installed: open MACHINE to pick one"}, 400)
                if net not in NET_MODES:
                    return self._json({"error": f"net must be one of {list(NET_MODES)}"}, 400)
                return self._json({"project": PROJECTS.start(
                    str(body.get("goal", "")), model, auto=bool(body.get("auto")),
                    folder=str(body.get("folder", "")).strip(), net=net, brain=brain)})
            if action == "resume":
                return self._json({"project": PROJECTS.resume(str(body.get("id", "")))})
            if action == "stop":
                PROJECTS.stop(str(body.get("id", "")))
                return self._json({"ok": True})
        except KeyError:
            return self._json({"error": "no such project"}, 404)
        except (ValueError, PermissionError) as e:
            return self._json({"error": str(e)}, 400)
        self.send_error(404)

    def _agent_events(self, jid: str) -> None:
        try:
            job = AGENT.get(jid)
        except KeyError:
            return self.send_error(404)
        self._sse_start()
        i = 0
        if (seen := self.headers.get("last-event-id", "")).isdigit():       # the page lost the connection: only what it has not had
            i = min(int(seen) + 1, len(job["events"]) - (2 if job["done"] else 0))
        i = max(i, 0)
        try:
            while True:
                with job["cond"]:
                    while i >= len(job["events"]) and not job["done"]:
                        job["cond"].wait(timeout=15)
                        if i >= len(job["events"]):
                            break
                    first, batch = i, job["events"][i:]
                    i = len(job["events"])
                for n, ev in enumerate(batch, first):
                    self._sse(ev, n)
                if job["done"] and i >= len(job["events"]):
                    break
                if not batch:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass
