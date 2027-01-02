"""Setup, part three: check downloaded files and add them to the user's own models.json.

It lies next to the models and not in the repository, so `git pull` never meets a file that setup changed."""

from __future__ import annotations

import contextlib
import hashlib
import json
import shutil
from pathlib import Path

import safe_write
from setup_detect import SHIPPED_JSON, VERIFIED, by_id, home


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify(m: dict, models_home: Path, log=print) -> bool:
    """Sizes always; sha256 when the catalog has one. Results are cached per file size and mtime."""
    d = Path(models_home) / m["dir"]
    cache_file = d / VERIFIED
    try:
        cache = json.loads(cache_file.read_text())
    except (OSError, ValueError):
        cache = {}
    good = True
    for f in m["files"]:
        p = d / f["name"]
        if not p.is_file():
            log(f"  missing  {p}")
            good = False
            continue
        st = p.stat()
        if st.st_size != f["bytes"]:
            log(f"  wrong size  {f['name']}: {st.st_size} bytes, expected {f['bytes']}")
            good = False
            continue
        if not f.get("sha256"):
            log(f"  size ok  {f['name']} (no published sha256)")
            continue
        c = cache.get(f["name"], {})
        if c.get("sha256") == f["sha256"] and c.get("bytes") == st.st_size and c.get("mtime") == st.st_mtime:
            log(f"  ok       {f['name']} (checked before)")
            continue
        log(f"  hashing  {f['name']} ...")
        got = _sha256(p)
        if got != f["sha256"]:
            log(f"  BAD sha256 {f['name']}: {got}")
            good = False
            continue
        cache[f["name"]] = {"sha256": got, "bytes": st.st_size, "mtime": st.st_mtime}
        log(f"  ok       {f['name']}")
    with contextlib.suppress(OSError):
        cache_file.write_text(json.dumps(cache, indent=1))
    return good


def registry_entry(m: dict) -> dict:
    e = {"label": m["label"], "note": m["note"], "kind": "llama", "path": m["dir"],
         "ram_gb": m["ram_gb"], "tok_s": m["tok_s"], "uncensored": m["uncensored"], "roles": m["roles"]}
    for k in ("args", "engine", "file", "moe_cache", "draft", "always_thinks", "steady_effort"):   # big models: the NØNOS engine, its cache and drafts
        if m.get(k):
            e[k] = m[k]
    return e


def merge_models(existing: dict, entries: dict, default: str | None = None) -> dict:
    """Keep every existing entry as it is, add new ones, put `default` first."""
    merged = dict(existing)
    for k, v in entries.items():
        merged.setdefault(k, v)
    if default and default in merged:
        merged = {default: merged[default], **{k: v for k, v in merged.items() if k != default}}
    return merged


def _mine(path: Path, log) -> dict:
    """The user's own list. {} when there is none, or when it is damaged: then it goes to the backup and a new one is made."""
    try:
        mine = json.loads(path.read_text())
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        mine = None
    if not isinstance(mine, dict):
        log(f"{path.name} is damaged: it is kept as {path.name}.bak, and a new one starts from the models GGFAT comes with")
        return {}
    return mine


def register(ids: list[str], catalog: dict, *, default: str | None = None,
             path: Path | None = None, dry_run: bool = False, log=print) -> dict:
    cat, path = by_id(catalog), path or home() / "models.json"
    mine = _mine(path, log)
    existing = mine or json.loads(SHIPPED_JSON.read_text())
    merged = merge_models(existing, {i: registry_entry(cat[i]) for i in ids}, default)
    added = [k for k in merged if k not in existing]
    if list(merged) == list(existing) and not added and (mine or not path.exists()):
        log(f"{path.name}: nothing to change ({', '.join(merged)})")
        return merged
    log(f"{path.name}: " + (f"add {', '.join(added)}; " if added else "") + f"default {next(iter(merged))}; order {', '.join(merged)}")
    if dry_run:
        log("dry run: models.json not written")
        return merged
    if path.exists():
        shutil.copy2(path, path.with_name(path.name + ".bak"))
    safe_write.write(path, json.dumps(merged, indent=2) + "\n")
    return merged
