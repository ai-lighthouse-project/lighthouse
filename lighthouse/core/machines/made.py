"""What the machines service made for each machine it added by kind (DESIGN.md, "Step 25", 1): <home>/machines_made.json
(0600) -- and nothing else, so it removes only that. Standard library alone.

    {"machines": {name: {kind, reach, transport, home, made_home, hostname, home_dir, python, added, fields,
                         container?: {name, host, transport, image, id, label},
                         copied?: {from, to, how, files, bytes}}}}

  kind        ssh, gcloud, container, command (kinds.py)
  reach       how it is reached; `transport` too (kinds.Transport.to_dict), so a container is still removed after its
              host is gone
  home        Lighthouse's folder there; `made_home` whether adding it made that folder (removing deletes it only then)
  hostname, home_dir, python   what its Python said when it was added
  fields      what was said of it (its kind's fields: a key file's path, never a secret)
  container   the container started for it: its name, the machine it runs on (`host`: `local`, or one added), that
              machine's transport, its image and id, the label it carries (kinds.LABEL; a container Sandboxes started
              carries "lighthouse.sandboxes")
  copied      the folder copied in

CARRIED OVER: the Sandboxes app (step 23.6, retired in 25.1) kept the same in its data folder,
<home>/apps/sandboxes/data/sandboxes.json. Where no machines_made.json is yet and that file is there, its machines are
taken as they are (once: the file made then says so from then on).

Read and written whole under a lock, written atomically.
"""
import json
import os
import threading
from typing import Any, Callable, Dict

FILE = "machines_made.json"
#: what the Sandboxes app kept, under the home
SANDBOXES = os.path.join("apps", "sandboxes", "data", "sandboxes.json")
#: the label a container Sandboxes started carries
SANDBOXES_LABEL = "lighthouse.sandboxes"


def path_of(home: str) -> str:
    return os.path.join(home, FILE)


class Made:
    def __init__(self, home: str):
        self.home = home
        self.path = path_of(home)
        self.lock = threading.RLock()
        self.carried = self._carry()

    def _carry(self) -> int:
        """Sandboxes' machines taken, where this file is not yet and its is (module doc) -> how many."""
        old = os.path.join(self.home, SANDBOXES)
        with self.lock:
            if os.path.exists(self.path) or not os.path.isfile(old):
                return 0
            try:
                with open(old, encoding="utf-8") as fh:
                    got = json.load(fh)
            except (OSError, ValueError):
                return 0
            machines = got.get("machines") if isinstance(got, dict) else None
            out: Dict[str, Any] = {}
            for name, k in (machines or {}).items():
                if not isinstance(k, dict):
                    continue
                k = dict(k)
                k["fields"] = k.pop("form", None) or k.get("fields") or {}
                if isinstance(k.get("container"), dict):
                    k["container"] = {"label": SANDBOXES_LABEL, **k["container"]}
                out[str(name)] = k
            self.write({"machines": out, "carried": old})
            return len(out)

    def read(self) -> Dict[str, Any]:
        with self.lock:
            try:
                with open(self.path, encoding="utf-8") as fh:
                    got = json.load(fh)
            except (OSError, ValueError):
                got = {}
            got = got if isinstance(got, dict) else {}
            out: Dict[str, Any] = {"machines": dict(got.get("machines") or {})}
            if got.get("carried"):
                out["carried"] = got["carried"]
            return out

    def write(self, data: Dict[str, Any]) -> None:
        with self.lock:
            os.makedirs(self.home, exist_ok=True)
            tmp = f"{self.path}.{os.getpid()}.tmp"
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=1, sort_keys=True)
                fh.write("\n")
            os.replace(tmp, self.path)

    def change(self, fn: Callable[[Dict[str, Any]], None]) -> Dict[str, Any]:
        """`fn(data)` changes what is kept, in place; written after -> the data."""
        with self.lock:
            data = self.read()
            fn(data)
            self.write(data)
            return data

    def machines(self) -> Dict[str, Dict[str, Any]]:
        return self.read()["machines"]

    def put(self, name: str, record: Dict[str, Any]) -> None:
        self.change(lambda d: d["machines"].__setitem__(name, dict(record)))

    def drop(self, name: str) -> None:
        self.change(lambda d: d["machines"].pop(name, None))


__all__ = ["Made", "FILE", "SANDBOXES", "SANDBOXES_LABEL", "path_of"]
