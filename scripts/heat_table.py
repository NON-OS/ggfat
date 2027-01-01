"""The numbers `ggfat heat` shows for each part, from its samples."""
from __future__ import annotations

import statistics

SHOWN = {"tok/s": 1, "2nd half": 1, "J/token": 2, "chip J/tok": 2, "start C": 1, "GPU C": 1, "max C": 1, "GPU MHz": 0, "level": 0, "share": 2}     # and their decimals


def summary(rows: list[dict]) -> dict:
    """Energy counts only the samples that have a reading, with the tokens written in them."""
    def joule(name: str) -> float | None:
        known = [r for r in rows if r[name]]
        wrote = sum(r["tokens"] for r in known)
        return sum(r[name] * r["seconds"] for r in known) / wrote if wrote else None
    heat, clock = [r["gpu_C"] for r in rows if r["gpu_C"]], [r["gpu_MHz"] for r in rows if r["gpu_MHz"]]
    took, tail = sum(r["seconds"] for r in rows), rows[len(rows) // 2:]
    return {"tok/s": sum(r["tokens"] for r in rows) / took if took else None, "2nd half": sum(r["tokens"] for r in tail) / (sum(r["seconds"] for r in tail) or 1),
            "J/token": joule("watts"), "chip J/tok": joule("chip_W"), "GPU C": statistics.mean(heat) if heat else None, "max C": max(heat, default=None),
            "GPU MHz": statistics.mean(clock) if clock else None, "level": max((r["level"] for r in rows if r["level"] is not None), default=None),
            "share": statistics.mean(r["share"] for r in rows) if rows else None}


def table(parts: dict[str, dict]) -> str:
    names = [n for n in next(iter(parts.values())) if n in SHOWN]
    return "\n".join([" " * 20 + "".join(f"{n:>11}" for n in names)] + [
        f"{way:20}" + "".join(f"{'--' if row[n] is None else format(row[n], f'.{SHOWN[n]}f'):>11}" for n in names) for way, row in parts.items()])
