"""A folder that the commands of one job share for what compilers keep. Their home folder is empty for every command, so Go built its
whole library again each time: 12 seconds instead of 0.2, after every edit."""
from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path


def make() -> Path:
    """A new folder that only this user can open. On Linux not in /tmp, which is often kept in memory: a build takes hundreds of MB."""
    return Path(tempfile.mkdtemp(prefix="ggfat-build-", dir="/var/tmp" if sys.platform.startswith("linux") else None)).resolve()


def drop(folder: Path) -> None:
    shutil.rmtree(folder, ignore_errors=True)
