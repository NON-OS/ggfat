"""The text of a PDF someone adds to a chat. pdftotext reads it inside the agent's sandbox, without a network: a PDF can come
from anyone, and the programs that open them have a long history of holes."""
from __future__ import annotations

import base64
import binascii
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from config import SANDBOX
from sandbox import jailed
from tools import run_env

MOST_BYTES = 20 * 2**20
SECONDS = 30


def pdf_text(data: str) -> str:
    """ValueError with a sentence for the user when there is no text to give."""
    program = shutil.which("pdftotext")
    if not program:
        raise ValueError("Reading PDFs needs pdftotext: " + ("brew install poppler" if sys.platform == "darwin" else "install poppler-utils (poppler on Arch)"))
    try:
        raw = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError):
        raise ValueError("That file did not arrive whole. Try again.") from None
    if len(raw) > MOST_BYTES:
        raise ValueError(f"That PDF is over {MOST_BYTES // 2**20} MB.")
    if not raw.startswith(b"%PDF"):
        raise ValueError("That is not a PDF.")
    SANDBOX.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="pdf-", dir=SANDBOX) as tmp:
        folder = Path(tmp).resolve()
        (folder / "in.pdf").write_bytes(raw)
        try:
            r = subprocess.run(jailed([program, "-layout", "-enc", "UTF-8", str(folder / "in.pdf"), "-"], "off", folder), cwd=folder,
                               env=run_env("off", ""), capture_output=True, timeout=SECONDS)
        except subprocess.TimeoutExpired:
            raise ValueError(f"That PDF took over {SECONDS} seconds to read.") from None
    text = r.stdout.decode("utf-8", "replace").replace("\f", "\n").strip()
    if r.returncode:
        raise ValueError("That PDF could not be read. It may be damaged or locked with a password.")
    if not text:
        raise ValueError("There is no text in that PDF, only pictures of pages.")
    return text
