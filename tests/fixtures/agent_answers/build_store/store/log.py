import json
import os


class BrokenLog(Exception):
    pass


class Log:
    """An append-only file with one JSON object per line."""

    def __init__(self, path):
        self.path = path

    def entries(self):
        if not os.path.exists(self.path):
            return []
        with open(self.path, encoding="utf-8", errors="replace", newline="") as file:
            lines = file.read().split("\n")
        entries = []
        for number, line in enumerate(lines[:-1], 1):       # what follows the last newline was cut off by a crash
            try:
                entries.append(json.loads(line))
            except ValueError:
                raise BrokenLog(f"{self.path}: line {number} is broken") from None
        return entries

    def append(self, entry):
        with open(self.path, "ab+") as file:
            self._drop_cut_off_line(file)
            file.write(json.dumps(entry).encode() + b"\n")
            file.flush()
            os.fsync(file.fileno())

    def replace(self, entries):
        fresh = f"{self.path}.new"
        with open(fresh, "w", encoding="utf-8") as file:
            file.writelines(json.dumps(entry) + "\n" for entry in entries)
            file.flush()
            os.fsync(file.fileno())
        os.replace(fresh, self.path)

    @staticmethod
    def _drop_cut_off_line(file):
        file.seek(0)
        file.truncate(file.read().rfind(b"\n") + 1)
