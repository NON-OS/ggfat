import time

from store.log import Log


class Store:
    def __init__(self, path):
        self.log = Log(path)

    def live(self):
        entries = {}
        for entry in self.log.entries():
            entries.pop(entry["key"], None)
            if "value" in entry:
                entries[entry["key"]] = entry
        now = time.time()
        return {key: entry for key, entry in entries.items() if entry.get("until") is None or entry["until"] > now}

    def get(self, key):
        return self.live()[key]["value"]

    def set(self, key, value, ttl=None):
        self.log.append({"key": key, "value": value, "until": None if ttl is None else time.time() + ttl})

    def delete(self, key):
        self.get(key)
        self.log.append({"key": key})

    def keys(self, prefix=""):
        return sorted(key for key in self.live() if key.startswith(prefix))

    def compact(self):
        self.log.replace(self.live().values())
