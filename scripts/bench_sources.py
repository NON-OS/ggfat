"""Public packages that some agent tasks start from. They are not copied into this repository: a task names the archive and its sha256
in source.json, and it is downloaded the first time it is needed: directly, as the models are, or through Tor when GGFAT is set to Tor only."""
from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import sys
import tarfile
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from config import HOME
from tor import TOR

KEPT = Path(os.environ.get("GGFAT_BENCH_SOURCES", HOME / "bench-sources"))
MOST_BYTES = 5_000_000


def archive(url: str, sha256: str) -> bytes:
    """The archive, from this computer when it was downloaded before. ValueError when it is not the one the task was made with."""
    file = KEPT / sha256
    data = file.read_bytes() if file.is_file() else TOR.fetch(url, timeout=120, via_tor=False, max_bytes=MOST_BYTES)
    if hashlib.sha256(data).hexdigest() != sha256:
        raise ValueError(f"{url} is not the file this task was made with")
    if not file.is_file():
        KEPT.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data)
    return data


def unpack(source: dict, project: Path) -> None:
    """Puts the named parts of one archive into the project: `keep` says which path of the package goes where."""
    with tempfile.TemporaryDirectory() as folder, tarfile.open(fileobj=io.BytesIO(archive(source["url"], source["sha256"]))) as tar:
        tar.extractall(folder, filter="data")
        top, = Path(folder).iterdir()
        for name, to in source["keep"].items():
            target = project / to
            target.parent.mkdir(parents=True, exist_ok=True)
            if (top / name).is_dir():
                shutil.copytree(top / name, target, dirs_exist_ok=True)
            else:
                shutil.copy(top / name, target)
    for name, old, new in source.get("change", []):
        text = (project / name).read_text(encoding="utf-8")
        if text.count(old) != 1:
            raise ValueError(f"{name}: the text to change is there {text.count(old)} times")
        (project / name).write_text(text.replace(old, new), encoding="utf-8")


def start(task: Path, project: Path) -> None:
    """The project as the agent finds it."""
    if (task / "source.json").is_file():
        for source in json.loads((task / "source.json").read_text(encoding="utf-8")):
            unpack(source, project)
    if (task / "start").is_dir():
        shutil.copytree(task / "start", project, dirs_exist_ok=True)
