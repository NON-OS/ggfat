# Dashboard API

The dashboard at `http://127.0.0.1:7777` is also an API. Requests must come from `127.0.0.1` or `localhost`. Streaming endpoints answer with server-sent events: lines of `data: {json}` separated by blank lines.

## Status

`GET /api/status`

```json
{ "model": "qwen4", "state": "ready", "model_rss_gb": 15.1, "tok_s": 24.3,
  "memory": { "total_gb": 24.0, "used_gb": 19.6 },
  "tor": { "enabled": true, "running": true, "ip": "185.220.x.x", "is_tor": true },
  "sandbox": "/Users/you/local-ai/workspace" }
```

`GET /api/models` lists the models in `server/models.json` and `~/local-ai/models.json` and whether each is installed.

## Models

`POST /api/load` `{"model": "deepseek"}` loads a model, stopping the current one first. Returns when it answers. With `"if_idle": true` it does nothing while any model is loaded.

`POST /api/unload` frees the memory.

`POST /api/power` `{"watts": 12}` keeps the whole machine under that draw while a model writes, by pausing the model for part of every half second. `"cool"` in place of a number follows the heat macOS reports: the model runs less of the time while the Mac is warm or hot, and more again as it cools. `0` takes the limit away. Refused on a machine that does not report its power draw.

## Chat

`POST /api/chat` (stream)

```json
{ "model": "qwen4", "messages": [{"role": "user", "content": "hi"}],
  "max_tokens": 4096, "temperature": 0.6 }
```

Events: `status`, `think` (reasoning text), `text` (answer text), `done` with `tok_s`, `error`.

```bash
curl -N http://127.0.0.1:7777/api/chat -H 'content-type: application/json' \
  -d '{"model":"deepseek","messages":[{"role":"user","content":"hello"}]}'
```

## Council

`POST /api/council` (stream) `{"messages": [...], "drafter": "deepseek", "judge": "qwen4"}`

Events: `status`, `draft` (drafter text), `text` (final answer), `done`, `error`.

## Agent

`POST /api/agent/start` `{"task": "...", "model": "qwen4u", "folder": "~/code/project", "auto": true, "net": "off", "max_steps": 40}` returns `{"id": "..."}`. `net` is `"off"` (no network for commands) or `"tor"` (only the Tor port).

`GET /api/agent/sessions` returns every session still kept: `id`, `task`, `folder`, `started`, `ended`, `steps` and `status` (`running`, `verified`, `failed`, `done`, `stopped`, `error`). `verified` means NØNOS ran the project's tests itself and they passed. `made` is true when GGFAT made the folder of the session, and only such a folder can be deleted with it. Pass an `id` as `follow` to `start` to continue one. With `"again": true` it does the same task once more and is told what was done before it was cut off; `task` can then be left out.

`GET /api/agent/events/<id>` (stream), also for old sessions. Events: `briefing` (`files`, `sessions`), `verifying` (`command`), `gate` (`verdict` is `pass`, `fail`, `none` or `skipped`, `command`, `text`), `step`, `token` (`part` is `think` or `text`), `tool` (`name`, `args`), `approve` (`id`, `name`, `args`, `why` is `manual` or `tainted`, `taint`), `taint` (`reason`, `step`, `tool`), `redacted` (`name`, `count`), `result`, `final`, `changes`, `undo`, `restarted` (`text`, the model had ended and was started again), `error`, `stopped`, `done`.

`POST /api/agent/undo` `{"id": "<job>"}` puts the folder back to before the task.

`POST /api/agent/approve` `{"id": "<job>", "approval": "<approve id>", "ok": true}`

`POST /api/agent/stop` `{"id": "<job>"}`

`POST /api/project/start` `{"goal": "...", "model": "qwen4u", "folder": "~/code/project", "auto": true, "net": "off", "brain": ""}` splits the goal into milestones and runs each as its own agent job. Returns `{"project": {...}}`, or `{"error": "..."}` when the agent is already working.

`GET /api/project/current` returns the newest project: `status` (`planning`, `running`, `done`, `failed`, `stopped`), `why`, and `milestones` with `title`, `task`, `check`, `status` (`open`, `running`, `done`, `untested`, `failed`, `stopped`) and `job`, the id for `/api/agent/events/<id>`.

`POST /api/project/stop` and `POST /api/project/resume` take `{"id": "<project>"}`. Resume starts at the first unfinished milestone.

## Tor

`POST /api/tor` `{"enabled": true}` turns routing on or off. `{"check": true}` asks check.torproject.org through the current route and returns the status.

`GET /api/tor/status` returns `{daemon, enabled, proxy, bootstrap, control_port, isolation, exit_ip, exit_country, is_tor, checked_at, error}`. Bootstrap and country are null without a control port.

`POST /api/tor/leaktest` returns `{pass, checks: [{check, pass, detail}]}`.

`POST /api/tor/newnym` returns `{ok}` or `{ok: false, error}`. Never called automatically.

## Setup

`GET /api/setup` returns `{hardware, plan}`: the detected machine and the models that fit, also fit, or do not fit, each with a reason.

## The model backend directly

The loaded model also serves the plain OpenAI API on `http://127.0.0.1:8801/v1`. Use model name `qwen4u` or `deepseek`.
