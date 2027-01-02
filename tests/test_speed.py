"""ggfat speed: what it compares, which helper it takes, and that an engine that refuses one setup does not end the rest."""
import time
import contextlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "server"), str(ROOT / "scripts")]
from project_folder import write  # first: it points the server at throwaway folders
import backend
import speed
import tuned

NOW = ["engine", "-m", "big.gguf", "-md", "mtp.gguf", "--spec-type", "draft-mtp", "--spec-draft-n-max", "6", "-ub", "1024", "--port", "8801"]


class Speed(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)

    def test_only_the_drafting_differs(self):
        with mock.patch.object(speed.BACKEND, "command", lambda key: list(NOW)):
            ways = speed.setups("qwen38fn", Path("helper.gguf"))
            self.assertEqual(list(speed.setups("qwen38fn", None)), ["no drafting", "as it is now"])
        plain = ["engine", "-m", "big.gguf", "-ub", "1024", "--port", str(speed.PORT)]
        self.assertEqual(ways["no drafting"], plain)
        self.assertEqual(ways["helper, 7 ahead"], [*plain, "-md", "helper.gguf", "--spec-type", "draft-dflash", "--spec-draft-n-max", "7"])
        self.assertEqual(ways["helper, 60% sure"], [*ways["helper, 7 ahead"], "--spec-draft-p-min", "0.6"])
        self.assertEqual(tuned.without_drafting(ways["helper, 60% sure"]), plain)
        self.assertEqual(ways["as it is now"][:-1], NOW[:-1])

    def test_a_helper_keeps_small_chunks_when_the_model_reads_in_big_ones(self):
        big = speed.engine.in_big_chunks(["engine", "-b", "1024", *NOW[1:]])
        with mock.patch.object(speed.BACKEND, "command", lambda key: list(big)):
            for command in speed.setups("qwen38fn", Path("helper.gguf")).values():
                self.assertEqual([command[command.index(f) + 1] for f in ("-ub", "--spec-draft-n-ubatch")], ["8192", "1024"])

    def test_the_helper_belongs_to_the_model_and_the_smallest_is_taken(self):
        write(self.home, {"Qwen4-35B-A3B-Dflash2/helper.gguf": "x" * 9, "a/Qwen3.8-Flash-Next-DFlash2-BF16.gguf": "x" * 9,
                          "a/Qwen3.8-Flash-Next-DFlash2-Q4_K_M.gguf": "x", "a/Qwen3.8-Flash-Next-IQ2_XS.gguf": ""})
        with mock.patch.object(speed, "LOOK_IN", (self.home,)):
            self.assertEqual(speed.find_helper("qwen38fn").name, "Qwen3.8-Flash-Next-DFlash2-Q4_K_M.gguf")
            self.assertEqual(speed.find_helper("qwen4u").parent.name, "Qwen4-35B-A3B-Dflash2")

    def test_the_gpu_unpacks_the_fastest_way_that_computes_right(self):
        program = write(self.home, {"engine/bin/skip_bench": ""}) / "engine/bin/skip_bench"
        program.chmod(0o755)
        program.write_text("""#!/bin/sh
case $LLAMA_METAL_IQ in 0) ms=100.0 ;; 1) ms=80.0 ;; 2) ms=90.0 ;; 3) ms=50.0 bad=WRONG ;; esac
echo "largest error against the processor: 1.0e-08, ${bad:-fine}"
echo "every expert, one pass   $ms ms"
""")
        said = []
        with mock.patch.object(speed, "HOME", self.home):
            self.assertEqual(speed.gpu(said.append), "1")
            self.assertIn("1.25x", "\n".join(said))
            self.assertIn("both: WRONG", "\n".join(said))
            program.write_text("#!/bin/sh\necho 'every expert, one pass 1.0 ms, WRONG'\n")
            with self.assertRaises(SystemExit):
                speed.gpu(said.append)

    def test_short_names_of_helpers_in_one_folder(self):
        write(self.home, {"models/dflash2/qwen38fn-dflash2-Q8_0.gguf": "x", "models/dflash2/qwen4-dflash2-Q8_0.gguf": "x"})
        with mock.patch.object(speed, "LOOK_IN", (self.home,)):
            self.assertEqual(speed.find_helper("qwen38fn").name, "qwen38fn-dflash2-Q8_0.gguf")
            self.assertEqual(speed.find_helper("qwen4u").name, "qwen4-dflash2-Q8_0.gguf")

    def measured(self, measure, cool_down=lambda: None, asked=("qwen38fn",)):
        """Runs `ggfat speed qwen38fn` with a stand-in for the model. What it kept, and its table."""
        with mock.patch.object(speed, "measure", measure), mock.patch.object(speed, "HOME", self.home), \
                mock.patch.object(speed, "cool_down", cool_down), mock.patch.object(speed, "running", None), \
                mock.patch.object(speed, "other_model_servers", lambda port: []), mock.patch.object(speed, "model_server_on", lambda port: False), \
                mock.patch.object(speed.BACKEND, "command", lambda key: list(NOW)), mock.patch.object(speed, "RECORD_REST", 0), mock.patch.object(speed, "gpu", lambda say: "3"), \
                mock.patch.object(speed, "find_helper", lambda key: Path("helper.gguf")), mock.patch.object(sys, "argv", ["speed", *asked]), \
                mock.patch("builtins.print"):
            speed.main()
        return json.loads(next(self.home.rglob("results.json")).read_text()).get("qwen38fn"), next(self.home.rglob("table.txt")).read_text()

    def test_a_setup_the_engine_refuses_is_said_and_the_others_run(self):
        def measure(key, command, extra, tokens, *, log, switches):
            if "-md" in command and "helper.gguf" in command:
                raise RuntimeError("unknown architecture")
            return self.rows(every=20.0)
        kept, text = self.measured(measure)
        self.assertIn("as it is now          20.0    20.0    20.0    20.0    20.0              2.00", text)
        self.assertEqual(text.count("not measured"), 5)
        self.assertEqual(len(kept["rows"][speed.NOW]), 2 * len(speed.PROMPTS))

    def test_runs_repeats_every_setup_that_often_in_turn(self):
        runs = []
        kept, _ = self.measured(lambda *a, **k: runs.append("helper.gguf" in a[1]) or self.rows(every=20.0), asked=("qwen38fn", "--quick", "--runs", "3"))
        self.assertEqual(runs, [False, True, True, False, False, True])
        self.assertEqual([len(rows) for rows in kept["rows"].values()], [3 * len(speed.PROMPTS)] * 2)

    def test_quick_ends_with_the_present_setup_again(self):
        for asked, other in ((("--engine", "--quick"), "early 8"), (("qwen38fn", "--quick"), "helper, 60% sure")):
            runs = []
            kept, _ = self.measured(lambda *a, runs=runs, **k: runs.append(k["switches"]) or self.rows(every=20.0), asked=asked)
            self.assertEqual((list(kept["rows"]), len(runs)), ([speed.NOW, other], 3))
            shutil.rmtree(self.home / "bench")
            if "--engine" in asked:
                self.assertEqual(runs[1], {**runs[0], **speed.SWITCHES["early 8"]})

    def test_context_compares_with_32k_at_full_precision_and_use_leaves_it_alone(self):
        long = [*NOW, "-c", "131072", "-ctk", "q8_0", "-ctv", "q8_0"] if "-c" not in NOW else [*NOW, "-ctk", "q8_0", "-ctv", "q8_0"]
        commands = []

        def measure(key, command, extra, tokens, *, log, switches):
            commands.append((key, command))
            return self.rows(every=40.0 if "-ctk" not in command else 20.0)
        with mock.patch.dict(globals(), NOW=long), mock.patch.object(tuned, "FILE", self.home / "tuned.json"):
            self.measured(measure, asked=("--context",))
            self.assertEqual([("-ctk" in c, k) for k, c in commands], [(True, "qwen4u"), (False, "qwen4u"), (False, "qwen4u"), (True, "qwen4u")])
            self.assertEqual(commands[1][1][commands[1][1].index("-c") + 1], "32768")
            with mock.patch.object(speed, "HOME", self.home), mock.patch("builtins.print"):
                speed.use()
            self.assertFalse(tuned.FILE.exists())

    def test_prompt_runs_the_present_way_first_and_last_and_says_when_an_answer_differs(self):
        ran, helper = [], []

        @contextlib.contextmanager
        def started(key, command, log, switches):
            ran.append((command[command.index("-ub") + 1], switches.get("LLAMA_MOE_READ"), command[command.index("--moe-cache-mib") + 1]))
            helper.append(command[command.index("--spec-draft-n-ubatch") + 1] if "--spec-draft-n-ubatch" in command else None)
            log.write_text("set_reading: nonos_read: a long prompt, changed in 782 ms\nset_reading: nonos_read: back to the whole expert cache, changed in 900 ms" if switches[speed.engine.READ] else "")
            yield

        def post(ask):
            return {"timings": {"prompt_n": 4000, "prompt_ms": 50000.0, "prompt_per_second": 80.0, "predicted_per_second": 20.0},
                    "choices": [{"message": {"content": "other" if len(ran) == 2 else "same"}}]}
        with mock.patch.object(speed, "started", started), mock.patch.object(speed, "post", post), mock.patch.object(speed, "cool_down", lambda: None), \
                mock.patch.object(speed.BACKEND, "command", lambda key: ["x", "--port", "1", "-ub", "1024", "-b", "1024", "--moe-cache-mib", "10240"]), mock.patch("builtins.print"):
            rows = speed.prompts("qwen38fn", self.home)
        self.assertEqual(ran, [("1024", "", "10240"), ("8192", "1024,3072", "10240"), ("1024", "", "10240")])
        self.assertEqual(helper, ["1024"] * 3)      # the MTP head keeps its small chunks
        self.assertEqual([line.rsplit("   ", 1)[-1] for line in speed.prompt_table(rows).splitlines()[2:]], ["DIFFERENT", "the same"])
        self.assertEqual([r["changed_ms"] for r in rows], [[], [782, 900], []])

    def test_groups_are_switched_on_only_where_they_are_named_and_an_older_engine_is_stopped_before_bigger_chunks(self):
        ran, knows = [], True

        @contextlib.contextmanager
        def started(key, command, log, switches):
            ran.append((command[command.index("-ub") + 1], switches["LLAMA_MOE_READ"], switches["LLAMA_QSA_GROUP"]))
            log.write_text("changed in 1 ms\n" + ("nonos_qsa: sparse attention takes 1024 tokens at a time" if knows and switches["LLAMA_QSA_GROUP"] != "0" else ""))
            yield
        timings = {"prompt_n": 4000, "prompt_ms": 50000.0, "prompt_per_second": 80.0, "predicted_per_second": 20.0}
        with mock.patch.object(speed, "started", started), mock.patch.object(speed, "cool_down", lambda: None), mock.patch("builtins.print"), \
                mock.patch.object(speed, "post", lambda ask: {"timings": timings, "choices": [{"message": {"content": "same"}}]}), \
                mock.patch.object(speed.BACKEND, "command", lambda key: ["x", "--port", "1", "-ub", "1024", "-b", "1024", "--moe-cache-mib", "10240"]):
            speed.prompts("qwen38fn", self.home, speed.GROUPED)
            every = [("4096", "1024,3072", "0"), ("4096", "1024,3072", "1024"), ("8192", "1024,3072", "1024"), ("12288", "1024,1024", "1024")]
            self.assertEqual(ran, [*every, every[0]])
            ran.clear()
            speed.prompts("qwen38fn", self.home, speed.GROUPED, runs=2)
            self.assertEqual(ran, [*every, *reversed(every)])
            ran.clear()
            knows = False
            with self.assertRaisesRegex(SystemExit, "engine/build.sh"):
                speed.prompts("qwen38fn", self.home, speed.GROUPED)
            self.assertEqual(ran, every[:2])

    def test_after_a_long_prompt_changes_one_thing_at_a_time(self):
        asked, rests = [], []

        @contextlib.contextmanager
        def started(key, command, log, switches):
            log.write_text("")
            yield

        def post(ask):
            asked.append(ask)
            return {"timings": {"prompt_n": 5, "predicted_n": 100, "predicted_ms": 6000.0, "predicted_per_second": 16.7, "draft_n": 120, "draft_n_accepted": 40},
                    "choices": [{"message": {"content": "same"}}]}
        with mock.patch.object(speed, "started", started), mock.patch.object(speed, "post", post), mock.patch.object(speed, "cool_down", lambda: rests.append(len(asked))), \
                mock.patch.object(speed.BACKEND, "command", lambda key: list(NOW)), mock.patch.object(tuned, "FILE", self.home / "tuned.json"), mock.patch("builtins.print"):
            table = speed.after_table(speed.after("qwen38fn", self.home)).splitlines()
        self.assertEqual(rests, [0, 2, 3, 4])           # not between reading the prompt and the first answer
        self.assertEqual([a["cache_prompt"] for a in asked], [False, True, True, True, True])
        self.assertEqual([a["speculative.n_max"] for a in asked], [3, 3, 3, 3, 6])
        self.assertEqual(asked[1]["messages"], asked[3]["messages"])
        self.assertNotEqual(asked[1]["messages"], asked[2]["messages"])
        self.assertIn("100", table[1])               # 60 passes in 6 s
        self.assertIn("40 of 120", table[1])

    def test_hot_warms_up_once_and_reads_the_page_once_for_each_way(self):
        started_with, asked, heat = [], [], [0]

        @contextlib.contextmanager
        def started(key, command, log, switches):
            started_with.append((command[command.index("--poll") + 1:] if "--poll" in command else [], "helper.gguf" in command, tuned.LEAN in switches))
            yield

        def post(ask):
            asked.append(ask)
            heat[0] += 1
            read = 3000 if "Explain in detail" in ask["messages"][0]["content"] else 20
            return {"timings": {"prompt_n": read, "prompt_ms": 25000.0, "predicted_n": 300, "predicted_ms": 30000.0, "predicted_per_second": 10.0, "draft_n_accepted": 150},
                    "choices": [{"message": {"content": "same"}}]}
        watch = mock.Mock(**{"take.return_value": {"chip W": 9.5}})
        with mock.patch.object(speed, "started", started), mock.patch.object(speed, "post", post), mock.patch.object(speed.power, "thermal_level", lambda: heat[0]), \
                mock.patch.object(speed.chip, "Watch", lambda: watch), mock.patch.object(speed.BACKEND, "command", lambda key: list(NOW)), \
                mock.patch.object(tuned, "FILE", self.home / "tuned.json"), mock.patch("builtins.print"):
            table = speed.hot_table(speed.hot("qwen38fn", Path("helper.gguf"), self.home)).splitlines()
        self.assertEqual(started_with, [([], False, False), (["0"], False, False), (["0", "--threads", "1"], False, False), ([], False, False), ([], True, False),
                                        ([], True, True), ([], False, False)])
        self.assertEqual(len(asked), speed.HOT + 3 * 7)       # it writes only until the chip is hot, once
        self.assertEqual(len(table), 1 + 3 * 7)
        for part in ("3000", "25.0", "10.0", "200", "9.5", "the same"):
            self.assertIn(part, table[1])

    def test_where_shows_what_the_engine_said_and_asks_for_a_new_one_when_it_said_nothing(self):
        @contextlib.contextmanager
        def started(key, command, log, switches):
            log.write_text(says.pop(0))
            self.assertEqual(switches["LLAMA_METAL_PROFILE"], "1")
            yield
        with mock.patch.object(speed, "started", started), mock.patch.object(speed, "post", lambda ask, timeout: {}), mock.patch.object(speed, "cool_down", lambda: None), \
                mock.patch.object(speed.BACKEND, "command", lambda key: list(NOW)):
            says = ["x\nnonos_prof: 40.0% MUL_MAT_ID\n", ""]
            for want in ("40.0% MUL_MAT_ID", "build it again"):
                self.assertIn(want, speed.where("qwen38fn", Path("helper.gguf"), self.home))

    def test_where_runs_the_35b_as_it_is_on_our_engine(self):
        seen = []

        @contextlib.contextmanager
        def started(key, command, log, switches):
            seen.append((command[0], "helper.gguf" in command, tuned.LEAN in switches))
            log.write_text("nonos_prof: 40.0% MUL_MAT_ID\n")
            yield
        with mock.patch.object(speed, "started", started), mock.patch.object(speed, "post", lambda ask, timeout: {}), mock.patch.object(speed, "cool_down", lambda: None), \
                mock.patch.object(speed.BACKEND, "command", lambda key: list(NOW)), mock.patch.object(speed.engine, "engine_binary", lambda spec: "ours"):
            self.assertIn("40.0%", speed.where("qwen4u", Path("helper.gguf"), self.home))
        self.assertEqual(seen, [("ours", False, False)])

    def test_where_reads_the_long_prompt_in_big_chunks_and_writes_next_to_nothing(self):
        seen, asked = [], []

        @contextlib.contextmanager
        def started(key, command, log, switches):
            seen.append((command, switches))
            log.write_text("nonos_prof: 40.0% FLASH_ATTN_EXT\n")
            yield
        with mock.patch.object(speed, "started", started), mock.patch.object(speed, "post", lambda ask, timeout: asked.append(ask)), \
                mock.patch.object(speed, "cool_down", lambda: None), mock.patch.object(speed.BACKEND, "command", lambda key: ["engine", "-b", "1024", *NOW[1:]]):
            self.assertIn("FLASH_ATTN_EXT", speed.where("qwen38fn", Path("helper.gguf"), self.home, reading=True))
        (command, switches), = seen
        self.assertEqual([command[command.index(f) + 1] for f in ("-b", "-ub", "--spec-draft-n-ubatch")], ["8192", "8192", "1024"])
        self.assertEqual((switches[speed.engine.READ], switches["LLAMA_METAL_PROFILE"], tuned.LEAN in switches), ("1024,3072", "1", False))
        self.assertEqual((asked[0]["max_tokens"], asked[0]["messages"][0]["content"]), (1, speed.long_question()))

    def test_handover_is_measured_against_the_fast_mode_and_never_kept_by_use(self):
        runs = []

        def measure(key, command, extra, tokens, *, log, switches):
            runs.append((switches.get(tuned.LEAN), switches.get(tuned.JOINT), switches.get(speed.HANDOVER)))
            log.write_text("llama_moe_cache: hand-over: 9 of 9 passes B were sent ahead of their experts\n" if engine_knows else "")
            return self.rows(every=40.0 if speed.HANDOVER in switches else 20.0)
        engine_knows = True
        self.measured(measure, asked=("--record", "--handover", "--runs", "1"))
        self.assertEqual(sorted(runs, key=str), [("6.4", "0.3", "1"), ("6.4", "0.3", None), (None, None, None)])
        with mock.patch.object(tuned, "FILE", self.home / "tuned.json"), mock.patch.object(speed, "HOME", self.home), mock.patch("builtins.print"):
            speed.use(lean=True)
            self.assertNotIn(speed.HANDOVER, tuned.switches("qwen38fn"))
        engine_knows = False
        with self.assertRaisesRegex(SystemExit, "engine/build.sh"):
            self.measured(measure, asked=("--record", "--handover"))
        with self.assertRaisesRegex(SystemExit, "goes with --record"):
            self.measured(measure, asked=("--handover",))

    def test_everything_against_pauses_is_measured_with_and_without_in_one_setup(self):
        runs = []

        def measure(key, command, extra, tokens, *, log, switches):
            runs.append(tuple(switches.get(name) for name in (tuned.LEAN, tuned.JOINT, speed.KEPT, speed.HANDOVER)))
            log.write_text("hand-over: 9 of 9\n" + ("nonos_graphs: kept one\n" if engine_knows else ""))
            return self.rows(every=20.0)
        engine_knows = True
        self.measured(measure, asked=("--record", "--pauses", "--runs", "1"))
        self.assertEqual(sorted(runs, key=str), sorted([(None,) * 4, *(("6.4", "0.3", kept, ahead) for kept in (None, "16") for ahead in (None, "1"))], key=str))
        engine_knows = False
        with self.assertRaisesRegex(SystemExit, "cannot keep graphs yet"):
            self.measured(measure, asked=("--record", "--pauses"))
        with self.assertRaisesRegex(SystemExit, "goes with --record"):
            self.measured(measure, asked=("--pauses",))

    def test_lighter_tables_are_measured_against_the_same_engine_without_them(self):
        runs, file = [], self.home / "lighter.gguf"
        file.write_bytes(b"GGUF")

        def measure(key, command, extra, tokens, *, log, switches):
            runs.append((command[0], command[-2:] == ["--shard", str(file.resolve())]))
            log.write_text("")
            return self.rows(every=20.0)
        with mock.patch.object(speed.engine, "engine_binary", lambda spec: "ours"):
            self.measured(measure, asked=("--record", "qwen4u", "--lighter", str(file), "--runs", "1"))
        self.assertEqual(sorted(runs), sorted([(NOW[0], False), ("ours", False), ("ours", True)]))
        for asked in (("--record", "--lighter", str(file)), ("--record", "qwen4u", "--lighter", str(self.home / "none.gguf"))):
            with self.assertRaisesRegex(SystemExit, "--lighter goes with"):
                self.measured(measure, asked=asked)

    def test_record_leans_and_use_keeps_that_only_when_asked(self):
        runs = []

        def measure(key, command, extra, tokens, *, log, switches):
            lean = switches.get(tuned.LEAN)
            runs.append(("helper.gguf" in command, lean, switches.get(tuned.JOINT), switches.get("LLAMA_MOE_EARLY"), command[-4:] == speed.COPIES, tuned.COPY in switches))
            rows = self.rows(every=20.0 if len(runs) in (1, 5) else 20.0 + 5 * len(runs))
            return [{**r, "sha": "another"} for r in rows] if lean else rows
        with mock.patch.object(tuned, "FILE", self.home / "tuned.json"):
            kept, _ = self.measured(measure, asked=("--record",))
            now, sure = (False, None, None, None, False, False), (True, "6.4", "0.3", None, True)
            self.assertEqual(runs, [now, (True, "6.4", None, None, True, False), (*sure, False), (*sure, True), now])
            self.assertEqual(speed.fastest(kept["rows"]), "helper while 30% sure of all, lean 6.4, steady copies")
            with mock.patch.object(speed, "HOME", self.home), mock.patch("builtins.print"):
                speed.use()
                self.assertFalse(tuned.FILE.exists())               # all of them may change words
                speed.use(lean=True)
            self.assertEqual(tuned.switches("qwen38fn"), {**speed.BEST, tuned.JOINT: "0.3", tuned.COPY: "1", tuned.UNPACK: "3"})
            args = json.loads(tuned.FILE.read_text())["qwen38fn"]["args"]
            self.assertIn("helper.gguf", args)
            self.assertEqual(args[-4:], speed.COPIES)

    def test_the_35b_on_our_engine_is_measured_and_not_kept(self):
        runs = []

        def measure(key, command, extra, tokens, *, log, switches):
            self.assertEqual((key, tuned.LEAN in switches, tuned.COPY in switches), ("qwen4u", False, command[-4:] == speed.LONG_COPIES))
            runs.append((command[0], "helper.gguf" in command, switches.get(tuned.JOINT), tuned.COPY in switches, switches.get(tuned.WORDS)))
            return self.rows(every=20.0 if len(runs) in (1, 7) else 30.0)
        with mock.patch.object(tuned, "FILE", self.home / "tuned.json"), mock.patch.object(speed.engine, "engine_binary", return_value="ours"):
            self.measured(measure, asked=("--record", "qwen4u"))
            now = ("engine", False, None, False, None)
            self.assertEqual(runs, [now, ("ours", False, None, False, None), ("ours", False, None, False, "98304"), ("ours", True, None, False, None),
                                    ("ours", True, "0.3", False, None), ("ours", True, "0.3", True, None), now])
            with mock.patch.object(speed, "HOME", self.home), mock.patch("builtins.print"):
                speed.use()
            self.assertFalse(tuned.FILE.exists())

    def test_the_way_that_misspelt_a_word_is_never_kept(self):
        kept = {"qwen38fn": {"rows": {speed.NOW: self.rows(every=20.0) * 2, "need": self.rows(every=40.0)}, "commands": {speed.NOW: list(NOW), "need": list(NOW)},
                             "env": {speed.NOW: {}, "need": {tuned.NEED: "0.2"}}}}
        write(self.home, {"bench/draft-1/results.json": json.dumps(kept)})
        with mock.patch.object(speed, "HOME", self.home), mock.patch.object(tuned, "keep") as keep, mock.patch("builtins.print"):
            speed.use(lean=True)
        self.assertNotIn(tuned.NEED, str(keep.call_args_list))

    def test_a_slow_moment_of_the_machine_is_not_a_gain(self):
        slow, fast = self.rows(every=10.3), self.rows(every=20.9)
        self.assertIn("only once", speed.doubt({speed.NOW: slow, "early 8": fast}))
        self.assertIn("from 10.3 to 20.9", speed.doubt({speed.NOW: slow + fast, "early 8": fast}))
        self.assertEqual(speed.doubt({speed.NOW: fast + self.rows(every=20.0)}), "")
        self.assertIn("the charger", speed.doubt({speed.NOW: [{**r, "charger": False} for r in fast], "early 8": [{**r, "charger": True} for r in fast]}))
        write(self.home, {"bench/draft-1/results.json": json.dumps({"qwen38fn": {"rows": {speed.NOW: slow, "early 8": fast}, "switches": speed.SWITCHES}})})
        with mock.patch.object(speed, "HOME", self.home), mock.patch.object(tuned, "keep") as keep, mock.patch("builtins.print") as said:
            speed.use()
        keep.assert_not_called()
        self.assertIn("Measure again", said.call_args.args[0])

    def test_a_slow_first_run_is_measured_again(self):
        speeds = iter([10.3, 22.0, 20.9, 20.8])
        kept, _ = self.measured(lambda *a, **k: self.rows(every=next(speeds)), asked=("--engine", "--quick"))
        self.assertEqual([r["tok_s"] for r in kept["rows"][speed.NOW][::len(speed.PROMPTS)]], [20.9, 20.8])
        self.assertEqual((kept["slow_start"][0]["tok_s"], speed.doubt(kept["rows"]), speed.fastest(kept["rows"])), (10.3, "", "early 8"))

    def test_swings_shows_the_chip_next_to_every_answer(self):
        program = self.home / "macmon"
        sample = {"gpu_freq_mhz": 1400, "gpu_active_ratio": 0.6, "pcpu_freq_mhz": 3000, "chip_power": 20.4, "temp": {"gpu_temp_avg": 71.2}, "disk_read": 9e8}
        idle = {"gpu_freq_mhz": 300, "gpu_active_ratio": 0.01, "temp": None}
        program.write_text(f"#!/bin/sh\necho 'not json'\necho '{json.dumps(sample)}'\necho '{json.dumps(idle)}'\nexec sleep 30\n")
        program.chmod(0o755)
        model = {"timings": {"predicted_per_second": 20.0}, "choices": [{"message": {"content": "x"}}]}

        def answer(ask):
            time.sleep(0.1)
            return model
        with mock.patch.object(speed, "started", lambda *a: contextlib.nullcontext()), mock.patch.object(speed, "post", answer), \
                mock.patch.object(speed.BACKEND, "command", lambda key: list(NOW)), mock.patch.object(speed, "cool_down", lambda: None), \
                mock.patch.object(speed, "REST_SECONDS", 0), mock.patch.object(speed.chip, "squeezed", lambda: {"swapped in MiB": 5.0}), \
                mock.patch.object(speed.chip.shutil, "which", lambda name: str(program)), mock.patch("builtins.print"):
            rows = speed.swings("qwen38fn", self.home)
        self.assertEqual((len(rows), [r["rested"] for r in rows].index(True)), (speed.ANSWERS, speed.RESTS_BEFORE))
        seen = speed.chip.average([sample, idle])
        self.assertEqual((seen["gpu MHz"], seen["gpu C"], round(seen["SSD MB/s"])), (1400, 71.2, 900))
        self.assertIn("after a minute's rest", speed.chip.table(rows).splitlines()[speed.RESTS_BEFORE + 1])
        self.assertIn("swapped in MiB", speed.chip.table(rows).splitlines()[0])

    def test_ctrl_c_shows_what_was_measured(self):
        waits = iter([None, None, KeyboardInterrupt])

        def cool_down():
            if stop := next(waits):
                raise stop
        kept, text = self.measured(lambda *a, **k: self.rows(every=20.0), cool_down)
        self.assertEqual(sum(len(rows) for rows in kept["rows"].values()), 2 * len(speed.PROMPTS))
        self.assertIn("20.0", text)

    def test_where_the_time_goes_is_read_from_the_log(self):
        log = """0.9 I llama_moe_cache: 480 layer fills, waiting for the router 200.0 ms, reading experts 900.0 ms, whole fill 13.9 ms (per fill 270 / 4021 / 291 us)
0.9 I llama_moe_cache: ubatch <= 8: hits = 9, misses = 1 (0 on the CPU), hit rate = 90.00%, uploaded = 1187.87 MiB
nonos_gpu: 100 command buffers, GPU busy 1000.0 ms of 2000.0 ms (50.0%), 10.000 ms per buffer"""
        self.assertEqual(speed.where_time_goes(log), "GPU at work 50% of the time at 10.00 ms a step, SSD reading 45%, waiting for the router 10%, 90.00% of the experts were in memory")
        log += "\nnonos_gaps: GPU at work 1000.0 ms, still <20 us: 20.0 ms (9), <100 us: 100.0 ms (8), longer: 880.0 ms (2)"
        self.assertIn("GPU still <20 us 1%, <100 us 5%, longer 44%", speed.where_time_goes(log))
        log += "nonos_passes: writing: 90 passes, 6.9 tokens, 163.50 ms each, GPU at work 101.50 ms, still 62.00 ms, 20.40 ms of it during a read\n"
        self.assertIn("a writing pass of 7 tokens 164 ms with the GPU still for 62, 20 of them during a read", speed.where_time_goes(log))
        log += "nonos_pauses: under 20000 us: 978, 200.0 ms: choosing 20.0 ms, graph 100.0 ms, inputs 10.0 ms, reading experts 60.0 ms, the rest 10.0 ms\n"
        self.assertIn("pauses under 20000 us 10.0% (choosing 1.0%, graph 5.0%, inputs 0.5%, reading experts 3.0%, the rest 0.5%)", speed.where_time_goes(log))
        self.assertEqual(speed.where_time_goes("the 35B says nothing"), "")

    def rows(self, **tok_s):
        return [{"prompt": p, "tok_s": tok_s.get(p, tok_s["every"]), "per_pass": 2.0} for p in speed.PROMPTS]

    def test_faster_on_average_but_slow_at_edits_is_not_the_fastest(self):
        now = self.rows(every=40, edit=190)
        self.assertEqual(speed.fastest({speed.NOW: now, "a": self.rows(every=120, edit=90)}), speed.NOW)
        self.assertEqual(speed.fastest({speed.NOW: now, "a": self.rows(every=41, edit=190)}), speed.NOW)
        self.assertEqual(speed.fastest({speed.NOW: now, "a": self.rows(every=60, edit=185), "b": self.rows(every=70, edit=185)}), "b")
        self.assertEqual(speed.fastest({"a": now}), speed.NOW)

    def test_the_measured_model_runs_with_the_settings_of_the_dashboard(self):
        started = {}

        def start(command, **more):
            started.update(more["env"])
            raise OSError("enough")
        with mock.patch.object(backend, "reads_big", return_value=False), mock.patch.object(speed.subprocess, "Popen", start), self.assertRaises(OSError), \
                mock.patch.object(speed.run_facts, "facts", lambda command, environment: {"command": command, "spin": environment["LLAMA_METAL_SPIN_US"]}):
            speed.measure("qwen38fn", ["engine", "--moe-cache-mib", "1"], {}, 1, log=self.home / "01-now.log", switches={"LLAMA_METAL_SPIN_US": "9"})
        self.assertEqual((started["GGML_METAL_NO_RESIDENCY"], started["LLAMA_METAL_SPIN_US"]), ("1", "9"))
        kept = json.loads((self.home / "01-now.facts.json").read_text())      # what it was measured with stays next to its log
        self.assertEqual(kept, {"command": ["engine", "--moe-cache-mib", "1"], "spin": "9"})

    def test_a_switch_is_used_when_it_is_faster_and_never_when_it_writes_something_else(self):
        def rows(tok_s, sha):
            return [{**r, "sha": sha} for r in self.rows(every=tok_s)]
        measured = {speed.NOW: rows(20, "a") * 2, "early 8": rows(25, "a"), "early 12": rows(40, "b")}
        self.assertEqual(speed.other_answers(measured), ["early 12"])
        switches = {speed.NOW: {}, **speed.SWITCHES}
        write(self.home, {"bench/draft-1/results.json": json.dumps({"qwen38fn": {"commands": {}, "switches": switches, "rows": measured}})})
        with mock.patch.object(speed, "HOME", self.home), mock.patch.object(tuned, "FILE", self.home / "tuned.json"), mock.patch("builtins.print"):
            tuned.keep("qwen38fn", 1, 1, args=["--spec-type", "x"])
            speed.use()
            self.assertEqual(speed.BACKEND.environment("qwen38fn")["LLAMA_MOE_EARLY"], "8")
            self.assertEqual(tuned.drafting("qwen38fn"), ["--spec-type", "x"])      # the drafting measured before stays
            self.assertNotIn("LLAMA_MOE_EARLY", speed.BACKEND.environment("qwen4u"))
            write(self.home, {"tuned.json": '{"qwen38fn": {"env": {"PATH": "/evil", "LLAMA_METAL_SPIN_US": "5"}}}'})
            self.assertEqual(tuned.switches("qwen38fn"), {"LLAMA_METAL_SPIN_US": "5"})

    def test_the_fastest_setup_is_used_until_its_helper_is_gone_or_it_is_reset(self):
        write(self.home, {"helper.gguf": "x", "m/big.gguf": "x"})
        model = {"kind": "llama", "path": "m", "label": "Big", "draft": {"chat": 3},
                 "args": ["-c", "4096", "--spec-type", "draft-mtp,ngram-simple", "--spec-draft-n-max", "2", "--jinja"]}
        for patch in (mock.patch.object(speed, "HOME", self.home), mock.patch.object(backend, "HOME", self.home),
                      mock.patch.object(tuned, "FILE", self.home / "tuned.json"), mock.patch.dict(backend.MODELS, {"qwen4u": model})):
            patch.start()
            self.addCleanup(patch.stop)
        normal = speed.BACKEND.command("qwen4u")
        ways = speed.setups("qwen4u", self.home / "helper.gguf")
        kept = {"qwen4u": {"commands": ways, "rows": {w: self.rows(every=60 if w == "helper, 60% sure" else 40) * 2 for w in ways}}}
        write(self.home, {"bench/draft-1/results.json": json.dumps(kept)})
        with mock.patch("builtins.print"):
            speed.use()
        command = speed.BACKEND.command("qwen4u")
        self.assertEqual(command[command.index("--spec-type") + 1], "draft-dflash,ngram-simple")
        self.assertEqual((command.count("--spec-type"), command[command.index("--spec-draft-p-min") + 1]), (1, "0.6"))
        self.assertIn("--jinja", command)
        (self.home / "helper.gguf").unlink()
        self.assertEqual(speed.BACKEND.command("qwen4u"), normal)
        write(self.home, {"helper.gguf": "x"})
        tuned.reset()
        self.assertEqual(speed.BACKEND.command("qwen4u"), normal)


if __name__ == "__main__":
    unittest.main()
