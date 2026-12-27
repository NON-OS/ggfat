"""The fit check: reads real GGUF headers, refuses broken ones, and gets the arithmetic right."""
import contextlib
import io
import os
import struct
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

os.environ.setdefault("NONOS_LOCAL_SANDBOX", tempfile.mkdtemp(prefix="nl-sandbox-"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import fit_command
import gguf_source
import ssd_speed
from gguf_header import parse_header, read_header
from model_fit import anatomy, predict, report

U32, STRING = 4, 8


def text(value: str) -> bytes:
    return struct.pack("<Q", len(value)) + value.encode()


def gguf(tensors, settings=()) -> bytes:
    """A GGUF file with zeroed weights. tensors: (name, bytes); settings: (key, number or string)."""
    settings = [("general.architecture", "toy"), *settings]
    out = b"GGUF" + struct.pack("<IQQ", 3, len(tensors), len(settings))
    for key, value in settings:
        out += text(key) + (struct.pack("<I", STRING) + text(value) if isinstance(value, str) else struct.pack("<II", U32, value))
    offset = 0
    for name, size in tensors:
        out += text(name) + struct.pack("<IQIQ", 1, size, 24, offset)
        offset += size
    return out + b"\0" * (-len(out) % 32) + b"\0" * offset


SETTINGS = [("toy.expert_count", 8), ("toy.expert_used_count", 2)]
TENSORS = [("token_embd.weight", 3200), ("blk.0.attn_q.weight", 320), ("blk.0.ffn_up_exps.weight", 6400),
           ("blk.1.ffn_up_exps.weight", 6400), ("per_layer_token_embd.weight", 9600)]


def in_memory(data: bytes):
    return [(lambda offset, count: data[offset:offset + count], len(data))]


class Header(unittest.TestCase):
    def test_splits_a_sharded_model_into_its_parts(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "m-00001-of-00002.gguf").write_bytes(gguf([], SETTINGS))
            Path(folder, "m-00002-of-00002.gguf").write_bytes(gguf(TENSORS))
            model = anatomy(gguf_source.open_local(Path(folder, "m-00001-of-00002.gguf")))
        sizes = [round(model[part] * 1e9) for part in ("dense_gb", "experts_gb", "tables_gb", "active_gb")]
        self.assertEqual(sizes, [3520, 12800, 9600, 3200])

    def test_every_cut_and_every_flipped_byte_is_read_or_refused(self):
        good = gguf(TENSORS, SETTINGS)
        header = len(good) - sum(size for _, size in TENSORS)
        for i in range(header):
            for data in (good[:i], good[:i] + bytes([good[i] ^ 0xFF]) + good[i + 1:header]):
                with contextlib.suppress(ValueError):
                    anatomy(in_memory(data))

    def test_refuses_a_header_that_claims_too_much(self):
        with self.assertRaises(ValueError):
            parse_header(b"GGUF" + struct.pack("<IQQ", 3, 2**60, 0), 100)

    def test_refuses_text_where_a_number_belongs(self):
        for settings in ([("general.alignment", "x")], [("general.alignment", 0)], [("toy.expert_count", "many")]):
            with self.assertRaises(ValueError):
                anatomy(in_memory(gguf(TENSORS, settings)))

    def test_refuses_an_empty_file(self):
        with self.assertRaises(ValueError):
            read_header(*in_memory(b"")[0])


class Predict(unittest.TestCase):
    # DeepSeek V4.1-Flash 1214 IQ2_XXS, sizes read from its header
    MODEL = {"name": "x", "total_gb": 222.9, "dense_gb": 6.1, "tables_gb": 84.7, "experts_gb": 132.1, "active_gb": 2.06,
             "expert_count": 384, "expert_layers": 40}
    MAC = {"ram_gib": 24, "vram_gib": 0, "disk_gb": 400, "ssd_gbs": 6.9, "memory_gbs": 153}

    def fit(self, **change):
        return predict(self.MODEL, {**self.MAC, **change})

    def test_streams_on_a_24_gb_mac(self):
        fit = self.fit()
        self.assertEqual(fit["mode"], "stream")
        self.assertAlmostEqual(fit["cache_gb"], 11.7, 1)
        self.assertAlmostEqual(fit["ssd_tok_s"][0.0], 3.35, 2)
        self.assertAlmostEqual(fit["memory_tok_s"], 18.75, 2)

    def test_says_when_memory_or_disk_is_too_small(self):
        self.assertIn("Does not run here", report("x", self.MODEL, self.fit(ram_gib=8)))
        self.assertIn("disk is too small", report("x", self.MODEL, self.fit(disk_gb=200)))

    def test_judges_a_card_by_its_own_memory(self):
        self.assertEqual(self.fit(ram_gib=128, vram_gib=6)["mode"], "no")
        self.assertEqual(self.fit(ram_gib=32, vram_gib=16)["mode"], "stream")


class HuggingFace(unittest.TestCase):
    def test_waits_only_for_a_rate_limit(self):
        def refusal(code):
            return urllib.error.HTTPError("u", code, "x", {}, io.BytesIO())
        with mock.patch("time.sleep"), mock.patch("urllib.request.urlopen", side_effect=[refusal(429), "ok"]):
            self.assertEqual(gguf_source.fetch("u"), "ok")
        with mock.patch("urllib.request.urlopen", side_effect=[refusal(404)]) as opened, self.assertRaises(urllib.error.HTTPError):
            gguf_source.fetch("u")
        self.assertEqual(opened.call_count, 1)

    def test_lists_each_build_once_with_its_whole_size(self):
        files = {"a/m-00001-of-00002.gguf": 1, "a/m-00002-of-00002.gguf": 5, "small.gguf": 2, "README.md": 9}
        with mock.patch.object(gguf_source, "repo_files", return_value=files):
            self.assertEqual(gguf_source.list_builds("a/b"), {"a/m-00001-of-00002.gguf": 6, "small.gguf": 2})

    def test_tor_only_never_connects_directly(self):
        with mock.patch.object(fit_command, "tor_only", return_value=True), mock.patch("urllib.request.urlopen") as opened, \
                contextlib.redirect_stderr(io.StringIO()) as said:
            self.assertEqual(fit_command.main(["a/b"]), 1)
        opened.assert_not_called()
        self.assertIn("Tor only", said.getvalue())


class SsdSpeed(unittest.TestCase):
    def test_measures_a_big_file_and_declines_a_small_one(self):
        with tempfile.NamedTemporaryFile(dir=Path(__file__).parent) as f:
            f.write(b"x" * ssd_speed.READ_BYTES)
            f.flush()
            self.assertIsNone(ssd_speed.measure(Path(f.name)))
            f.truncate(ssd_speed.READ_BYTES * ssd_speed.MIN_BLOCKS)
            self.assertGreater(ssd_speed.measure(Path(f.name), seconds=0.05), 0)


if __name__ == "__main__":
    unittest.main()
