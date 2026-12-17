"""The context sources' host in the agent service (DESIGN.md "Steps 16-21", 3.6; "Step 22"): each source the agent
layer runs (found.py's `runnable`) is a service declared as the groups have it on (`declared`: core/services' Service
"source-<app>", answering once its socket takes a connection -- it speaks the apps' protocol, not utils/rpc's),
ensured through the client the agent service holds its processes through, restarted by the supervisor if it dies
("always"), and left running when the agent service restarts (taken back then, as its record in run/ says). For each,
a thread of the host's:

    its process       ensured ("source-<app>": started unless it runs, one of before step 22.3 replaced), with a
                      token of its own (LIGHTHOUSE_SOURCE_TOKEN), its data folder (<home>/apps/<app>/data) and log
                      (<home>/apps/<app>/source.log); its record written (run/source-<app>.json, 0600: socket, token,
                      what it asks) for the context service's workers, which ask it before calls (asking.py)
    its connection    the host's, as "host": what it asks up it answered -- `events.insert {events, group}` checked
                      (types it declares; a group it is on; an event naming an agent, one of that group) and passed to
                      the log service (core's writes), `events.query` (rows of its `watches` types after a row, or one
                      agent's newest before a row, as `watched` hands them), `log`
    its watches       the log's new rows of the types it watches, read through the view (`read`: view/watched.py) and
                      handed to it in batches (`watched`), oldest first, from where it says it has taken them to (a
                      restart catches up from there, at most CATCH_UP seconds back; a first run from FIRST_CATCH_UP
                      seconds back: each found by a few lookups by row, whatever the log's size)
    its crashes       three restarts in a minute: stopped, and its record says it is off (and why); the workers skip it
                      from then on. Said in the agent service's log, as is each start.
    its leftovers     (step 40.1) a source's process the home's supervisor runs from before that no host here runs --
                      its app found no more (an update took it out: the supervisor kept it, and restarted it from the
                      folder that is gone, without end, if it died) or refused -- stopped as the host starts
                      (`leftovers`), its record and socket removed once it has ended, one line said for each. Only a
                      process named source-<name> on the home's own supervisor: never an app's backend (app-<name>).
                      A client's copy no host keeps: clients.py's `look`, the same way.

    Hosting(home, feed, say)   .start() (under a supervisor: else none runs, said), .close() (the processes left)"""

import json
import os
import secrets
import socket
import threading
import time
from collections import deque
from typing import TYPE_CHECKING, Any, Callable, Deque, Dict, List, Optional, Protocol, Sequence, Tuple

if TYPE_CHECKING:
    from lighthouse.agents.context.sources.clients import Clients
    from lighthouse.core.clients import log as log_client
    from lighthouse.core.clients import supervisor as sv
    from lighthouse.core.log.writes import Writes

from lighthouse.core import home as homes
from lighthouse.core.services import Service

from lighthouse.agents.model.agent import GroupId
from lighthouse.agents.model.plain import as_object

from . import found


class WatchFeed(Protocol):
    """What the host reads of the home's log for its sources' watches (the view's watched.Feed, which the agent service
    gives it): its databases, and their rows of the watched types, as the log's JSON objects."""
    def dbs(self) -> List[Tuple[str, Optional[str]]]: ...
    def row_since(self, db: str, seconds: float) -> int: ...
    def belongs(self, group: GroupId, channel: str) -> bool: ...
    def read_before(self, db: str, group: Optional[GroupId], channel: str, before: int, types: Sequence[str],
                    limit: int) -> List[Dict[str, Any]]: ...
    def read(self, db: str, group: Optional[GroupId], after: int, types: Sequence[str],
             limit: int) -> Tuple[List[Dict[str, Any]], int]: ...


PROTOCOL = "1.5"
CRASHES, CRASH_SPAN = 3, 60.0       # restarts within the span that turn a source off
CONNECT_AGAIN = 0.5                 # seconds between tries to reach a source
BATCH = 500                         # rows of the watched types a `watched` hands at most
CATCH_UP = 600.0                    # seconds of the log a source started again is caught up on, at most: what came
                                    # longer ago than this is not handed (the files have changed since; a check of a
                                    # call that old finds nothing the call did)
