"""The database service's watch (DESIGN.md, step 38, "The platform's client never held long by a service that does not
answer"): a small service of its own that asks the home's database service, every EVERY seconds, whether it answers --
and, where the process it is in (the log service's: lighthouse/core/log/service.py serves it) runs on but has answered
nothing for SILENT seconds, has the supervisor start that process again. A service that is gone needs none of this:
the supervisor starts again what dies, and the clients say it down at once. One alive and stuck held its clients
until it answered: the platform's no longer than its wait (15 s, db_client.ts), the Python clients' for as long as it
lasted (client.py's STATEMENT_WAIT); started again, its socket closes and every client goes on (38.1's retries, a write
never applied twice). A service of its own, not the supervisor's code: changing that ends every agent at the update
that brings it (core/restarts.py's FULL). Standard library, lighthouse.core and lighthouse.utils alone.

    python -P -m lighthouse.core.db.watch --home <home> --socket <path> [--service <name>]

ASKED (`ask`): a connection of its own to db.sock, each time, its hello said, the service's `stats`, a read-only session
of the home's lighthouse.db and a statement run in it -- what a client's call goes through -- each answered within
ASK_WAIT seconds in all. An answer that is an error is one too (it answers). Nothing listening there -- no socket, or
one refused -- is down, not silent: never counted (the supervisor starts a process that died again; a database service
that cannot start says so in the log service's log and tries again by itself).

STARTED AGAIN where every ask for SILENT seconds was silent while the supervisor listed the service's process running,
the same pid, started more than GRACE seconds before (a log service just started opens the log first: its index made
at an open holds ~22 s): told SIGCONT (a process stopped -- SIGSTOP -- ends as its stop asks), then `restart`ed through
the supervisor (its stop signal, SIGKILL after its stop wait, then its spec started again), over the owner's
connection (core/clients/supervisor.py's `connect`, as the machines service holds one). One plain line in its log
(logs/db-watch.log) says it: the process, how long it was silent, what was done and the pid it runs again as.

    declared(service)          the watch as core/services runs it, watching `service` (the log service's name)
    ask(path, db, wait)        -> "answered" | "silent" | "down"
    Watch(home, service, ...)  its rounds (`once`), its state (`status`): what `status` answers on its socket
    main()
"""

import argparse
import json
import os
import socket
import sys
import threading
import time
from typing import Any, Callable, Dict, List, Optional

from lighthouse.core import home as homes
from lighthouse.core.db import client as db_client
from lighthouse.core.services import process
from lighthouse.core.services.declared import Service as Declared

NAME = "db-watch"                   # its name in the supervisor (its log: logs/db-watch.log)
SOCKET = "db-watch.sock"            # in the home's run/
EVERY = 5.0                         # how often the database service is asked
ASK_WAIT = 2.0                      # how long one ask waits for its answers, in all
SILENT = 30.0                       # silent this long, its process running all along: started again
GRACE = 60.0                        # a process started less than this before: not counted (the log opened first)
RESTART_WAIT = 40.0                 # how long its new pid is waited for, to be said (the log's stop wait, and more)
STOP_WAIT = 2.0
PROBE = "the database service's watch, asking whether it answers"


def say(text: str) -> None:
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} db watch {os.getpid()}: {text}", flush=True)


def declared(service: str) -> Declared:
    """The watch as core/services runs it: watching `service`'s process (the log service's: core/log's NAME, given by
    whoever declares both -- core.log depends on core.db, not the other way), restarted if it dies, stopped first; its
    socket the home's data folder's, as the log service's (`data`: a split home's server runs both, DESIGN.md step
    42)."""
    return Declared(NAME, "lighthouse.core.db.watch", SOCKET, needs=(), restart="always", stop_wait=STOP_WAIT,
                    labels={"kind": "db_watch"}, args=("--service", service), data=True)


# -------------------------------------------------------------------------------------------- asking


def _frame(op: str, rid: int, args: Dict[str, Any]) -> bytes:
    body = json.dumps(args).encode("utf-8")
    return json.dumps({"id": rid, "op": op, "bytes": len(body)}).encode("utf-8") + b"\n" + body


