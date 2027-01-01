"""A saved reading is used only where it fits: server/project_memory.py against formal/NonosFormal/Saved.lean.

The real program saves, in a process that is killed at some line of it, again and again over the same files. Lean says whether
a kill may leave what is then on the disk, and what may be used of it.
"""

import contextlib
import itertools
import os
import random
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from project_folder import ProjectFolder  # first: it points the server at throwaway folders
import test_project_memory as project
from lean_model import verdicts

memory, parking = project.memory, project.parking
LAST_LINE = 70                  # no kill comes this late: the program is done


@unittest.skipIf(memory.vault is None or not hasattr(os, "fork"), "needs the cryptography package and fork")
class SavedReading(ProjectFolder):
    def setUp(self):
        super().setUp()
        folder = Path(self.enter(tempfile.TemporaryDirectory()))
        self.dir, self.engine = folder / "project", project.Engine()
        self.dir.mkdir()
        for where, name, value in ((memory, "FOLDER", folder / "learned"), (memory, "_key", lambda: b"k" * 32), (memory, "GROUP_CHARS", 60),
                                   (memory, "CHUNK", 5), (memory, "log", lambda _: None), (parking, "FOLDER", folder / "parked"), (parking, "ask", self.engine.ask)):
            self.enter(mock.patch.object(where, name, value))
        self.rng = random.Random(20270106)
        self.readers = [memory.Reader("m", self.with_flags(f"{n}", self.engine if n == 0 else project.Engine()), 1, "system", []) for n in range(3)]
        self.setups = [r.setup() for r in self.readers]

    def with_flags(self, size, engine):
        engine.flags = ["-c", size]
        return engine

    def killed_while_saving(self, setup, text, line):
        """Saves in a process of its own that ends like one that is killed, when it comes to that line of project_memory.py."""
        pid = os.fork()
        if pid == 0:
            left = itertools.count(line, -1)

            def trace(frame, event, _):
                if frame.f_code.co_filename != memory.__file__:
                    return None
                if event == "line" and next(left) == 0:
                    os._exit(0)
                return trace
            with contextlib.suppress(BaseException):
                self.engine.holds = f"{setup}.{text}"
                sys.settrace(trace)
                memory._keep(self.dir, "m", 1, self.setups[setup], [{"text": str(text), "files": {}, "marker": ""}])
            os._exit(0)
        self.assertEqual(os.waitpid(pid, 0)[1], 0)

    def on_disk(self):
        """description/state as the program itself opens them"""
        what, state = memory._files(self.dir, "m")
        described = [f"{n}.{g[0]['text']}" for n, s in enumerate(self.setups) if state.exists() and (g := memory._load(self.dir, "m", s))]
        held = "-"
        if state.exists():
            plain = self.dir.parent / "opened"
            memory._Sealed(memory._key(), state.name).open(state, plain)
            held = plain.read_text()
            plain.unlink()
        return f"{described[0] if described else '?' if what.exists() else '-'}/{held}"

    def test_a_program_killed_at_any_line_leaves_nothing_that_does_not_fit(self):
        cases, real = [], []
        for run in range(130):
            for file in memory._files(self.dir, "m"):
                file.unlink(missing_ok=True)
            saves = []
            for turn in range(self.rng.randint(1, 4)):
                setup, text = self.rng.randrange(3), run * 10 + turn + 1
                self.killed_while_saving(setup, text, self.rng.choice([self.rng.randrange(LAST_LINE), LAST_LINE]))
                saves.append(f"{setup}.{text}/{self.on_disk()}")
            now = self.rng.randrange(3)
            known, _, _ = memory.recall(self.dir, self.readers[now])
            cases.append(f"K {now} {' '.join(saves)}")
            real.append(re.search(r"\b\d+\b", known[0]["content"])[0] if known else "-")
        for case, used, lean in zip(cases, real, verdicts(cases), strict=True):
            self.assertEqual(used, lean, case)
        self.assertGreater(len([u for u in real if u != "-"]), 20)
        left = " ".join(cases)
        self.assertTrue(all(kind in left for kind in ("/-/-", "/?/")), "the kills did not come at all kinds of places")

    def test_a_task_is_told_every_known_file_that_is_not_as_it_was(self):
        cases, real = [], []
        for _ in range(40):
            for file in self.dir.iterdir():
                file.unlink()
            files = {f"f{n}.py": self.rng.randrange(5) for n in range(self.rng.randint(1, 8))}
            for name, value in files.items():
                (self.dir / name).write_text(f"V = {value}\n")
            memory.learn(self.dir, self.readers[0], 4096, lambda _: None)
            known = [name for group in memory._load(self.dir, "m", self.setups[0]) for name in group["files"]]
            now = {name: self.rng.choice([value, value, 7, None]) for name, value in files.items()} | {"new.py": 1}
            for name, value in now.items():
                (self.dir / name).unlink(missing_ok=True)
                if value is not None:
                    (self.dir / name).write_text(f"V = {value}\n")
            with mock.patch.object(memory, "MOST_CHANGED", 0.001):       # so that no number of changes is too much
                said, news, _ = memory.recall(self.dir, self.readers[0])
            self.assertTrue(said)
            told = dict(re.findall(r"tool=file (\S+)>>>\nV = (\d)", news)) | dict.fromkeys(re.findall(r"(\S+) was deleted", news), "-")
            cases.append(f"U {','.join(f'{n}:{files[n]}' for n in known)} {','.join(f'{n}:{v}' for n, v in now.items() if v is not None)}")
            real.append(",".join(f"{n}:{told.pop(n)}" for n in known if n in told) or "-")
            self.assertEqual(told, {}, "told about a file it does not know")
        self.assertEqual(real, verdicts(cases))
        self.assertGreater(len(set(real)), 20)


if __name__ == "__main__":
    unittest.main()
