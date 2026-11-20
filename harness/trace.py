import json
import pathlib
import time


class Trace:
    def __init__(self):
        self.events = []
        self.final = ""
        self.steps = 0
        self._t0 = time.time()

    def log(self, kind, **data):
        self.events.append({"t": round(time.time() - self._t0, 3), "kind": kind, **data})
        return self

    def save(self, path):
        p = pathlib.Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            for event in self.events:
                f.write(json.dumps(event, ensure_ascii=False) + "\n")
