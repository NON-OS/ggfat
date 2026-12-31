"""When the model's port is taken, the user is told who has it and what to do."""
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import project_folder  # noqa: F401  first: it points the server at throwaway folders
import backend
import sysinfo
from config import BACKEND_PORT, MODELS


class PortBusy(unittest.TestCase):
    def refusal(self, processes: str) -> str:
        listed = subprocess.CompletedProcess([], 0, stdout=processes)
        model = backend.Backend()
        with mock.patch.object(sysinfo.subprocess, "run", return_value=listed), \
                mock.patch.object(model, "_port_busy", return_value=True), mock.patch("backend.too_big", return_value=""), mock.patch("backend.time.sleep"), \
                self.assertRaises(RuntimeError) as refused:
            model.ensure(next(iter(MODELS)))
        self.assertEqual(model.state, "error")
        return str(refused.exception)

    def test_another_ggfat_run_is_named(self):
        said = self.refusal(f"  41 /opt/bin/llama-server -m a.gguf --port {BACKEND_PORT} --jinja\n")
        self.assertIn("another GGFAT run", said)
        self.assertIn("Try again when it is done", said)

    def test_any_other_program_is_not_called_ggfat(self):
        said = self.refusal("  41 /usr/bin/python3 -m http.server\n")
        self.assertNotIn("GGFAT run", said)
        self.assertIn(str(BACKEND_PORT), said)

    def test_a_longer_port_number_is_not_ours(self):
        said = self.refusal(f"  41 /opt/bin/llama-server --port {BACKEND_PORT}1\n")
        self.assertIn("another model program is running (pid 41)", said)


if __name__ == "__main__":
    unittest.main()
