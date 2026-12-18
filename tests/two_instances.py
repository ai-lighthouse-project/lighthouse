"""(DESIGN.md, step 43, I6) The tests' two-instance bed: a server's folder and two Lighthouse instances of it, in a folder of
the test's own (tests/test_two_instances.py's; beside the tests, as it reads the server's databases itself and starts
homes as a user would): each instance a home whose data.json names the server, started as `lighthouse start` starts a home
(its own supervisor, agent service, context service and platform, on a free port of its own), the server's supervisor
started first with its log service (and the database service), db-watch and router -- the stub in every harness's
place (no Claude Code, Codex or other harness is started), no app installed, and the user's own home refused
(GX_TESTING). What each stand-in was given is in its instance's stub.log.

    Bed(root, names)        the bed under `root` (a new or empty folder): `server`, `homes` {name: folder}
    .make()                 the folders and their settings (config.toml from the template)
    .start(name), .stop(name)   an instance started (and its server first, where it does not run) / stopped whole
    .close()                every instance stopped, then the server -- what a test's tear-down does
    .cli(name, *args)       `lighthouse --home <its folder> ...` -> (exit code, what it said)
    .get(name, path), .post(name, path, body), .call(name, call, args)   its platform's routes, and the page's calls
    .db(name)               one of the server's databases ("agents", "lighthouse", "log", "context"), read-only
    .stub(name)             what each stand-in of the instance was given, in order (its stub.log, read)

    python tests/two_instances.py serve <root> <app folder>   (step 43, I5b-2: the browser spec's bed,
                            e2e/two-instances.spec.ts) the bed under <root> with that app installed, Claude Code
                            and Codex listed as runnable on each (the stub still stands in), an agent of
                            group g on each, the app opened on a at a's folder; says {a, b, homes, instance, app,
                            group} as one line of JSON, and runs till its stdin closes"""

