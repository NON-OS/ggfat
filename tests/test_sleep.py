"""A computer that sleeps in the middle of something goes on when it wakes: the time it slept is not held against the model."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from project_folder import ProjectFolder  # first: it points the server at throwaway folders
import backend

NIGHT = 8 * 3600


class Sleep(ProjectFolder):
    def test_a_model_that_loads_while_the_lid_is_closed_is_not_called_too_slow(self):
        one, key, clock = backend.Backend(), next(iter(backend.MODELS)), [1e9]
        answers = iter([False, False, True])

        def alive():
            clock[0] += NIGHT                      # asleep between two looks
            return next(answers)
        with (mock.patch.object(one, "command", lambda _: ["sleep", "30"]), mock.patch.object(one, "alive", alive),
              mock.patch.object(one, "_port_busy", lambda: False), mock.patch.object(backend, "other_model_servers", lambda _: []),
              mock.patch.object(backend, "too_big", lambda _: ""), mock.patch.object(backend, "warm_up", lambda *_: 0.0),
              mock.patch.object(backend.parking, "restore"), mock.patch.object(backend.GOVERNOR, "start"),
              mock.patch.object(backend.time, "time", lambda: clock[0]), mock.patch.object(backend.time, "sleep")):
            self.addCleanup(one.stop)
            one.ensure(key)
        self.assertEqual(one.state, "ready")


if __name__ == "__main__":
    unittest.main()
