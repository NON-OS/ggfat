"""A whole public repository in one download. Without it the agent reads a repository on the web file by file: on
1 January 2027 a review spent 68 steps and 19 minutes on that, and the whole repository is a download of 138 KB."""

from __future__ import annotations

import io
import os
import queue
import re
import shutil
import tarfile
import tempfile
import threading
import time
import zlib
from collections.abc import Callable
from pathlib import Path, PurePosixPath

from config import log

MAX_DOWNLOAD = 60_000_000
MAX_UNPACKED = 300_000_000
MAX_FILES = 20_000
SECONDS = 240                  # one download takes this long at most
CONNECT_SECONDS = 60           # a Tor route gets this long to get through, and to go on when it stands still
NEXT_ROUTE_SECONDS = 8         # then a second one starts beside it: a good route had the archive in 3 to 9 seconds
ROUTES = 5                     # on 1 January two of three could not reach GitHub's archives, and once five in a row
Fetch = Callable[[str, int, threading.Event], bytes]     # the address, the number of the route, and when to give up
SINGLE_FILES = 2               # files of one repository the agent may fetch by themselves before it has to take all of it

_NAME = r"([\w.-]+)"
_GITHUB = re.compile(rf"https?://(?:www\.)?github\.com/{_NAME}/{_NAME}(?:/(?:tree|blob|raw)/([^/?#]+))?(?:[/?#].*)?$", re.I)
_RAW = re.compile(rf"https?://raw\.githubusercontent\.com/{_NAME}/{_NAME}/(?:refs/heads/)?([^/?#]+)/.+$", re.I)
_CDN = re.compile(rf"https?://cdn\.jsdelivr\.net/gh/{_NAME}/([\w.-]+?)(?:@([^/?#]+))?/.+$", re.I)
_GITLAB = re.compile(rf"https?://gitlab\.com/{_NAME}/{_NAME}(?:/-/(?:tree|blob|raw)/([^/?#]+))?(?:[/?#].*)?$", re.I)
_NOT_OWNERS = {"features", "topics", "search", "orgs", "sponsors", "marketplace", "settings", "about", "login", "explore"}


def locate(url: str) -> tuple[str, str, str, str] | None:
    """(site, owner, name, version) of the repository this link is in. None when it is in none."""
    url = url.strip()
    for site, pattern in (("github", _GITHUB), ("github", _RAW), ("github", _CDN), ("gitlab", _GITLAB)):
        if m := pattern.match(url):
            owner, name, ref = m[1], re.sub(r"\.git$", "", m[2]), m[3] or "HEAD"
            if owner.lower() in _NOT_OWNERS or not name.strip("."):
                return None
            return site, owner, name, ref
    return None


def archive(site: str, owner: str, name: str, ref: str) -> str:
    return (f"https://codeload.github.com/{owner}/{name}/tar.gz/{ref}" if site == "github" else
            f"https://gitlab.com/{owner}/{name}/-/archive/{ref}/{name}-{ref}.tar.gz")


def is_single_file(url: str) -> bool:
    return bool(_RAW.match(url.strip()) or _CDN.match(url.strip()) or (re.search(r"/(?:blob|raw)/", url) and locate(url)))


def _is_whole(raw: bytes) -> bool:
    """Whether the download has its end. A tar that breaks off between two files looks like a smaller repository."""
    reader, size = zlib.decompressobj(31), 0
    data = raw
    try:
        while data and not reader.eof:
            size += len(reader.decompress(data, 1 << 20))
            data = reader.unconsumed_tail
            if size > 2 * MAX_UNPACKED:
                raise ValueError("this repository is too big")
    except zlib.error:
        return False
    return reader.eof


def _only_hidden(folder: Path) -> bool:
    return all(entry.name.startswith(".") for entry in folder.iterdir())


