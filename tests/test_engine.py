"""The NØNOS engine: which binary runs a model, and how big its expert cache is on each Mac."""

import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

# setdefault: whichever test module imports the server first picks the sandbox for all of them
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import throwaway  # noqa: F401  first: it points the server at throwaway folders
import backend
import engine


def ram(gb):
    out = mock.Mock(stdout=str(gb * 2**30))
    return mock.patch.object(engine.subprocess, "run", return_value=out)


@mock.patch("engine.sys.platform", "darwin")
class CacheSize(unittest.TestCase):
    spec = {"reserve_gb": 8, "experts_gb": 33}

    def test_24_gb_mac(self):
        with ram(24):
            self.assertEqual(backend.moe_cache_mib(self.spec), 10 * 1024)

    def test_bigger_mac_gets_more(self):
        with ram(48):
            self.assertEqual(backend.moe_cache_mib(self.spec), 28 * 1024)

    def test_never_more_than_all_experts(self):
        with ram(128):
            self.assertEqual(backend.moe_cache_mib(self.spec), 33 * 1024)

    def test_small_mac_still_gets_a_cache(self):
        with ram(16):
            self.assertEqual(backend.moe_cache_mib(self.spec), 4 * 1024)
        with ram(8):
            self.assertEqual(backend.moe_cache_mib(self.spec), 1024)


@mock.patch("engine.sys.platform", "linux")
class CacheSizeOnACard(unittest.TestCase):
    def size(self, stdout):
        with mock.patch("engine.subprocess.run", return_value=mock.Mock(stdout=stdout, stderr="")):
            return backend.moe_cache_mib({"reserve_gb": 8, "experts_gb": 33})

    def test_uses_the_biggest_cards_free_memory(self):
        self.assertEqual(self.size("  CUDA0: a (8192 MiB, 7000 MiB free)\n  CUDA1: b (24576 MiB, 23552 MiB free)\n"), 15 * 1024)

    def test_no_card_gets_the_smallest_cache(self):
        self.assertEqual(self.size("Available devices:\n  (none)\n"), 1024)


class Memory(unittest.TestCase):
    def test_a_model_is_not_measured_while_it_works(self):
        b = backend.Backend()
        b.proc, b.state = mock.Mock(pid=7, **{"poll.return_value": None}), "ready"
        with mock.patch.object(backend, "footprint_gb", side_effect=[12.0, 13.0]) as measure:
            b.answering = 1
            self.assertEqual((b.rss_gb(), measure.call_count), (0.0, 0))
            b.answering = 0
            self.assertEqual([b.rss_gb(), b.rss_gb()], [12.0, 12.0])
            b.held = (7, 12.0, 0.0)
            b.answering = 1
            self.assertEqual((b.rss_gb(), measure.call_count), (12.0, 1))
            b.answering = 0
            self.assertEqual((b.rss_gb(), measure.call_count), (13.0, 2))

    def test_a_model_bigger_than_memory_keeps_no_old_chats_in_it(self):
        with mock.patch.object(backend, "moe_cache_mib", return_value=1), mock.patch.object(backend, "engine_binary", return_value="engine"), \
                mock.patch.object(backend.glob, "glob", return_value=[__file__]):
            for key, m in backend.MODELS.items():
                if m["kind"] == "llama":
                    with mock.patch.dict(m, file=None):
                        command = backend.Backend().command(key)
                    kept = [command[command.index(flag) + 1] if flag in command else None for flag in ("--cache-ram", "--ctx-checkpoints")]
                    self.assertEqual(kept, ["0", "3"] if m.get("moe_cache") else [None, None], key)


