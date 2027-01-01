"""Turns the bench json into one energy table: joules per token for each model and setting we have measured, and, when
a battery size is given, the share of a charge per 1000 tokens. It reads only what the files hold. Where a file gives
joules-per-token but no watts, or watts but no joules, it fills the one from the other and the token rate, and says so.
Model and power state that a 2026-12-13 file does not carry are taken from bench/2026-12-13/README.md, which names them
by folder; nothing is guessed. The share-of-a-charge column is shown only when a real battery size is passed in (on a
Mac, read it from System Information; power.py reports the live draw, not the capacity). A guessed size is never used:
it would read like a measurement."""
from __future__ import annotations

import glob
import json
import os


def _energy_nodes(obj):
    """Every dict under `obj` that holds a token rate and at least one of watts or joules-per-token."""
    if isinstance(obj, dict):
        rate = obj.get("tok_s") or obj.get("gen_tok_s")
        if rate and ("watts" in obj or "joules_per_token" in obj):
            yield obj
        for value in obj.values():
            yield from _energy_nodes(value)
    elif isinstance(obj, list):
        for value in obj:
            yield from _energy_nodes(value)


def _from_readme(relpath: str, date, model: str, power: str) -> tuple[str, str, str, list[str]]:
    """Fill the model, power state and date a 2026-12-13 file does not carry, from bench/2026-12-13/README.md
    (transcribed): all of that day is the Qwen3.8 Flash-Next 180B at IQ2_XS; record/ ran on battery, the rest on the
    charger. Returns what was filled, so the table can say it came from the README and was not recorded in the file."""
    path = relpath.replace("\\", "/")
    of_that_day = "2026-12-13/" in path or str(date).startswith("2026-12-13")
    filled = []
    if model == "unknown" and of_that_day:
        model = "Qwen3.8 Flash-Next IQ2_XS"
        filled.append("model")
    if power == "unrecorded" and "2026-12-13/" in path:
        power = "battery" if "2026-12-13/record" in path else "charger"
        filled.append("power")
    if date is None and of_that_day:
        date = "2026-12-13"
        filled.append("date")
    note = [f"{', '.join(filled)} from README"] if filled else []
    return model, power, date, note


def rows_from(root: str) -> list[dict]:
    """One row per energy measurement found under `root`/bench json. Watts or joules filled from the other when one is
    missing; `missing` names what a file did not record, so the table can show it."""
    rows = []
    for path in sorted(glob.glob(os.path.join(root, "**", "*.json"), recursive=True)):
        try:
            with open(path) as handle:
                doc = json.load(handle)
        except (ValueError, OSError):
            continue
        top = doc if isinstance(doc, dict) else {}
        machine = top.get("machine", {}) if isinstance(top.get("machine"), dict) else {}
        power = machine.get("power") or ("charger" if top.get("on_charger") else "battery" if top.get("on_charger") is False else None)
        date = top.get("date") or top.get("at")
        relpath = os.path.relpath(path, root)
        for node in _energy_nodes(top):
            rate = node.get("tok_s") or node.get("gen_tok_s")
            watts, jpt = node.get("watts"), node.get("joules_per_token")
            if watts is None and jpt is not None:
                watts = round(jpt * rate, 2)
            if jpt is None and watts is not None:
                jpt = round(watts / rate, 3)
            model = top.get("model") or machine.get("model") or "unknown"
            model, power_named, date_named, from_readme = _from_readme(relpath, date, model, power or "unrecorded")
            missing = from_readme + [name for name, val in (("power state", power_named != "unrecorded"), ("date", date_named),
                                                            ("watts (filled from J/token)", node.get("watts"))) if not val]
            rows.append({"file": relpath, "model": model, "power": power_named, "date": date_named or "unrecorded",
                         "setting": top.get("label") or top.get("flags") or os.path.splitext(os.path.basename(path))[0],
                         "tok_s": rate, "watts": watts, "j_per_token": jpt, "missing": missing})
    return rows


def grouped(rows: list[dict]) -> list[dict]:
    """One row per (model, setting, power, date): its mean rate, watts and joules-per-token, and how many runs went into
    it. A setting measured once reads n=1, which is the warning it is."""
    by: dict[tuple, list[dict]] = {}
    for row in rows:
        by.setdefault((row["model"], row["setting"], row["power"], str(row["date"])), []).append(row)
    out = []
    for (model, setting, power, date), got in by.items():
        out.append({"model": model, "setting": setting, "power": power, "date": date, "n": len(got),
                    "tok_s": sum(r["tok_s"] for r in got) / len(got), "watts": sum(r["watts"] for r in got) / len(got),
                    "j_per_token": sum(r["j_per_token"] for r in got) / len(got),
                    "missing": sorted({m for r in got for m in r["missing"]})})
    return out


def render(rows: list[dict], battery_wh: float | None = None) -> str:
    """The table, a row per setting, then a plain note of where the data is too thin to stand on. The share-of-a-charge
    column is shown only when battery_wh is a real measured size."""
    batt = f" {'%batt/1k':>9}" if battery_wh else ""
    head = f"{'model':26} {'setting':22} {'power':10} {'date':16} {'n':>3} {'tok/s':>6} {'W':>6} {'J/tok':>6} {'J/1k':>7}{batt}  notes"
    out = [head, "-" * len(head)]
    for r in sorted(grouped(rows), key=lambda r: (r["model"], r["power"], r["setting"])):
        j1k = r["j_per_token"] * 1000
        pct = f" {j1k / (battery_wh * 3600) * 100:9.3f}" if battery_wh else ""
        out.append(f"{r['model'][:26]:26} {r['setting'][:22]:22} {r['power'][:10]:10} {str(r['date'])[:16]:16} "
                   f"{r['n']:3d} {r['tok_s']:6.2f} {r['watts']:6.2f} {r['j_per_token']:6.3f} {j1k:7.0f}{pct}  {'; '.join(r['missing']) or 'full'}")
    out += ["", *("  - " + line for line in _thin(rows, battery_wh))]
    return "\n".join(["", *out[:2], *out[2:]])


def _thin(rows: list[dict], battery_wh: float | None) -> list[str]:
    models = {r["model"] for r in rows}
    no_power = [r for r in rows if r["power"] in ("unrecorded", None)]
    derived = [r for r in rows if any("filled" in m for m in r["missing"])]
    lines = ["where the data is too thin:",
             f"{len(rows)} energy rows, all from these model(s): {', '.join(sorted(models))}. No other model has energy data.",
             f"{len(no_power)} of {len(rows)} rows still name no power state after the README was read.",
             f"{len(derived)} of {len(rows)} rows have no measured watts; watts there are filled from joules-per-token and the rate.",
             "almost every setting has one run; nothing bounds the run-to-run noise, so small gaps between settings mean little."]
    if not battery_wh:
        lines.append("the share-of-a-charge column is left out: no battery size was given. Pass --battery-wh N to show it.")
    return lines


if __name__ == "__main__":
    import sys
    args = sys.argv[1:]
    wh = None
    if "--battery-wh" in args:
        wh = float(args[args.index("--battery-wh") + 1])
    here = os.path.dirname(os.path.abspath(__file__))
    print(render(rows_from(here if os.path.basename(here) == "bench" else os.path.join(here, "bench")), battery_wh=wh))