FIRST_CATCH_UP = 120.0              # seconds of the log a source's first run is handed (what came just before it: the
                                    # results of calls the processes it takes over from may not have finished with)
LOOK = 1.0                          # seconds between looks for new rows besides the log's feed (and at its crashes)
STOP_WAIT = 5.0
PLACED_READ = 2.0                   # (32.3d2) seconds the agents on clients are kept between reads
START_WAIT = 0.0                    # how long `ensure` waits for one it started to answer: not at all (its host
                                    # connects as it can, CONNECT_AGAIN)
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
_DROPPED_ENV = ("LIGHTHOUSE_APP", "LIGHTHOUSE_AGENT", "LIGHTHOUSE_AGENT", "CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID", "LIGHTHOUSE_PLATFORM",
                "LIGHTHOUSE_CONTEXT_SOCKET")


PREFIX = "source-"                  # a source's process on a supervisor: source-<its app's name>
KIND = "context_source"             # its label `kind`


def process_name(name: str) -> str:
    return f"{PREFIX}{name}"


def stop_listed(client: "sv.Client", process: str) -> Optional[Dict[str, Any]]:
    """(step 40.1) Process `process` stopped on supervisor `client` -- not restarted, waited for, its entry collected
    -> its entry as it was listed (None: none was). RuntimeError where it has not ended in time (left listed); the
    client's own errors (not reached) raised as they are."""
    listed = next((p for p in client.list() if p["name"] == process), None)
    if listed is None:
        return None
    client.stop(process, STOP_WAIT)
    client.wait(process, STOP_WAIT + 5.0)
    still = next((p for p in client.list() if p["name"] == process), None)
    if still is not None and still.get("state") != "exited":
        raise RuntimeError(f"it has not ended in {STOP_WAIT + 5.0:.0f} s")
    if still is not None:
        client.collect(process)
    return listed


def forget(home: str, name: str, machine: Optional[str] = None) -> None:
    """A source's record and socket in run/ removed (`machine`: its copy's on that client, and its splice here)."""
    for path in (homes.source_record(home, name, machine), homes.source_socket(home, name, machine)):
        try:
            os.unlink(path)
        except OSError:
            pass


def stopped_said(listed: Dict[str, Any]) -> str:
    """How a process stopped was, in a few words: its pid where it ran, else that it did not (and its restarts: one
    restarted from a folder that is gone ends at once, every time)."""
    if listed.get("state") in ("running", "stopping"):
        return f"pid {listed.get('pid')}"
    n = listed.get("restarts") or 0
    return f"not running, restarted {n}x" if n else "not running"


class _Conn:
    def __init__(self, sock: socket.socket):
        self.sock, self.reader = sock, sock.makefile("rb")
        self.lock = threading.Lock()
        self.waiting: Dict[int, Dict[str, Any]] = {}
        self.n = 0

    def send(self, msg: Dict[str, Any]) -> bool:
        data = (json.dumps(msg, ensure_ascii=False, default=str) + "\n").encode("utf-8")
        with self.lock:
            try:
                self.sock.sendall(data)
                return True
            except OSError:
                return False

    def close(self) -> None:
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass


def source_service(source: found.Source, sock: str, data: str, log: str, token: str, base: Dict[str, str],
                   root: str = _ROOT) -> Service:
    """Context source `source` as core/services runs it (module doc): its command line the apps' library's (in the
    checkout at `root`), its token and data folder in its environment, answering once its socket takes a connection --
    the home's (SourceHost's), or (32.3d2) a client's copy, worked out there with its own paths (launch_there.py's
    `source`)."""
    sdk = os.path.join(root, "lighthouse", "sdk")
    path = os.pathsep.join([root, sdk] + [p for p in base.get("PYTHONPATH", "").split(os.pathsep)
                                          if p and p not in (root, sdk)])
    return Service(process_name(source.name), "lighthouse_app.context_source", os.path.basename(sock), restart="always",
                   stop_wait=STOP_WAIT, log=log, labels={"kind": KIND, "app": source.name},
                   argv=("--folder", source.folder, "--entry", source.entry, "--socket", sock, "--name", source.name),
                   env={"PYTHONPATH": path, "PYTHONUNBUFFERED": "1", "LIGHTHOUSE_SOURCE_TOKEN": token,
                        "LIGHTHOUSE_SOURCE_DATA": data, "LIGHTHOUSE_SOURCE_NAME": source.name},
                   cwd=source.folder, answers="socket", start_wait=START_WAIT)