@mock.patch("engine.sys.platform", "darwin")
class BigReads(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.engine = Path(folder.name) / "engine/bin/llama-server"
        self.engine.parent.mkdir(parents=True)
        self.engine.write_bytes(b"\0..nonos_read: a long prompt..\0")
        for patch in (mock.patch.object(engine, "HOME", Path(folder.name)), mock.patch.dict(os.environ)):
            patch.start()
            self.addCleanup(patch.stop)
        os.environ.pop(engine.READ, None)

    def on(self, gb=24, **change):
        spec = {"engine": "nonos", "moe_cache": {"reserve_gb": 8, "experts_gb": 33}, "args": ["-c", "32768", "-ub", "1024", "-b", "1024"], **change}
        with ram(gb):
            return engine.reads_big(spec)

    def test_only_where_it_was_measured(self):
        self.assertTrue(self.on())
        self.assertFalse(self.on(gb=16))
        self.assertFalse(self.on(moe_cache=None))
        with mock.patch("engine.sys.platform", "linux"):
            self.assertFalse(self.on())

    def test_a_long_context_is_read_in_smaller_chunks(self):
        self.assertEqual([engine.read_chunk(["-c", size]) for size in ("32768", "65536", "262144")], [8192, 4096, 4096])
        long = {"args": ["-c", "262144", "-ub", "1024", "-b", "1024"]}
        self.assertTrue(self.on(moe_cache={"reserve_gb": 9.9, "experts_gb": 33}, **long))
        self.assertFalse(self.on(moe_cache={"reserve_gb": 10.1, "experts_gb": 33}, **long))
        self.assertFalse(self.on(moe_cache={"reserve_gb": 9.9, "experts_gb": 33}))

    def test_never_with_an_engine_from_before(self):
        """It would keep the whole cache next to the room for the big chunks."""
        self.engine.write_bytes(b"an older engine")
        os.utime(self.engine, (1, 1))
        self.assertFalse(self.on())
        self.engine.unlink()
        self.assertFalse(self.on())

    def test_the_user_can_switch_it_off(self):
        os.environ[engine.READ] = "0"
        self.assertFalse(self.on())

    def test_command_and_switches_belong_together(self):
        one = backend.Backend()
        for on in (True, False):
            with mock.patch.object(backend, "reads_big", return_value=on), mock.patch.object(backend, "moe_cache_mib", lambda spec: 10240), \
                    mock.patch.object(backend, "engine_binary", lambda spec: "engine"), mock.patch.object(backend.glob, "glob", lambda p: [str(self.engine)]), \
                    mock.patch.dict(backend.MODELS["qwen38fn"], file=None):
                command, env = one.command("qwen38fn"), one.environment("qwen38fn")
            self.assertEqual(command[command.index("-ub") + 1], "8192" if on else "1024")
            self.assertEqual(env.get(engine.READ), "1024,3072" if on else None)
            self.assertEqual("--spec-draft-n-ubatch" in command, on)


class Binary(unittest.TestCase):
    def test_stock_models_use_llama_server(self):
        self.assertEqual(backend.engine_binary({}), "llama-server")

    def test_engine_models_say_how_to_build_it(self):
        with mock.patch.object(engine, "HOME", Path("/nonexistent")), self.assertRaises(FileNotFoundError) as e:
            backend.engine_binary({"engine": "nonos"})
        self.assertIn("engine/build.sh", str(e.exception))


if __name__ == "__main__":
    unittest.main()


class Footprint(unittest.TestCase):
    def test_parses_units(self):
        import sysinfo
        for text, gb in (("phys_footprint: 11 GB", 11.0), ("phys_footprint: 512 MB", 0.5), ("nothing", 0.0)):
            with mock.patch.object(sysinfo.subprocess, "run", return_value=mock.Mock(stdout=text)):
                self.assertAlmostEqual(sysinfo.footprint_gb(1), gb)


class WarmUp(unittest.TestCase):
    def test_a_dead_server_only_costs_time(self):
        # nothing listens on this port: the warm-up must not raise, the first answer is just slower
        self.assertGreaterEqual(engine.warm_up(9, "x", tokens=1), 0.0)


class DraftPerPurpose(unittest.TestCase):
    def body_for(self, purpose, spec):
        sent = {}

        def fake_open(req, timeout=0):
            sent.update(json.loads(req.data))
            return io.BytesIO(b"data: [DONE]\n")
        b = backend.Backend()
        with mock.patch.dict(backend.MODELS, {"m": spec}), mock.patch.object(b, "ensure"), \
                mock.patch.object(backend, "open_local", fake_open):
            list(b.stream("m", [{"role": "user", "content": "x"}], purpose=purpose))
        return sent

    def test_agent_drafts_further_than_chat(self):
        spec = {"kind": "llama", "draft": {"chat": 3, "agent": 4}}
        self.assertEqual(self.body_for("chat", spec)["speculative.n_max"], 3)
        self.assertEqual(self.body_for("agent", spec)["speculative.n_max"], 4)

    def test_draft_with_a_confidence_cutoff(self):
        spec = {"kind": "llama", "draft": {"chat": {"n": 3, "p_min": 0.5}, "agent": 6}}
        body = self.body_for("chat", spec)
        self.assertEqual((body["speculative.n_max"], body["speculative.p_min"]), (3, 0.5))
        self.assertNotIn("speculative.p_min", self.body_for("agent", spec))

    def test_models_without_a_table_keep_the_server_default(self):
        self.assertNotIn("speculative.n_max", self.body_for("agent", {"kind": "llama"}))
