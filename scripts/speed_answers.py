"""`ggfat speed --answers --lighter FILE`: does the 35B still answer right with some of its tables in a lighter format?

30 short coding tasks (bench/short_tasks), each answered once with and once without the file, at temperature 0. Tests the model does not
see say which answers work. They run in the agent's sandbox, without a network."""
from __future__ import annotations

import json
import re
import shutil
import tempfile
from math import comb
from pathlib import Path

import engine

TASKS = Path(__file__).resolve().parent.parent / "bench" / "short_tasks"
ASK = "{}\n\nAnswer with one Python code block that holds everything needed, and nothing else. Use only the standard library. No examples and no tests."
LONGEST = 900                  # tokens of an answer
USED = "nonos_lighter:"        # the engine says so when it takes a table from the file
CHANCE = 0.05                  # a difference that luck makes more often than this says nothing


def task(name: str) -> str:
    text = (TASKS / f"{name}.py").read_text()
    return ASK.format(" ".join(compile(text, name, "exec").co_consts[0].split("\n")))


def code_of(answer: str) -> str:
    """The code block of an answer, the longest one if there are more. All of it when there is none."""
    blocks = re.findall(r"^```\w*\n(.*?)(?:^```|\Z)", answer, re.S | re.M)
    return max(blocks, key=len, default=answer)


def works(name: str, code: str) -> str:
    """An empty string when the tests pass, else what went wrong."""
    import bench_agent         # it brings the whole agent with it, which nothing else here needs
    bench_agent.SANDBOX.mkdir(parents=True, exist_ok=True)
    project = Path(tempfile.mkdtemp(prefix="bench-answer-", dir=bench_agent.SANDBOX)).resolve()
    try:
        (project / "answer.py").write_text(code)
        return bench_agent.check(TASKS, project, f"{name}.py")
    finally:
        shutil.rmtree(project, ignore_errors=True)


def measure(bench, key: str, lighter: Path, folder: Path, names: list[str] | None = None) -> dict[str, dict[str, dict]]:
    """For both ways and every task: the answer, and why it is wrong. `bench` is speed.py."""
    names = names or sorted(p.stem for p in TASKS.glob("*.py"))
    now = bench.BACKEND.command(key)
    now[now.index("--port") + 1] = str(bench.PORT)
    ours = [engine.engine_binary({"engine": "nonos"}), *now[1:], "-lv", "4"]      # without it the engine does not say which tables it took
    rows: dict[str, dict[str, dict]] = {}
    for way, command in {bench.OURS: ours, bench.LIGHTER: [*ours, "--shard", str(lighter.resolve())]}.items():
        log, rows[way] = folder / f"{key}-answers-{len(rows) + 1}.log", {}
        bench.cool_down()
        with bench.started(key, command, log, bench.WHOLE[bench.OURS]):
            if way == bench.LIGHTER and USED not in log.read_text(errors="replace"):
                raise SystemExit("This engine does not use the lighter tables. Build the new one with engine/build.sh, then run this again.")
            for n, name in enumerate(names, 1):
                reply = bench.post(bench.as_chat(key, task(name), LONGEST), 1800)
                said, t = reply["choices"][0]["message"]["content"], reply["timings"]
                wrong = works(name, code_of(said))
                rows[way][name] = {"wrong": wrong, "tokens": t["predicted_n"], "tok_s": t["predicted_per_second"], "cut": t["predicted_n"] >= LONGEST, "answer": said}
                (folder / "answers.json").write_text(json.dumps(rows, indent=1))
                print(f"  {way}, {n}/{len(names)} {name}: {'wrong, ' + wrong[:90] if wrong else 'right'}", flush=True)
    return rows


def by_luck(lost: int, won: int) -> float:
    """How often two equally good ways would differ at least this much toward `lost`, when each task only one gets right is a coin toss."""
    n = lost + won
    return sum(comb(n, k) for k in range(lost, n + 1)) / 2**n


def table(rows: dict[str, dict[str, dict]]) -> str:
    (way, before), (other, after) = rows.items()
    lost = [n for n in before if not before[n]["wrong"] and after[n]["wrong"]]
    won = [n for n in before if before[n]["wrong"] and not after[n]["wrong"]]
    same = sum(before[n]["answer"] == after[n]["answer"] for n in before)
    lines = [f"{w:28}{sum(not r['wrong'] for r in done.values()):3} of {len(done)} right, {sum(r['cut'] for r in done.values())} cut at {LONGEST} tokens"
             for w, done in ((way, before), (other, after))]
    lines += [f"only right with the tables as they are: {len(lost)} {', '.join(lost)}".rstrip(), f"only right with the lighter ones: {len(won)} {', '.join(won)}".rstrip(),
              f"the same answer, letter for letter: {same}"]
    luck = by_luck(len(lost), len(won))
    lines.append("The lighter tables are worse at this." if luck < CHANCE else
                 f"No loss is shown: luck alone gives this or worse in {luck:.0%} of cases. A small loss would not show in {len(before)} tasks.")
    return "\n".join(lines)