def base_env(env: Dict[str, str]) -> Dict[str, str]:
    """What a source's process is started from: `env` less what is a caller's own (_DROPPED_ENV)."""
    return {k: v for k, v in env.items() if k not in _DROPPED_ENV}


class SourceHost:
    def __init__(self, hosting: "Hosting", source: found.Source):
        self.h, self.s = hosting, source
        self.name = process_name(source.name)
        self.socket = homes.source_socket(hosting.home, source.name)
        self.record_path = homes.source_record(hosting.home, source.name)
        self.data = os.path.join(hosting.home, "apps", source.name, "data")
        self.log_path = os.path.join(hosting.home, "apps", source.name, "source.log")
        self.token = ""
        self.conn: Optional[_Conn] = None
        self.cursors: Dict[str, int] = {}                  # database -> the last row handed
        self.restarts: Deque[float] = deque()
        self.seen_restarts: Optional[int] = None
        self.off: Optional[str] = None
        self.wake = threading.Event()

    # -- its process

    def _record(self, pid: Optional[int]) -> None:
        r = {"name": self.s.name, "socket": self.socket, "token": self.token, "pid": pid, "protocol": PROTOCOL,
             "outputs": list(self.s.outputs), "texts": self.s.texts, "watches": list(self.s.watches),
             "before_call": self.s.before_call, "off": self.off, "at": time.time(), **self._said()}
        homes.run(self.h.home, make=True)
        tmp = self.record_path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            json.dump(r, fh)
        os.replace(tmp, self.record_path)

    def close(self) -> None:
        """The hosting closing: its connection closed (its process left running: taken back by the next host)."""
        self.wake.set()
        if self.conn is not None:
            self.conn.close()

    def _said(self) -> Dict[str, Any]:
        """What its record says besides (clients.py's: its machine, the agents it serves there)."""
        return {}

    def supervisor(self) -> "sv.Client":
        """The supervisor its process is run by: the home's (clients.py's: its client's)."""
        return self.h.supervisor()

    def _mine(self, event: Dict[str, Any]) -> bool:
        """(32.3d2) Whether a watched event is this copy's to be handed: the home's takes none of an agent run on a
        client (that client's copy does: clients.py)."""
        return self.h.on_client(str(event.get("agent") or "")) is None

    def _kept(self) -> Dict[str, Any]:
        try:
            with open(self.record_path) as fh:
                got = json.load(fh)
            return as_object(got) or {}
        except (OSError, ValueError):
            return {}

    def _kept_token(self) -> str:
        return str(self._kept().get("token") or "")

    def declared(self, token: str) -> Service:
        """The source as core/services runs it (module doc, `source_service`)."""
        return source_service(self.s, self.socket, self.data, self.log_path, token, base_env(self.h.env()))

    def ensure(self) -> None:
        from lighthouse.core.services import declared_by, ensure
        client = self.h.supervisor()
        listed = next((p for p in client.list() if p["name"] == self.name), None)
        kept = self._kept_token()
        mine = listed is not None and listed["state"] != "exited" and bool(kept) and \
            declared_by(listed, self.declared(kept))
        if listed is not None and listed["state"] != "exited" and not kept:
            client.stop(self.name, STOP_WAIT)       # (its token not known: started again with one)
            client.wait(self.name, STOP_WAIT + 5.0)
        self.token = kept if mine else secrets.token_hex(16)
        os.makedirs(self.data, exist_ok=True)
        base = {k: v for k, v in self.h.env().items() if k not in _DROPPED_ENV}
        got = ensure(self.declared(self.token), self.h.home, client, env=base)
        if not got.started:
            self.seen_restarts = (listed or {}).get("restarts") or 0
            self._record(got.pid)
            self.h.say(f"context source {self.s.name}: runs (pid {got.pid}), taken back")
            return
        self.seen_restarts = 0
        self._record(got.pid)
        self.h.say(f"context source {self.s.name}: started (pid {got.pid}); its log {self.log_path}"
                   + ("" if got.answers else f" -- {got.said}"))

    def _crashed(self) -> bool:
        """Whether it has died CRASHES times in CRASH_SPAN (the supervisor's count of its restarts): then stopped, and
        its record says it is off."""
        listed = next((p for p in self.supervisor().list() if p["name"] == self.name), None)
        if listed is None:
            return False
        n = listed.get("restarts") or 0
        now = time.time()
        if self.seen_restarts is not None and n > self.seen_restarts:
            self.restarts.extend([now] * (n - self.seen_restarts))
        self.seen_restarts = n
        while self.restarts and now - self.restarts[0] > CRASH_SPAN:
            self.restarts.popleft()
        if len(self.restarts) < CRASHES:
            return False
        self.off = f"it ended {len(self.restarts)} times in {CRASH_SPAN:.0f} s: turned off; its log {self.log_path}"
        try:
            self.supervisor().stop(self.name, STOP_WAIT)
        except Exception:  # noqa: BLE001
            pass
        self._record(None)
        self.h.say(f"context source {self.s.name}: {self.off}")
        return True

    # -- its connection

    def _open(self) -> socket.socket:
        """A connection to its socket: here, the home's (clients.py's: through its client's supervisor)."""
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            s.settimeout(1.0)
            s.connect(self.socket)
        except OSError:
            s.close()
            raise
        return s

    def _connect(self) -> Optional[_Conn]:
        try:
            s = self._open()
        except Exception:  # noqa: BLE001 - not reached now: tried again
            return None
        try:
            s.settimeout(1.0)
            s.sendall((json.dumps({"id": 0, "op": "hello", "role": "host", "token": self.token,
                                   "protocol": PROTOCOL}) + "\n").encode())
            c = _Conn(s)
            line = c.reader.readline()
            hello: Dict[str, Any] = json.loads(line) if line else {}
            if not hello.get("ok"):
                s.close()
                return None
            s.settimeout(None)
        except (OSError, ValueError):
            s.close()
            return None
        after: Dict[str, Any] = as_object(hello.get("after")) or {}
        self.cursors = {}
        for db, _ in self.h.feed.dbs():
            kept = after.get(db) if isinstance(after.get(db), int) else None
            self.cursors[db] = max(kept or 0, self.h.feed.row_since(db, FIRST_CATCH_UP if kept is None else CATCH_UP))
        return c

    def run(self) -> None:
        try:
            self.ensure()
        except Exception as exc:  # noqa: BLE001
            self.h.say(f"context source {self.s.name}: not started ({exc!r})")
            return
        while not self.h.closed.is_set() and self.off is None:
            c = self._connect()
            if c is None:
                if self._crashed():
                    return
                self.h.closed.wait(CONNECT_AGAIN)
                continue
            self.conn = c
            threading.Thread(target=self._feeding, args=(c,), name=f"source-feed-{self.s.name}", daemon=True).start()
            self._serve(c)
            self.conn = None
            c.close()
            if not self.h.closed.is_set() and self._crashed():
                return

    def _serve(self, c: _Conn) -> None:
        """What the source asks up the connection, answered; the answers to the host's own requests taken."""
        while not self.h.closed.is_set():
            try:
                line = c.reader.readline()
            except (OSError, ValueError):
                return
            if not line:
                return
            try:
                msg = as_object(json.loads(line))
            except ValueError:
                continue
            if msg is None:
                continue
            if "op" not in msg:                                     # an answer to the host's `watched`
                with c.lock:
                    said_id: Any = msg.get("id")
                    slot = c.waiting.pop(said_id, None)
                if slot is not None:
                    slot["answer"] = msg
                    slot["event"].set()
                continue
            threading.Thread(target=self._answer, args=(c, msg), daemon=True).start()

    def _answer(self, c: _Conn, msg: Dict[str, Any]) -> None:
        rid, op = msg.get("id"), msg.get("op")
        try:
            if op == "events.insert":
                out = {"rows": self._insert(msg.get("events") or [], msg.get("group"))}
            elif op == "events.query":
                out = self._query(msg)
            elif op == "log":
                self.h.say(f"context source {self.s.name}: {str(msg.get('text') or '')[:2000]}")
                out = {}
            else:
                c.send({"id": rid, "error": f"unknown op {op!r}"})
                return
        except Exception as exc:  # noqa: BLE001 - said to the source, which asked
            c.send({"id": rid, "error": f"{type(exc).__name__}: {exc}"})
            return
        c.send({"id": rid, "ok": True, **out})

    def _insert(self, events: List[Any], group: Any) -> List[Optional[int]]:
        if not isinstance(group, str) or not group:
            raise ValueError("events.insert names the group they belong to")
        cfg = found.group_config(group)
        if self.s.name not in found.on_in(cfg, {self.s.name: self.s}):
            raise PermissionError(f"{self.s.name} is not on in group {group}")
        for e in events:
            event = as_object(e)
            if event is None or event.get("type") not in self.s.outputs:
                raise PermissionError(f"an event of type {event.get('type') if event is not None else e!r}, which "
                                      f"{self.s.name} does not declare (outputs: {', '.join(self.s.outputs)})")
            properties: Dict[str, Any] = event.get("properties") or {}
            channel = properties.get("channel")
            if channel and not self.h.feed.belongs(group, str(channel)):
                raise PermissionError(f"agent {channel} is not of group {group}")
        if not events:
            return []
        return self.h.writes().insert(group, events, tag={"gatherer": group})

    def _query(self, msg: Dict[str, Any]) -> Dict[str, Any]:
        """Rows of its watched types as `watched` hands them: after a row (`after`), or one agent's newest before a
        row (`agent`, `before`), of a database of the home's (`db`: the one a handed event names)."""
        types = [t for t in msg.get("types") or self.s.watches if t in self.s.watches]
        dbs = dict(self.h.feed.dbs())
        db = msg.get("db") or next(iter(dbs), "")
        if db not in dbs:
            raise PermissionError(f"{db}: no database of the home's")
        limit = min(int(msg.get("limit") or BATCH), BATCH)
        if msg.get("agent"):
            return {"events": self.h.feed.read_before(db, dbs[db], str(msg["agent"]), int(msg.get("before") or 0),
                                                      types, limit)}
        events, last = self.h.feed.read(db, dbs[db], int(msg.get("after") or 0), types, limit)
        return {"events": events, "next": last}

    # -- its watches

    def _feeding(self, c: _Conn) -> None:
        if not self.s.watches:
            return
        while not self.h.closed.is_set() and self.conn is c:
            self.wake.clear()                            # (before reading: a row stored meanwhile wakes the wait below)
            moved = False
            for db, group in self.h.feed.dbs():
                if db not in self.cursors:
                    self.cursors[db] = 0
                events, last = self.h.feed.read(db, group, self.cursors[db], self.s.watches, BATCH)
                events = [e for e in events if self._mine(e)]
                if events and not self._hand(c, events):
                    return
                if last != self.cursors[db]:
                    self.cursors[db], moved = last, True
            if not moved:
                self.wake.wait(LOOK)

    def _hand(self, c: _Conn, events: List[Dict[str, Any]]) -> bool:
        with c.lock:
            c.n += 1
            rid = c.n
            slot: Dict[str, Any] = {"event": threading.Event(), "answer": None}
            c.waiting[rid] = slot
        if not c.send({"id": rid, "op": "watched", "events": events}):
            return False
        return slot["event"].wait(30.0)