def _answer(sock: socket.socket, buf: bytearray, rid: int, end: float) -> Optional[Dict[str, Any]]:
    """Request `rid`'s answer -- {"error"...} or {"value"} -- read off `sock` by `end`; None: the connection ended.
    socket.timeout past `end`."""
    while True:
        nl = buf.find(b"\n")
        if nl >= 0:
            header = json.loads(bytes(buf[:nl]))
            size = int(header.get("bytes") or 0)
            if len(buf) >= nl + 1 + size:
                body = bytes(buf[nl + 1:nl + 1 + size])
                del buf[:nl + 1 + size]
                if header.get("id") != rid:
                    continue
                if "error" in header:
                    return {"error": header.get("error")}
                return {"value": json.loads(body) if size else None}
        left = end - time.monotonic()
        if left <= 0:
            raise socket.timeout()
        sock.settimeout(left)
        got = sock.recv(65536)
        if not got:
            return None
        buf += got


def ask(path: str, db: str, wait: float = ASK_WAIT) -> str:
    """Whether the database service at `path` answers (module doc, ASKED): "answered", "silent" -- it took the
    connection, and answered nothing in `wait` seconds -- or "down": nothing serves there."""
    end = time.monotonic() + wait
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    buf = bytearray()
    try:
        sock.settimeout(wait)
        try:
            sock.connect(path)
        except socket.timeout:
            return "silent"
        except OSError:
            return "down"
        asks: List[Any] = [
            ("hello", {"protocol": 1, "interface": db_client.INTERFACE, "version": db_client.VERSION}),
            ("stats", {}),
            ("open", {"db": db, "write": False, "timeout": 1.0, "name": PROBE}),
        ]
        rid = 0
        while asks:
            op, args = asks.pop(0)
            rid += 1
            sock.sendall(_frame(op, rid, args))
            got = _answer(sock, buf, rid, end)
            if got is None:
                return "down"                       # (it hung up: going, or gone)
            if op == "open" and isinstance(got.get("value"), dict):
                session = got["value"].get("session")
                asks.append(("run", {"session": session, "sql": "SELECT count(*) FROM sqlite_master", "params": [],
                                     "page": 1}))
            elif op == "run":
                rid += 1                            # (its close sent, not waited for: the connection's end closes it)
                sock.sendall(_frame("close", rid, {"session": args["session"]}))
        return "answered"
    except socket.timeout:
        return "silent"
    except (OSError, ValueError):
        return "down"
    finally:
        sock.close()


# -------------------------------------------------------------------------------------------- the watch


