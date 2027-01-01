"""What one job leaves for the next: the facts GGFAT recorded while it ran, not only what the model said about it.

A job that was cut off has no report at all, and one that failed tends to say that it is done. The plan, the files that were
written, how the tests ended and the last steps are in its events either way."""
from __future__ import annotations

from safety import fence

MOST_FILES = 30
LAST_STEPS = 6
REPORT_CHARS = 3000
TEST_CHARS = 1200            # of the last test run: its end, where the errors are
EARLIER_TASK_CHARS = 600     # a milestone's task repeats the goal and the whole plan, and the next one brings its own
SHOWS = ("path", "command", "pattern", "name", "url")      # what says most about a call, in this order

CARRY_ON = ("{task}\n\nYou were already at work on exactly this task in this folder when it was cut off. Your conversation is gone, the files "
            "are as you left them.\n{facts}\nDo not begin again. Look at the files named here, then do what is still missing.")
FOLLOW_UP = ("This continues earlier work in this same folder.\nEarlier task: {before}\n{report}{facts}\n\nNew task: {task}\n"
             "Start by mapping the folder to see where things stand, then do the new task in the existing project. "
             "Keep its layout and style, and keep every existing test passing.")


def _calls(events: list[dict]) -> list[tuple[str, dict, str]]:
    """Every tool call that came to an end: its name, arguments and result."""
    done, open_call = [], None
    for e in events:
        if e["kind"] == "tool":
            open_call = e
        elif e["kind"] == "result" and open_call and e.get("name") == open_call["name"]:
            done.append((open_call["name"], open_call.get("args") or {}, str(e.get("text", ""))))
            open_call = None
    return done


def _last(events: list[dict], kind: str) -> dict:
    return next((e for e in reversed(events) if e["kind"] == kind), {})


def wrote(events: list[dict]) -> list[str]:
    """The files a job wrote or changed with its tools, each once."""
    return list(dict.fromkeys(str(args.get("path", "")) for name, args, text in _calls(events)
                              if name in ("write_file", "edit_file") and not text.startswith("ERROR")))


def facts(events: list[dict], *, steps: bool) -> str:
    """The plan, the files, the last tests, and with `steps` also what it did last. "" when it had not begun."""
    calls, parts = _calls(events), []
    if plan := _last(events, "plan").get("steps"):
        parts.append("The plan, as it was last ticked:\n" + "\n".join(plan))
    if files := wrote(events):
        more = f" and {len(files) - MOST_FILES} more" if len(files) > MOST_FILES else ""
        parts.append(f"Files it wrote or changed: {', '.join(files[-MOST_FILES:])}{more}")
    if test := _last(events, "gate"):
        said = {"pass": "passed", "fail": "FAILED"}.get(test.get("verdict", ""), "did not run")
        end = fence("run", "", str(test.get("text", ""))[-TEST_CHARS:]) if said == "FAILED" else ""
        parts.append(f"GGFAT's last run of the tests (`{test.get('command', '')}`) {said}.\n{end}".rstrip())
    if steps and calls:
        rows = []
        for name, args, text in calls[-LAST_STEPS:]:
            about = next((str(args[key]) for key in SHOWS if args.get(key)), "")
            rows.append(f"- {name} {about[:160]!r}: {' '.join(text.split())[:200]}")
        parts.append("Its last steps:\n" + fence("steps", "", "\n".join(rows)))
    return "\n\n".join(parts)


def followup(task: str, prior: dict | None) -> str:
    """The task with what came before it, so "now add a --pretty flag" makes sense and a cut-off task goes on."""
    if not prior:
        return task
    left = prior.get("facts", "")
    if prior.get("again"):
        return CARRY_ON.format(task=task, facts=f"What GGFAT recorded:\n{left}" if left else "Nothing was written yet.")
    before = prior["task"]
    before = before if len(before) <= EARLIER_TASK_CHARS else before[:EARLIER_TASK_CHARS].rsplit(" ", 1)[0] + " [...]"
    report = f"Your report then:\n{prior['final'][:REPORT_CHARS]}\n" if prior["final"] else "It ended without a report.\n"
    return FOLLOW_UP.format(before=before, report=report, task=task, facts=f"What GGFAT recorded:\n{left}" if left else "")