class Hosting:
    def __init__(self, home: str, feed: WatchFeed, say: Callable[[str], None] = lambda line: None,
                 env: Optional[Callable[[], Dict[str, str]]] = None, clients: Optional["Clients"] = None):
        self.home, self.feed, self.say = home, feed, say
        self.env = env or (lambda: dict(os.environ))
        self.closed = threading.Event()
        self.hosts: Dict[str, SourceHost] = {}
        self.client: Optional["sv.Client"] = None
        self.follower: Optional["log_client.Feed"] = None
        self._writes: Optional["Writes"] = None
        # (32.3d2) the agents run on clients, and a copy of each source on each client with live runs (clients.py)
        self.clients = clients
        self.sources: Dict[str, found.Source] = {}               # those run here: the ones a client's copy may be of
        self.client_hosts: Dict[Tuple[str, str], SourceHost] = {}
        self.leftover_tries: Dict[Tuple[str, str], float] = {}  # (step 40.1) a copy left there not reached: its last try
        self._placed: Tuple[float, Dict[str, Tuple[str, bool]]] = (0.0, {})
        self._placed_lock = threading.Lock()

    def placed(self) -> Dict[str, Tuple[str, bool]]:
        """(32.3d2) Each agent run on a client: {its channel: (that machine, whether a run of it is live)}, read at
        most every PLACED_READ seconds (clients.py's Clients)."""
        if self.clients is None:
            return {}
        with self._placed_lock:
            at, got = self._placed
            if time.monotonic() - at < PLACED_READ:
                return got
        try:
            got = self.clients.placed()
        except Exception as exc:  # noqa: BLE001 - kept as it was, said
            self.say(f"context sources: the agents on clients not read ({exc!r})")
            return self._placed[1]
        with self._placed_lock:
            self._placed = (time.monotonic(), got)
        return got

    def on_client(self, channel: str) -> Optional[str]:
        """(32.3d2) The client agent `channel` runs on; None: the home."""
        found_at = self.placed().get(channel)
        return found_at[0] if found_at else None

    def supervisor(self) -> "sv.Client":
        """The supervisor that runs the sources (`start`'s): RuntimeError where none does."""
        if self.client is None:
            raise RuntimeError("no supervisor runs the context sources here")
        return self.client

    def writes(self) -> "Writes":
        if self._writes is None:
            from lighthouse.core.log.writes import Writes
            self._writes = Writes(self.home)
        return self._writes

    def start(self) -> None:
        from lighthouse.core.clients import supervisor as sv
        self.client = sv.current()
        every = found.find(self.home)
        if self.client is None:
            if every:
                self.say(f"context sources: none runs, no supervisor here ({', '.join(sorted(every))})")
            return
        refused: Dict[str, str] = {}
        for name, s in sorted(every.items()):
            why = s.refusal()
            if why:
                self.say(f"context source {name}: not run ({why})")
                refused[name] = why
                continue
            host = self.hosts[name] = SourceHost(self, s)
            self.sources[name] = s
            threading.Thread(target=host.run, name=f"source-host-{name}", daemon=True).start()
        threading.Thread(target=self.leftovers, args=(refused,), name="source-leftovers", daemon=True).start()
        if self.clients is not None:
            from lighthouse.agents.context.sources import clients
            if self.sources or clients.kept_copies(self.home):     # (none run here: the copies left there stopped)
                threading.Thread(target=clients.follow, args=(self,), name="source-clients", daemon=True).start()
        if any(h.s.watches for h in self.hosts.values()):
            from lighthouse.core.clients import log as log_client
            path = log_client.socket_of()
            if path:
                self.follower = log_client.follow(path, self._changed)

    def leftovers(self, refused: Dict[str, str]) -> List[str]:
        """(step 40.1; module doc) Each process named source-<name> on the home's own supervisor that no host here runs
        -- its app found no more, or refused (`refused`: why, by name) -- stopped, then its record and socket removed,
        one line said for each -> the names stopped. One not stopped is said, its record kept: looked at again as the
        agent service next starts."""
        client = self.supervisor()
        try:
            listed = client.list()
        except Exception as exc:  # noqa: BLE001 - said: the next start looks again
            self.say(f"context sources: the supervisor's processes not read ({exc!r}): none left from before stopped")
            return []
        stopped: List[str] = []
        for p in listed:
            process = str(p.get("name") or "")
            name = process[len(PREFIX):] if process.startswith(PREFIX) else ""
            labels = as_object(p.get("labels")) or {}
            if not name or name in self.hosts or labels.get("kind", KIND) != KIND:
                continue
            why = f"not run here ({refused[name]})" if name in refused else "its app is found no more"
            try:
                was = stop_listed(client, process)
            except Exception as exc:  # noqa: BLE001 - said, its record kept
                self.say(f"context source {name}: left running from before ({why}), not stopped: {exc}")
                continue
            forget(self.home, name)
            if was is not None:
                self.say(f"context source {name}: stopped ({stopped_said(was)}), left from before: {why}")
                stopped.append(name)
        return stopped

    def _changed(self, change: Dict[str, Any]) -> None:
        if change.get("kind") in ("rows", "revived"):
            for host in [*self.hosts.values(), *self.client_hosts.values()]:
                host.wake.set()

    def close(self) -> None:
        self.closed.set()
        if self.follower is not None:
            self.follower.close()
        for host in [*self.hosts.values(), *self.client_hosts.values()]:
            host.close()
