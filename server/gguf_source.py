"""Where a model's headers are read from: files on this machine, or a public Hugging Face repo.

A model split into shards opens as all its shards. From Hugging Face only the asked-for bytes are fetched."""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from gguf_header import Reader

HUGGING_FACE = "https://huggingface.co"
TIMEOUT_SECONDS = 60
RATE_LIMIT_WAITS_SECONDS = (2, 5, 10, 20)
TOO_MANY_REQUESTS = 429
MAX_SHARDS = 1000


def shard_names(name: str) -> list[str]:
    """Every file of the model that `name` is one shard of, or just `name`."""
    match = re.fullmatch(r"(.*)-(\d{5})-of-(\d{5})\.gguf", name)
    if not match:
        return [name]
    if int(match[3]) > MAX_SHARDS:
        raise ValueError(f"{name} claims more than {MAX_SHARDS} shards")
    return [f"{match[1]}-{i:05d}-of-{match[3]}.gguf" for i in range(1, int(match[3]) + 1)]


def open_local(path: Path) -> list[tuple[Reader, int]]:
    """(reader, size in bytes) per shard. OSError when one is missing."""
    sources = []
    for name in shard_names(path.name):
        shard = path.with_name(name)

        def read(offset: int, count: int, shard: Path = shard) -> bytes:
            with open(shard, "rb") as f:
                f.seek(offset)
                return f.read(count)
        sources.append((read, shard.stat().st_size))
    return sources


def fetch(request: str | urllib.request.Request):
    """The open response. Waits when Hugging Face says there were too many requests; other errors are raised."""
    for wait in RATE_LIMIT_WAITS_SECONDS:
        try:
            return urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS)
        except urllib.error.HTTPError as e:
            if e.code != TOO_MANY_REQUESTS:
                raise
        time.sleep(wait)
    return urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS)


def repo_files(repo: str) -> dict[str, int]:
    """Every file of a public repo and its size in bytes."""
    if not re.fullmatch(r"\w[\w.-]*/\w[\w.-]*", repo):
        raise ValueError("not a file on this machine, and not a Hugging Face repo name (owner/name)")
    with fetch(f"{HUGGING_FACE}/api/models/{repo}/tree/main?recursive=true") as response:
        entries = json.load(response)
    if not isinstance(entries, list):
        raise ValueError("Hugging Face sent an answer that is not a file list")
    return {e["path"]: int(e["size"]) for e in entries
            if isinstance(e, dict) and e.get("type") == "file" and "path" in e and "size" in e}


def _beside(file: str) -> list[str]:
    folder, slash, name = file.rpartition("/")
    return [folder + slash + shard for shard in shard_names(name)]


def list_builds(repo: str) -> dict[str, int]:
    """The first shard of every GGUF build in a repo, with the build's total size in bytes."""
    files = repo_files(repo)
    return {file: sum(files.get(shard, 0) for shard in _beside(file))
            for file in files if file.endswith(".gguf") and _beside(file)[0] == file}


def open_repo(repo: str, file: str) -> list[tuple[Reader, int]]:
    """(reader, size in bytes) per shard. FileNotFoundError when the repo lacks one."""
    files, sources = repo_files(repo), []
    for name in _beside(file):
        if name not in files:
            raise FileNotFoundError(f"{repo} has no {name}")
        url = f"{HUGGING_FACE}/{repo}/resolve/main/{urllib.parse.quote(name)}"

        def read(offset: int, count: int, url: str = url) -> bytes:
            asked = urllib.request.Request(url, headers={"Range": f"bytes={offset}-{offset + count - 1}"})
            with fetch(asked) as response:
                return response.read(count)      # a server that ignores Range still sends no more than this
        sources.append((read, files[name]))
    return sources