class Watch:
    """Its rounds: `once()` asks, counts and restarts (module doc); `run(stopping)` every EVERY seconds. `supervisor`:
    a function making the owner's connection (core/clients/supervisor.py's connect, the home's), `asking`: `ask`."""

    def __init__(self, home: str, service: str, supervisor: Optional[Callable[[], Any]] = None,
                 asking: Callable[[str, str, float], str] = ask, told: Callable[[str], None] = say,
                 silent: float = SILENT, grace: float = GRACE, wait: float = ASK_WAIT,
                 restart_wait: float = RESTART_WAIT):
        self.home, self.service = home, service
        self.path, self.db = homes.db_socket(home), os.path.join(homes.data(home), "lighthouse.db")
        self.supervisor = supervisor or self._owner
        self.asking, self.told = asking, told
        self.silent_limit, self.grace, self.wait, self.restart_wait = silent, grace, wait, restart_wait
        self.client: Any = None
        self.silent_since: Optional[float] = None
        self.silent_pid: Optional[int] = None
        self.last = ""
        self.asked = 0
        self.heard: Dict[str, int] = {"answered": 0, "silent": 0, "down": 0}
        self.slowest = 0.0                  # the slowest ask answered, in seconds: how near SILENT a busy service came
        self.restarts: List[Dict[str, Any]] = []
        self._said: Dict[str, str] = {}
        self.lock = threading.Lock()

    def _owner(self) -> Any:
        from lighthouse.core.clients import supervisor as sv
        return sv.connect(self.home)

    def _said_once(self, key: str, text: str) -> None:
        if self._said.get(key) != text:
            self._said[key] = text
            self.told(text)

    def _process(self) -> Optional[Dict[str, Any]]:
        """The service's process as the supervisor lists it (None: not listed, or no supervisor to ask)."""
        for attempt in (1, 2):
            try:
                if self.client is None or getattr(self.client, "lost", None):
                    self.client = self.supervisor()
                return next((p for p in self.client.list() if p.get("name") == self.service), None)
            except Exception as exc:  # noqa: BLE001 - said once; asked again at the next round
                self.client = None
                if attempt == 2:
                    self._said_once("supervisor", f"the supervisor could not be asked ({type(exc).__name__}: {exc}): "
                                                  "a stuck database service cannot be started again until it can")
        return None

    def once(self, now: Optional[float] = None) -> str:
        """One round: what it found -- "answered", "down", "silent", "restarted"."""
        began = time.monotonic()
        heard = self.asking(self.path, self.db, self.wait)
        took = time.monotonic() - began
        now = time.time() if now is None else now
        with self.lock:
            self.asked += 1
            self.last = heard
            self.heard[heard] = self.heard.get(heard, 0) + 1
            if heard == "answered":
                self.slowest = max(self.slowest, took)
        if heard != "silent":
            self.silent_since = self.silent_pid = None
            return heard
        p = self._process()
        if p is None or p.get("state") != "running":
            self.silent_since = self.silent_pid = None
            return heard
        if p.get("started") and now - float(p["started"]) < self.grace:
            return heard                            # (just started: the log opened first)
        if self.silent_since is None or p.get("pid") != self.silent_pid:
            self.silent_since, self.silent_pid = now, p.get("pid")
            return heard
        silent_for = now - self.silent_since + self.wait    # (the first silent ask waited too)
        if silent_for < self.silent_limit:
            return heard
        self._restart(p, silent_for)
        self.silent_since = self.silent_pid = None
        return "restarted"

    def _restart(self, p: Dict[str, Any], silent_for: float) -> None:
        before = p.get("pid")
        what = f"the {self.service} service's process (pid {before}), the database service in it, answered nothing " \
               f"for {silent_for:.0f} s while it ran"
        try:
            try:
                self.client.signal(self.service, "CONT")    # (stopped -- SIGSTOP -- it ends as its stop asks)
            except Exception:  # noqa: BLE001 - its restart is what matters
                pass
            self.client.restart(self.service)
        except Exception as exc:  # noqa: BLE001 - said; asked again at the next round
            self.client = None
            self.told(f"{what}: its restart failed ({type(exc).__name__}: {exc})")
            return
        after = None
        end = time.monotonic() + self.restart_wait
        while time.monotonic() < end:
            q = self._process()
            if q is not None and q.get("pid") not in (None, before) and q.get("state") == "running":
                after = q.get("pid")
                break
            time.sleep(0.2)
        with self.lock:
            self.restarts.append({"at": time.time(), "pid": before, "silent": round(silent_for, 1), "now": after})
        self.told(f"{what}: restarted it through the supervisor -- " +
                  (f"it runs again as pid {after}" if after else
                   f"not seen running again within {self.restart_wait:.0f} s"))

    def status(self) -> Dict[str, Any]:
        with self.lock:
            return {"service": self.service, "asked": self.asked, "heard": dict(self.heard), "last": self.last,
                    "slowest": round(self.slowest, 3), "silent_since": self.silent_since,
                    "restarts": list(self.restarts)}

    def run(self, stopping: threading.Event, every: float = EVERY) -> None:
        self.told(f"watching the database service at {self.path} (in the {self.service} service's process): asked "
                  f"every {every:g} s, started again after {self.silent_limit:g} s silent")
        while not stopping.wait(every):
            try:
                self.once()
            except Exception as exc:  # noqa: BLE001 - said once; the next round goes on
                self._said_once("round", f"a round failed ({type(exc).__name__}: {exc})")


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--service", default="log")
    stopping = threading.Event()
    made: List[Watch] = []

    def handlers(started: process.Started) -> Dict[str, Callable[..., Any]]:
        a, _ = ap.parse_known_args(started.argv)
        made.append(Watch(started.home, a.service))
        threading.Thread(target=made[-1].run, args=(stopping,), name="db-watch", daemon=True).start()
        return {"status": lambda: made[-1].status()}
    try:
        return process.main(None, handlers, argv, name=NAME, stop_wait=STOP_WAIT)
    finally:
        stopping.set()


if __name__ == "__main__":
    sys.exit(main())
