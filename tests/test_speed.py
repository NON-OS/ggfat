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
        ran = []

        @contextlib.contextmanager
        def started(key, command, log, switches):
            ran.append((command[command.index("-ub") + 1], switches["LLAMA_MOE_PROMPT_AHEAD"], command[command.index("--moe-cache-mib") + 1]))
            log.write_text("llama_moe_cache: read ahead for prompts: 9 weights used" if switches["LLAMA_MOE_PROMPT_AHEAD"] != "0" else "")
            yield

        def post(ask):
            return {"timings": {"prompt_n": 4000, "prompt_ms": 50000.0, "prompt_per_second": 80.0},
                    "choices": [{"message": {"content": "other" if len(ran) == 3 else "same"}}]}
        with mock.patch.object(speed, "started", started), mock.patch.object(speed, "post", post), mock.patch.object(speed, "cool_down", lambda: None), \
                mock.patch.object(speed.BACKEND, "command", lambda key: ["x", "--port", "1", "-ub", "1024", "-b", "1024", "--moe-cache-mib", "10240"]), mock.patch("builtins.print"):
            rows = speed.prompts("qwen38fn", self.home)
        self.assertEqual(ran, [("1024", "0", "10240"), ("1024", "3", "10240"), ("4096", "3", "6144"), ("8192", "3", "3072"), ("1024", "0", "10240")])
        self.assertEqual([line.rsplit("   ", 1)[-1] for line in speed.prompt_table(rows).splitlines()[2:]], ["the same", "DIFFERENT", "the same", "the same"])

    def test_where_shows_what_the_engine_said_and_asks_for_a_new_one_when_it_said_nothing(self):
        @contextlib.contextmanager
        def started(key, command, log, switches):
            log.write_text(says.pop(0))
            self.assertEqual(switches["LLAMA_METAL_PROFILE"], "1")
            yield
        with mock.patch.object(speed, "started", started), mock.patch.object(speed, "post", lambda ask: {}), mock.patch.object(speed, "cool_down", lambda: None), \
                mock.patch.object(speed.BACKEND, "command", lambda key: list(NOW)):
            says = ["x\nnonos_prof: 40.0% MUL_MAT_ID\n", ""]
            for want in ("40.0% MUL_MAT_ID", "build it again"):
                self.assertIn(want, speed.where("qwen38fn", Path("helper.gguf"), self.home))

    def test_record_reads_experts_early_on_top_of_the_helper_and_use_keeps_both(self):
        runs = []

        def measure(key, command, extra, tokens, *, log, switches):
            lean = switches.get("LLAMA_MOE_ROUTE_BIAS")
            runs.append(("helper.gguf" in command, switches.get("LLAMA_MOE_EARLY"), lean, "ngram-simple" in command[command.index("--spec-type") + 1]))
            rows = self.rows(every=20.0 if len(runs) in (1, 6) else 20.0 + 5 * len(runs))
            return [{**r, "sha": "another"} for r in rows] if lean else rows
        with mock.patch.object(tuned, "FILE", self.home / "tuned.json"):
            kept, _ = self.measured(measure, asked=("--record",))
            self.assertEqual(runs, [(False, None, None, False), (True, "8", None, True), *[(True, None, "0.25", True)] * 2, (True, None, "6.4", True), (False, None, None, False)])
            self.assertEqual(speed.fastest(kept["rows"]), "helper, 7 ahead, lean 6.4 after the first 4, sooner, copies")      # fastest, but it wrote something else
            with mock.patch.object(speed, "HOME", self.home), mock.patch("builtins.print"):
                speed.use()
            self.assertEqual(tuned.switches("qwen38fn"), {"LLAMA_MOE_EARLY": "8", "LLAMA_METAL_CHUNK": "32", "LLAMA_MOE_QUEUE": "1", tuned.UNPACK: "3"})
            args = json.loads(tuned.FILE.read_text())["qwen38fn"]["args"]
            self.assertIn("helper.gguf", args)
            self.assertEqual(args[-4:], speed.COPIES)               # the fastest of those that write the same
            with mock.patch.object(speed, "HOME", self.home), mock.patch("builtins.print"):
                speed.use(lean=True)
            self.assertEqual(tuned.switches("qwen38fn"), {tuned.LEAN: "6.4", tuned.PROTECT: "4", "LLAMA_METAL_CHUNK": "32", "LLAMA_MOE_QUEUE": "1", tuned.UNPACK: "3"})

    def test_not_waiting_for_the_cpu_has_to_write_the_same(self):
        waits, goes = speed.QUEUE_PAIR
        self.assertEqual({**speed.RECORD[waits], "LLAMA_MOE_QUEUE": "1"}, speed.RECORD[goes])
        slow, fast = self.rows(every=20.0), self.rows(every=30.0)
        self.assertEqual(speed.queue_check({waits: slow, goes: fast}), "GPU does not wait for the CPU: 20.0 -> 30.0 tok/s, the same text")
        self.assertIn("OTHER TEXT in code", speed.queue_check({waits: slow, goes: [{**fast[0], "sha": "another"}, *fast[1:]]}))
        self.assertEqual(speed.queue_check({waits: slow, goes: []}), "")

    def test_a_slow_moment_of_the_machine_is_not_a_gain(self):
        slow, fast = self.rows(every=10.3), self.rows(every=20.9)
        self.assertIn("only once", speed.doubt({speed.NOW: slow, "early 8": fast}))
        self.assertIn("from 10.3 to 20.9", speed.doubt({speed.NOW: slow + fast, "early 8": fast}))
        self.assertEqual(speed.doubt({speed.NOW: fast + self.rows(every=20.0)}), "")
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
        with mock.patch.object(speed.subprocess, "Popen", start), self.assertRaises(OSError):
            speed.measure("qwen38fn", ["engine", "--moe-cache-mib", "1"], {}, 1, log=self.home / "log", switches={"LLAMA_METAL_SPIN_US": "9"})
        self.assertEqual((started["GGML_METAL_NO_RESIDENCY"], started["LLAMA_METAL_SPIN_US"]), ("1", "9"))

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
