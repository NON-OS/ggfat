"""research/short-prompts: the replay on made-up picks, where the right counts are known."""
import os
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

from engine_code import patched_source

REPO = Path(__file__).resolve().parent.parent
LONG = 200 + 264 + 200


class ShortPrompts(unittest.TestCase):
    def replay(self, expert) -> str:
        """12 texts of a model with 2 layers of 64 experts that picks one for every token, with room for half of them."""
        with tempfile.TemporaryDirectory() as folder:
            patched_source(Path(folder))        # skips without a llama.cpp
            picks = Path(folder) / "picks.bin"
            picks.write_bytes(b"".join(struct.pack("<5i", text, at, layer, 1, expert(text, at)) for text in range(12) for at in range(LONG) for layer in range(2)))
            return subprocess.run([REPO / "research/short-prompts/replay.sh", picks, "64", "0.5"], capture_output=True, text=True, check=True,
                                  env={**os.environ}).stdout

    def test_an_answer_that_needs_the_experts_of_its_prompt_reads_them_once_when_they_are_kept(self):
        said = self.replay(lambda text, at: text)
        self.assertIn("another subject       44 tokens:  forgotten   1.0 +  1.0 +   0.0 =   2.0  kept   1.0 +  0.0 +   0.0 =   1.0", said)
        self.assertIn("the same talk         44 tokens:  forgotten   0.0 +  0.0 +   0.0 =   0.0  kept   0.0 +  0.0 +   0.0 =   0.0", said)


if __name__ == "__main__":
    unittest.main()
