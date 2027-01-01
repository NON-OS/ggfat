"""What a killed GGFAT left behind is deleted by the next one, and nothing that it did not write down."""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import throwaway  # noqa: F401  first: it points the server at throwaway folders
import build_cache
import temporary
import orphan
import parking

SERVER = str(Path(temporary.__file__).parent)
KILLED = "import os, signal, sys; sys.path.insert(0, sys.argv[1]); {}; print(folder, flush=True); os.kill(os.getpid(), signal.SIGKILL)"


class Temporary(unittest.TestCase):
    def setUp(self):
        self.place = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(temporary.shutil.rmtree, self.place, True)
        self.addCleanup(temporary.FILE.unlink, True)

    def killed(self, make):
        done = subprocess.run([sys.executable, "-c", KILLED.format(make), SERVER, str(self.place)], capture_output=True, text=True)
        folder = Path(done.stdout.strip())
        self.assertTrue(folder.is_dir(), done.stderr)
        return folder

    def test_the_folders_of_a_killed_one_go(self):
        cache = self.killed("import build_cache; folder = build_cache.make(); (folder / 'big').write_text('x')")
        half = self.killed("import temporary; folder = temporary.make('.get-', sys.argv[2])")
        self.assertEqual(temporary.clear(), 2)
        self.assertFalse(cache.exists() or half.exists())
        self.assertEqual(temporary._known(), {})

    def test_a_folder_in_use_stays(self):
        mine = build_cache.make()
        self.assertEqual(temporary.clear(), 0)
        self.assertTrue(mine.is_dir())
        build_cache.drop(mine)
        self.assertEqual(temporary._known(), {})

    def test_what_was_not_written_down_stays(self):
        left = self.killed("import temporary; folder = temporary.make('a-', sys.argv[2])")
        other = self.place / "ggfat-build-mine"
        other.mkdir()
        left.rename(self.place / "kept")
        left.mkdir()                            # the same name, and another folder
        link = self.killed("import temporary; folder = temporary.make('b-', sys.argv[2])")
        link.rmdir()
        link.symlink_to(other)
        self.assertEqual(temporary.clear(), 0)
        self.assertEqual({p.name for p in self.place.iterdir()}, {"kept", left.name, other.name, link.name})

    def test_a_damaged_list_deletes_nothing(self):
        left = self.killed("import temporary; folder = temporary.make('a-', sys.argv[2])")
        unowned = {str(left): {"number": left.stat().st_ino}}
        for text in ("{", "[]", json.dumps({str(left): 1}), json.dumps(unowned)):
            temporary.FILE.write_text(text)
            self.assertEqual(temporary.clear(), 0)
            self.assertTrue(left.is_dir())

    def test_the_next_start_of_the_server_deletes_them(self):
        home = self.place / "home"
        (home / "parked").mkdir(parents=True)
        (home / "parked/project").write_text("what was said")
        os.utime(home / "parked/project", (time.time() - 60,) * 2)
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            port = free.getsockname()[1]
        env = {**os.environ, "NONOS_LOCAL_HOME": str(home), "NONOS_LOCAL_PORT": str(port)}
        with mock.patch.dict(os.environ, env):
            left = self.killed("import temporary; folder = temporary.make('a-', sys.argv[2])")
        said = self.place / "said"
        with said.open("wb") as out, subprocess.Popen([sys.executable, str(Path(SERVER) / "nonos_local.py")], env=env, stdout=out, stderr=out) as server:
            try:
                until = time.monotonic() + 15
                while (left.exists() or (home / "parked/project").exists()) and time.monotonic() < until:
                    time.sleep(0.05)
            finally:
                server.terminate()
        self.assertFalse(left.exists(), said.read_text())
        self.assertFalse((home / "parked/project").exists(), said.read_text())

    def test_conversations_of_an_earlier_start_go_and_those_of_this_one_stay(self):
        old, new = parking.folder() / "project", parking.folder() / "now"
        for file in (old, new):
            file.write_text("x")
            self.addCleanup(file.unlink, True)
        os.utime(old, (time.time() - 9999,) * 2)
        with mock.patch.object(orphan, "another", return_value=True):
            temporary.clear()
        self.assertTrue(old.exists())           # a GGFAT on another port may still need it
        temporary.clear()
        self.assertEqual((old.exists(), new.exists()), (False, True))


if __name__ == "__main__":
    unittest.main()