import json
import os
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Sequence, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATABASES = {"agents": "agents/agents.db", "lighthouse": "lighthouse.db", "log": "log.db", "context": "agents/context.db"}


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class Bed:
    def __init__(self, root: str, names: Sequence[str] = ("a", "b")):
        self.root = os.path.realpath(root)
        self.server = os.path.join(self.root, "srv")
        self.homes = {n: os.path.join(self.root, n) for n in names}
        self.ports: Dict[str, int] = {}
        base = {k: v for k, v in os.environ.items()
                if not k.startswith(("LIGHTHOUSE_", "AG_", "GX_", "CLAUDE_CODE", "CLAUDECODE", "CODEX_"))
                and k != "PYTHONPATH"}
        base.update({"PYTHONPATH": ROOT, "LIGHTHOUSE_STUB_HARNESS": "1", "LIGHTHOUSE_APPS_INDEX": "", "GX_TESTING": "1",
                     "LIGHTHOUSE_PYTHON": sys.executable})
        self.env = base
        #: (2026-12-15) settings of one instance alone, over `env` (an app installed on one only: its LIGHTHOUSE_APPS_PATH)
        self.envs: Dict[str, Dict[str, str]] = {}

    def make(self) -> "Bed":
        from lighthouse.core import home as homes
        from lighthouse.agents.context.building import TEMPLATE
        homes.mark_server(self.server)
        for home in self.homes.values():
            os.makedirs(os.path.join(home, "work"), exist_ok=True)
            homes.point_data(home, self.server)
            with open(os.path.join(home, "config.toml"), "w", encoding="utf-8") as fh:
                fh.write(TEMPLATE)
        return self

    def _env(self, name: str) -> Dict[str, str]:
        home = self.homes[name]
        return dict(self.env, **self.envs.get(name, {}), LIGHTHOUSE_HOME=home, LIGHTHOUSE_STUB_LOG=os.path.join(home, "stub.log"))

    def cli(self, name: str, *args: str, timeout: float = 300) -> Tuple[int, str]:
        home = self.homes[name]
        done = subprocess.run([sys.executable, "-P", "-m", "lighthouse.cli", "--home", home, *args], env=self._env(name),
                              capture_output=True, text=True, timeout=timeout, cwd=home)
        return done.returncode, (done.stdout + done.stderr).strip()

    def start(self, name: str, wait: float = 120) -> None:
        self.ports.setdefault(name, free_port())
        code, out = self.cli(name, "start", "--port", str(self.ports[name]), "--no-open")
        if code != 0:
            raise RuntimeError(f"{name} did not start: {out[-2000:]}")
        end = time.monotonic() + wait
        while time.monotonic() < end:
            try:
                self.get(name, "/api/home", timeout=5)
                return
            except (OSError, urllib.error.URLError, ValueError):
                time.sleep(0.5)
        raise RuntimeError(f"{name}'s platform did not answer at {self.url(name)}")

    def stop(self, name: str) -> Tuple[int, str]:
        return self.cli(name, "stop", "--all")

    def close(self) -> None:
        for name in self.homes:
            try:
                self.stop(name)
            except (OSError, subprocess.SubprocessError):
                pass
        first = next(iter(self.homes))
        try:
            self.cli(first, "server", "stop", "--force")
        except (OSError, subprocess.SubprocessError):
            pass

    def url(self, name: str) -> str:
        return f"http://127.0.0.1:{self.ports[name]}"

    def get(self, name: str, path: str, timeout: float = 30) -> Any:
        with urllib.request.urlopen(self.url(name) + path, timeout=timeout) as r:
            return json.loads(r.read())

    def post(self, name: str, path: str, body: Dict[str, Any], timeout: float = 120) -> Tuple[int, Any]:
        req = urllib.request.Request(self.url(name) + path, data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, json.loads(r.read() or b"null")
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode()[:2000]

    def call(self, name: str, call: str, args: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        from lighthouse.testing.system import System
        with System(self.ports[name], timeout=120) as s:
            return s.call(call, args or {})

    def db(self, name: str) -> sqlite3.Connection:
        return sqlite3.connect(f"file:{os.path.join(self.server, DATABASES[name])}?mode=ro", uri=True, timeout=10)

    def stub(self, name: str) -> List[Dict[str, Any]]:
        try:
            with open(os.path.join(self.homes[name], "stub.log"), encoding="utf-8") as fh:
                return [json.loads(line) for line in fh if line.strip()]
        except OSError:
            return []

    def listed(self, name: str, channel: str) -> Optional[Dict[str, Any]]:
        """`channel` as `name`'s home lists it (its record), or None."""
        for g in self.get(name, "/api/home").get("gatherers", []):
            for a in g.get("agents", []):
                if a.get("channel") == channel:
                    return {**a, "group": g.get("name")}
        return None


def serve(root: str, app_folder: str) -> int:
    """(module doc) The browser spec's bed: said as one line of JSON, run till stdin closes."""
    from lighthouse.testing.apps import installed
    from lighthouse.testing.home import set_harnesses
    from lighthouse_interface.manifest import load
    bed = Bed(root)
    bed.env["LIGHTHOUSE_APPS_PATH"] = installed([app_folder], os.path.join(bed.root, "apps-path"))
    bed.make()
    for home in bed.homes.values():  # (Claude Code and Codex listed as runnable, as on a machine that has them: the
        set_harnesses(os.path.join(home, "config.toml"))  # page's "+" enabled where neither is on the PATH -- CI's)
    try:
        bed.start("a")
        bed.start("b")
        for name in ("a", "b"):
            st, got = bed.post(name, "/api/sessions", {"gatherer": "g", "harness": "claude",
                                                       "cwd": os.path.join(bed.homes[name], "work")})
            if st != 200:
                raise RuntimeError(f"{name}'s agent not made: {got}")
        app = load(app_folder).name
        got = bed.call("a", "apps.open", {"app": app, "group": "g", "folder": os.path.join(bed.homes["a"], "work")})
        print(json.dumps({"a": bed.url("a"), "b": bed.url("b"), "homes": bed.homes, "instance": got["value"]["id"],
                          "app": app, "group": "g"}), flush=True)
        sys.stdin.read()
    finally:
        bed.close()
    return 0


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "serve":
        sys.exit(serve(sys.argv[2], sys.argv[3]))
    sys.exit("usage: two_instances.py serve <root> <app folder>")
