"""Signed receipts for answers, and the model fingerprints they name."""

from __future__ import annotations

from pathlib import Path

from chats import chat_vault
from config import HOME, MODELS, log, receipt

SIGNER = receipt.Signer(HOME, chat_vault) if receipt else None
FINGERPRINTS = receipt.Fingerprints(HOME) if receipt else None


def seal_old_receipts() -> None:
    """Runs once at start, before anything can be deleted."""
    try:
        if SIGNER and (n := SIGNER.seal_old()):
            log(f"encrypted {n} chat receipts that were readable")
    except Exception as e:                      # the dashboard still starts; the next start tries again
        log(f"old chat receipts could not be encrypted: {type(e).__name__}")


def model_dir(key: str) -> Path:
    p = HOME / MODELS[key]["path"]
    return p if p.is_dir() else p.parent


def model_record(key: str) -> dict:
    fp = FINGERPRINTS.get(model_dir(key))
    return {"name": key, "label": MODELS[key]["label"], "runtime": MODELS[key]["kind"],
            "dir": str(model_dir(key).relative_to(HOME / "models")) if (HOME / "models") in model_dir(key).parents else model_dir(key).name,
            **fp}


def sign_receipt(body: dict) -> dict | None:
    if not SIGNER:
        return None
    try:
        return SIGNER.sign(body)
    except Exception as e:
        log(f"receipt failed: {e}")
        return None
