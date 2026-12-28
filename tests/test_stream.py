"""research/stream: feeding a model that does not fit on the disk. Run: python3 -m unittest tests.test_stream"""

import struct
import subprocess
import sys
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "research" / "stream"))
import throwaway  # noqa: F401  first: it points the server at throwaway folders
import feed
import record

LAYER_BYTES = 3 * feed.PAGE_BYTES
NAMES = ["output.weight", feed.LOOKUP_TABLE, "blk.0.ffn_up_exps.weight", "blk.1.ffn_up_exps.weight", "blk.2.ffn_up_exps.weight",
         "blk.3.ffn_up_exps.weight"]


def model_file() -> bytes:
    """A GGUF with six tensors of three pages, each filled with its own number."""
    key = b"general.architecture"
    head = b"GGUF" + struct.pack("<IQQ", 3, len(NAMES), 2)
    head += struct.pack("<Q", len(key)) + key + struct.pack("<IQ", 8, 1) + b"x"
    head += struct.pack("<Q", 14) + b"x.expert_count" + struct.pack("<II", 4, 8)
    for i, name in enumerate(NAMES):
        head += struct.pack("<Q", len(name)) + name.encode() + struct.pack("<IQIQ", 1, LAYER_BYTES, 24, i * LAYER_BYTES)
    head += bytes(-len(head) % 32)
    return head + b"".join(bytes([i + 1]) * LAYER_BYTES for i in range(len(NAMES)))


class Answer(BytesIO):
    status = 206

    def geturl(self) -> str:
        return "https://example.invalid/signed"


class Feeding(unittest.TestCase):
    def setUp(self):
        self.model, self.cut = model_file(), 0
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)

        def read(offset, count):
            return self.model[offset:offset + count]

        def answer(request):
            first, last = request.headers["Range"].removeprefix("bytes=").split("-")
            data = read(int(first), int(last) - int(first) + 1)
            if self.cut:
                self.cut -= 1
                data = data[:-1]
            return Answer(data)
        for patch in (mock.patch.object(feed, "open_repo", lambda *_: [(read, len(self.model))]),
                      mock.patch.object(feed, "fetch", answer), mock.patch.object(feed.time, "sleep")):
            patch.start()
            self.addCleanup(patch.stop)
        self.feed = feed.Feed("a/b", "m.gguf", Path(self.folder.name))
        self.start = len(self.model) - len(NAMES) * LAYER_BYTES

    def tensor(self, i):
        at = self.start + i * LAYER_BYTES
        return self.feed.paths[0].read_bytes()[at:at + LAYER_BYTES]

    def test_only_what_is_needed_is_there(self):
        self.assertEqual(self.feed.expert_count, 8)
        self.assertEqual(self.feed.get_always(), self.start + LAYER_BYTES)
        self.assertEqual(self.feed.paths[0].read_bytes()[:self.start], self.model[:self.start])
        self.assertEqual(self.tensor(0), b"\1" * LAYER_BYTES)
        for i in range(1, len(NAMES)):
            self.assertEqual(self.tensor(i), bytes(LAYER_BYTES), NAMES[i])

    @unittest.skipUnless(sys.platform == "linux", "holes are punched on Linux only")
    def test_a_layer_comes_before_it_runs_and_leaves_after(self):
        self.feed.get_layer(0)
        self.assertEqual(self.tensor(2), b"\3" * LAYER_BYTES)
        self.feed.get_layer(3)
        self.assertEqual(self.tensor(5), b"\6" * LAYER_BYTES)
        self.assertNotIn(b"\3" * feed.PAGE_BYTES * 2, self.tensor(2))
        self.assertEqual(self.feed.paths[0].stat().st_size, len(self.model))

    def test_pages_of_the_table(self):
        at = self.start + LAYER_BYTES + 5
        self.feed.get_pages([(0, at, 10), (0, at, 10)])
        self.assertEqual(self.tensor(1)[5:15], b"\2" * 10)
        self.assertEqual(self.tensor(1).count(2), 10)

    def test_a_short_answer_is_asked_for_again(self):
        self.cut = feed.ATTEMPTS - 1
        self.feed.get_pages([(0, self.start, 8)])
        self.assertEqual(self.tensor(0)[:8], b"\1" * 8)

    def test_an_answer_that_stays_short_is_refused(self):
        self.cut = 100
        with self.assertRaises(OSError):
            self.feed.get_pages([(0, self.start, 8)])


class Traces(unittest.TestCase):
    def test_choices_become_a_trace(self):
        with tempfile.TemporaryDirectory() as folder:
            raw, out = Path(folder) / "ids", Path(folder) / "t.trace"
            raw.write_bytes(struct.pack("<3i4i", 0, 2, 2, 1, 2, 3, 4) + struct.pack("<3i4i", 2, 2, 2, 5, 6, 7, 0))
            layers = record.read_choices(raw)
            self.assertEqual(layers, {0: (2, [(1, 2), (3, 4)]), 2: (2, [(5, 6), (7, 0)])})
            record.write_trace(out, layers, 2, 8)
            data = out.read_bytes()
        self.assertEqual(data[:4], b"MCT1")
        self.assertEqual(struct.unpack_from("<8I", data, 4), (3, 2, 1, 0, 8, 2, 0, 2))
        self.assertEqual(struct.unpack_from("<14i", data, 4 + 32 + 44), (0, 2, 4, 1, 2, 3, 4, 2, 2, 4, 5, 6, 7, 0))

    def test_an_unknown_request_is_refused(self):
        with subprocess.Popen(["printf", "delete everything\\n"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as p, \
                self.assertRaises(ValueError):
            record.serve(p, mock.Mock(paths=[]))


if __name__ == "__main__":
    unittest.main()