def unpack(raw: bytes, base: Path, name: str, refuse: Callable[[str, str], str | None]) -> tuple[int, int, int]:
    """Puts the archive's files in base/name, or in base itself when name is "". Returns how many files, their bytes, and how many were left out: links, and
    paths the agent may not write. All or nothing: a folder that is only half there would be taken for the whole."""
    if raw[:2] != b"\x1f\x8b":
        raise ValueError("there is no public repository at this link, or not this version of it")
    if not _is_whole(raw):
        raise ValueError("the download broke off. Try once more")
    target = base / name
    staging = Path(tempfile.mkdtemp(prefix=".get-", dir=base))
    files = size = left_out = 0
    try:
        with tarfile.open(fileobj=io.BytesIO(raw), mode="r|gz") as tar:
            for member in tar:
                inner = PurePosixPath(*PurePosixPath(member.name).parts[1:])      # the first folder is the archive's own
                if member.isdir() or not inner.parts:
                    continue
                if not member.isreg() or refuse(str(base), str(PurePosixPath(name, inner))):
                    left_out += 1
                    continue
                files, size = files + 1, size + member.size
                if files > MAX_FILES or size > MAX_UNPACKED:
                    raise ValueError(f"this repository is too big: more than {MAX_FILES} files or {MAX_UNPACKED // 1_000_000} MB")
                place = staging / inner
                place.parent.mkdir(parents=True, exist_ok=True)
                with tar.extractfile(member) as source, open(place, "xb") as out:
                    shutil.copyfileobj(source, out)
                if member.mode & 0o100:
                    place.chmod(0o755)
        if not files:
            raise ValueError("this repository is empty")
        if name:
            staging.chmod(0o755)
            os.rename(staging, target)
        else:
            for entry in list(staging.iterdir()):
                if not (base / entry.name).exists():
                    os.rename(entry, base / entry.name)
    except (tarfile.TarError, EOFError) as e:
        raise ValueError(f"the download is damaged: {e}") from None
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return files, size, left_out


def _by_any_route(fetch: Fetch, address: str, stopped: Callable[[], bool]) -> bytes:
    """The download over the first Tor route that brings it. A new one starts when one fails or is slow, and the slow ones go on."""
    over, answers = threading.Event(), queue.SimpleQueue()

    def travel(route: int) -> None:
        try:
            raw = fetch(address, route, over)
            # an answer that is no archive is an answer too: the repository is not there
            answers.put((route, raw, "" if raw[:2] != b"\x1f\x8b" or _is_whole(raw) else "the download broke off"))
        except Exception as e:
            answers.put((route, b"", str(e)[:200] or type(e).__name__))

    started = failed = 0
    last, next_start = "stopped", 0.0
    try:
        while failed < ROUTES and not stopped():
            if started < ROUTES and (time.monotonic() >= next_start or failed == started):
                threading.Thread(target=travel, args=(started,), daemon=True).start()
                started, next_start = started + 1, time.monotonic() + NEXT_ROUTE_SECONDS
            try:
                route, raw, why = answers.get(timeout=0.2)
            except queue.Empty:
                continue
            if not why:
                log(f"get_repo: came over route {route + 1} of {started}")
                return raw
            failed, last = failed + 1, why
            log(f"get_repo: route {route + 1} failed: {why}")
    finally:
        over.set()
    raise ValueError(f"the repository could not be downloaded over {started} Tor routes. The last one said: {last}. Call get_repo once more, or "
                     "tell the user that it cannot be reached now. Do not fetch its files one by one")


def get(url: str, base: Path, fetch: Fetch, refuse: Callable[[str, str], str | None],
        stopped: Callable[[], bool] = lambda: False) -> str:
    """Downloads the repository into the work folder and says what is there. `fetch` is called from several threads."""
    found = locate(url)
    if not found:
        raise ValueError("give the link of a repository on github.com or gitlab.com, like https://github.com/OWNER/NAME")
    site, owner, name, ref = found
    folder = name + "-" + re.sub(r"[^\w.-]", "-", ref) if (base / name).exists() and ref != "HEAD" else name
    if _only_hidden(base):
        folder = ""                # the work folder is the project: nothing else is in it
    elif (base / folder).exists() or (base / folder).is_symlink():
        return f"{folder}/ is already in the work folder. Read it there, with find_symbol, search and read_file."
    if folder and (why := refuse(str(base), folder)):
        raise PermissionError(f"{folder} is {why}")
    files, size, left_out = unpack(_by_any_route(fetch, archive(site, owner, name, ref), stopped), base, folder, refuse)
    return (f"{owner}/{name} ({'newest version' if ref == 'HEAD' else ref}) is in {folder + '/' if folder else 'the work folder'}: {files} files, {max(1, size // 1000)} KB"
            + (f". {left_out} links or key files were left out" if left_out else "")
            + ". It is all on this computer now: do not fetch its files from the web. Use tree, find_symbol, search and read_file.")
