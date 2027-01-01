"""No speed we publish is above what the memory allows: the measurements in bench/, the README, the catalog and `ggfat fit`
against formal/NonosFormal/Limits.lean."""

import json
import random
import re
import unittest
from pathlib import Path

import model_sizes
import setup_detect
import setup_fit
from lean_model import verdicts
from model_fit import anatomy, predict
from test_model_fit import gguf, in_memory

ROOT = Path(__file__).resolve().parent.parent
SIZES = json.loads(model_sizes.SIZES.read_text())
M5 = setup_detect.BANDWIDTH["M5"]


def recorded():
    """(what, model, tok/s, tokens, passes) of the answers in bench/. Every pass writes one token of its own, the rest were guessed."""
    for line in (ROOT / "bench/results.jsonl").read_text().splitlines():
        run = json.loads(line)
        for kind in ("chat", "edit"):
            yield f"{run['label']} {kind}", run["model"], run[kind]["gen_tok_s"], run[kind]["gen_tok"], run[kind]["gen_tok"] - run[kind]["accepted"]
    for file in sorted((ROOT / "bench/2026-12-13").rglob("*.json")):
        run = json.loads(file.read_text())
        for a in run.get("wal_384", []):
            yield f"{file.name} {a['run']}", "qwen38fn", a["tok_s"], a["tokens"], a["tokens"] - a["accepted"]
        if (a := run.get("sustained_1000") or {}).get("draft_accepted"):
            yield f"{file.name} long", "qwen38fn", a["tok_s"], a["tokens"], a["tokens"] - a["draft_accepted"]
    table = (ROOT / "bench/2026-12-31/README.md").read_text().split("| tokens per pass |")[1].split("\n\n")[0]
    for row in table.splitlines()[2:]:
        name, *speeds, a_pass = [c.strip(" *") for c in row.strip("|").split("|")]
        for speed in speeds:
            yield f"31 December, {name}", "qwen38fn", float(speed), round(float(a_pass) * 100), 100


class Limits(unittest.TestCase):
    def below(self, claims):
        """claims: (what, tok/s, GB/s, bytes, tokens)"""
        self.assertGreater(len(claims), 1)
        limits = verdicts([f"L {round(gbs * 1e9)} {size} {tokens}" for _, _, gbs, size, tokens in claims])
        for (what, speed, *_), limit in zip(claims, limits, strict=True):
            self.assertLessEqual(speed * 1000, int(limit), f"{what}: {speed} tok/s, and the memory allows {int(limit) / 1000}")

    def test_the_sizes_are_those_of_the_files_in_the_catalog(self):
        for model in model_sizes.CATALOG["models"]:
            known, files = SIZES[model["id"]], {f["name"]: f["bytes"] for f in model["files"]}
            self.assertEqual(known["file_bytes"], [files[name] for name in model_sizes.gguf_source._beside(known["file"])],
                             f"{model['id']} has other files now: run tests/model_sizes.py")

    def test_every_recorded_answer_is_below_the_limit(self):
        self.below([(what, speed, M5, SIZES[model]["pass_bytes"] * passes, tokens) for what, model, speed, tokens, passes in recorded()])

    def test_every_speed_in_the_readme_is_below_the_limit(self):
        most = {}
        for _, model, _, tokens, passes in recorded():
            most[model] = max(most.get(model, (1, 1)), (tokens, passes), key=lambda m: m[0] / m[1])
        claims = []
        for row in re.findall(r"^\| \*\*.* tok/s\*\* \| from the .*$", (ROOT / "README.md").read_text(), re.M):
            model = {"35B": "qwen4u", "180B": "qwen38fn"}[re.search(r"from the (\w+)", row)[1]]
            tokens, passes = most[model]
            numbers = re.findall(r"[\d.]+", row.split("tok/s")[0]) + re.findall(r"and (\d+) on code edits", row)
            claims += [(row[:60], float(n), M5, SIZES[model]["pass_bytes"] * passes, tokens) for n in numbers]
        self.below(claims)

    def test_every_speed_setup_shows_is_below_the_limit(self):
        claims = []
        for model in model_sizes.CATALOG["models"]:
            args = model.get("args", [])
            guesses = int(args[args.index("--spec-draft-n-max") + 1]) if "--spec-draft-n-max" in args else 0
            for chip, gbs in setup_detect.BANDWIDTH.items():
                speed, _ = setup_fit.speed(model, f"Apple {chip}", model_sizes.CATALOG)
                claims.append((f"{model['id']} on {chip}", speed - 0.5, gbs, SIZES[model["id"]]["pass_bytes"], guesses + 1))     # it is rounded
        self.below(claims)

    def test_the_limit_ggfat_fit_shows_is_one(self):
        """A token needs one row of the table of words, so that table does not make the limit lower."""
        source = in_memory(gguf([("token_embd.weight", 3200), ("output.weight", 3200), ("blk.0.attn_q.weight", 3200)]))
        fit = predict(anatomy(source), {"ram_gib": 24, "vram_gib": 0, "disk_gb": 500, "ssd_gbs": 5, "memory_gbs": 153})
        limit, = verdicts([f"L {153 * 10**9} {model_sizes.least_moved(source)} 1"])
        self.assertGreaterEqual(fit["memory_tok_s"] * 1000, int(limit))

    def test_ggfat_fit_does_the_arithmetic_of_the_model(self):
        rng = random.Random(20270111)
        cases, shown = [], []
        for _ in range(200):
            used, count = sorted((rng.randint(1, 16), rng.randint(16, 64)))
            tensors = [("token_embd.weight", 32 * rng.randint(1, 900)), ("blk.0.attn_q.weight", 32 * rng.randint(1, 900)),
                       ("blk.0.ffn_up_exps.weight", 32 * count * rng.randint(1, 90)), ("per_layer_token_embd.weight", 3200)]
            model = anatomy(in_memory(gguf(tensors, [("toy.expert_count", count), ("toy.expert_used_count", used)])))
            gbs, ssd = rng.randint(20, 900), rng.randint(1, 15)
            fit = predict({**model, "experts_gb": 1e3}, {"ram_gib": 24, "vram_gib": 0, "disk_gb": 500, "ssd_gbs": ssd, "memory_gbs": gbs})
            active = tensors[2][1] * used // count
            cases.append(f"L {gbs * 10**9} {tensors[0][1] + tensors[1][1] + active} 1")
            shown.append(fit["memory_tok_s"])
            for hit, speed in fit["ssd_tok_s"].items():
                cases.append(f"L {ssd * 10**9} {active * round(10 - 10 * hit)} 10")
                shown.append(speed)
        for case, speed, limit in zip(cases, shown, verdicts(cases), strict=True):
            self.assertAlmostEqual(speed * 1000 / int(limit), 1, 6, case)


if __name__ == "__main__":
    unittest.main()
