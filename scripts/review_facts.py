#!/usr/bin/env python3
"""Did the last review finish as it should? Reads the saved task and its report, and changes nothing.

  python3 scripts/review_facts.py            the newest review
  python3 scripts/review_facts.py TASK_ID    this one

It says whether there is a report, whether every line it names exists, and whether the second reader looked at it.
It does not say whether the findings are right: that takes a person."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import jobstore
import review_check
import second_look


def newest() -> dict | None:
    """The review that began last."""
    rows = sorted((row for row in jobstore.summaries() if review_check.asked(row["task"])), key=lambda row: row["started"])
    return jobstore.load(rows[-1]["id"]) if rows else None


def reports(job: dict, root: Path) -> list[Path]:
    """The texts the task wrote that are still there."""
    wrote = [str(e.get("args", {}).get("path", "")) for e in job["events"] if e["kind"] == "tool" and e.get("name") in ("write_file", "edit_file")]
    files = [(root / name).resolve() for name in dict.fromkeys(wrote) if name.lower().endswith((".md", ".txt"))]
    return [file for file in files if file.is_relative_to(root) and file.is_file()]


def facts(job: dict) -> list[tuple[bool, str]]:
    root, events = Path(job["root"]).resolve(), job["events"]
    files = reports(job, root)
    text = "\n".join(file.read_text(encoding="utf-8", errors="replace") for file in files)
    places = review_check.places(text)
    wrong = [f"{name}:{line}" for name, line in places if "\n>" not in review_check.quoted(root, [(name, line)])]
    about, last = {e.get("why") for e in events if e["kind"] == "review"}, jobstore.summarize(job)
    found = second_look.findings(text)
    looked = "doubted" in about
    return [
        (any(e["kind"] == "final" for e in events) and last["status"] not in ("running", "stopped", "error"),
         f"the task ended by itself: {last['status']}, {last['steps']} steps, {last['ended'] - last['started']:.0f} s"),
        (bool(files), f"report: {', '.join(file.relative_to(root).as_posix() for file in files) or 'none'}"),
        (bool(places) and not wrong, f"{len(found)} findings name {len(places)} lines; lines that do not exist: {', '.join(wrong) or 'none'}"),
        (looked or 0 < len(found) < second_look.FEWEST,
         "second reader: " + ("looked at it" if looked else f"not asked, it begins at {second_look.FEWEST} findings" if 0 < len(found) < second_look.FEWEST else "did not look")),
    ]


def main() -> None:
    job = jobstore.load(sys.argv[1]) if sys.argv[1:] else newest()
    if job is None:
        raise SystemExit("There is no such review.")
    rows = facts(job)
    print("\n".join(f"{'yes' if good else 'NO ':3}  {text}" for good, text in rows))
    raise SystemExit(not all(good for good, _ in rows))


if __name__ == "__main__":
    main()
