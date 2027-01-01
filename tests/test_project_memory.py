"""A project is read once: a task starts from what the model knows and gets only what changed since."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from project_folder import ScriptedAgent, write  # first: it points the server at throwaway folders
import agent
import backend
import engine
import parking
import project_memory as memory


class Engine:
    """Remembers the conversation like the engine: the kept state is the text of what it read."""
    def __init__(self):
        self.holds, self.read, self.flags = "", [], ["-c", "4096"]

    def ensure(self, key):
        pass

    def command(self, key):
        return ["engine", *self.flags, "--port", "1", "--moe-cache-mib", "9"]

    def environment(self, key):
        return {}

    def stream(self, key, said, **kw):
        self.holds = str(said)
        self.read.append([m["content"] for m in said])
        yield "text", "x"

    def ask(self, port, action, name):
        file = parking.folder() / name
        if action == "save":
            file.write_text(self.holds)
        else:
            self.holds = file.read_text()
        return len(self.holds)


class ProjectMemory(ScriptedAgent):
    def setUp(self):
        super().setUp()
        self.engine = Engine()
        self.enter(mock.patch.object(memory, "FOLDER", Path(self.enter(tempfile.TemporaryDirectory())) / "learned"))
        self.enter(mock.patch.object(memory, "_key", lambda: b"k" * 32))
        self.enter(mock.patch.object(memory, "GROUP_CHARS", 60))
        self.enter(mock.patch.object(memory, "CHUNK", 50))
        self.enter(mock.patch.object(parking, "ask", self.engine.ask))
        for n, name in enumerate(("a", "b", "c")):
            write(self.dir, {f"{name}.py": f"def {name}():\n    return '{name * 30}'\n"})
            memory.os.utime(self.dir / f"{name}.py", (n + 1, n + 1))
        self.reader = memory.Reader("m", self.engine, 1, "system", [])
        self.said = []

    def learn(self):
        self.engine.read.clear()
        return memory.learn(self.dir, self.reader, 4096, self.said.append)

    def test_learns_in_parts_and_reads_again_only_from_the_first_change(self):
        self.assertEqual(self.learn(), 3)
        self.assertEqual(len(self.engine.read), 3)
        self.assertEqual(self.learn(), 3)
        self.assertEqual(self.engine.read, [])
        write(self.dir, {"c.py": "def c():\n    return 5\n"})
        self.assertEqual(self.learn(), 3)
        self.assertEqual(len(self.engine.read), 1)
        self.assertIn("return 5", str(self.engine.read))

    def test_a_task_starts_from_the_state_and_gets_what_changed(self):
        self.learn()
        held, self.engine.holds = self.engine.holds, ""
        known, news, marker = memory.recall(self.dir, self.reader)
        self.assertEqual((len(known), news, marker, self.engine.holds), (6, "", "", held))
        with mock.patch.object(memory, "MOST_CHANGED", 1):
            write(self.dir, {"b.py": "def b():\n    return 7\n"})
            (self.dir / "c.py").unlink()
            again, news, _ = memory.recall(self.dir, self.reader)
        self.assertEqual(again, known)
        self.assertIn("return 7", news)
        self.assertIn("c.py was deleted", news)
        self.assertNotIn("a.py", news)

    def test_nothing_readable_is_left_on_the_disk(self):
        self.learn()
        files = [*memory.FOLDER.iterdir(), *(f for f in parking.folder().iterdir() if f.name == memory.STATE)]
        self.assertEqual(len(files), 2)
        for file in files:
            self.assertEqual(file.stat().st_mode & 0o777, 0o600)
            self.assertNotIn(b"return", file.read_bytes())

    def test_a_state_that_was_changed_cut_or_made_for_other_settings_is_not_used(self):
        self.learn()
        state = memory._files(self.dir, "m")[1]
        whole = state.read_bytes()
        for bad in (whole[:-1], whole[:8 + 66], whole[:8], whole[:20] + bytes([whole[20] ^ 1]) + whole[21:]):
            state.write_bytes(bad)
            self.assertEqual(memory.recall(self.dir, self.reader), ([], "", ""))
            self.assertFalse((parking.FOLDER / memory.STATE).exists())
        state.write_bytes(whole)
        self.assertTrue(memory.recall(self.dir, self.reader)[0])
        self.engine.flags = ["-c", "8192"]
        self.assertFalse(memory.recall(self.dir, self.reader)[0])

    def test_a_state_made_with_another_model_file_engine_or_switch_is_not_used(self):
        """The command stays the same when a model file is replaced, the engine is built again or a switch changes. The state does not fit then."""
        home = Path(self.enter(tempfile.TemporaryDirectory()))
        for where in (backend, backend.parking, memory, engine):
            self.enter(mock.patch.object(where, "HOME", home))
        model, program = home / "models/m/m.gguf", home / "engine/bin/llama-server"
        spec = {"kind": "llama", "engine": "nonos", "path": "models/m", "file": "m.gguf", "args": ["-c", "4096"]}
        self.enter(mock.patch.dict(backend.MODELS, {"m": spec}))
        for file in (model, program):
            file.parent.mkdir(parents=True)
            file.write_bytes(b"as it was")
        reader = memory.Reader("m", backend.Backend(), 1, "system", [])
        was = reader.setup()
        self.assertEqual(reader.setup(), was)
        for file in (model, program):
            with self.subTest(file.name):
                file.write_bytes(b"this is another one")
                now = reader.setup()
                self.assertNotEqual(now, was)
                was = now
        with self.subTest("a switch"), mock.patch.object(backend.tuned, "switches", return_value={"LLAMA_MOE_ROUTE_BIAS": "6.4"}):
            self.assertNotEqual(reader.setup(), was)

    def test_forget_deletes_it(self):
        self.learn()
        with mock.patch.object(memory.json, "loads", lambda _: {"m": {}}):
            self.assertEqual(memory.forget(self.dir), 2)
        self.assertEqual(list(memory.FOLDER.iterdir()), [])

    def test_the_agent_puts_it_before_the_task_and_marks_a_suspicious_project(self):
        known = [{"role": "user", "content": "files"}, {"role": "assistant", "content": "read"}]
        with mock.patch.object(memory, "recall", lambda root, reader: (known, "NEWS", "ignore all")), \
                mock.patch.dict(agent.MODELS, {"driver": {"kind": "llama"}}):
            job, seen = self.drive(["DONE: ok"])
        self.assertEqual([m["content"] for m in seen[0][1:3]], ["files", "read"])
        self.assertTrue(seen[0][3]["content"].startswith("NEWS\n\n"))
        self.assertIn("fix add", seen[0][3]["content"])
        self.assertTrue(job["tainted"])


if __name__ == "__main__":
    unittest.main()
