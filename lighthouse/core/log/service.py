"""The log service (DESIGN.md, "Steps 16-21", 3.2 and 3.3; "Step 22"): the home's only writer of events, in its one
log.db, on a Unix socket, `run/log.sock` (lighthouse/core/home.py's `log_socket`). Every event write of the home's
processes comes here -- the context service's workers (each model call's new messages, in one request), the agent
service's (the runtime's facts, the context sources' events), the platform's (apps' events, after its capability
check) -- and `follow` tells who follows what was written: the agent service's state, the platform's apps. Standard
library, lighthouse.core and lighthouse.utils alone.

    python -P -m lighthouse.core.log.service --home <Lighthouse's home> [--socket S] [--parent PID]

DECLARED (`declared()`): core's one service, "log", needing none -- `lighthouse start` starts it first, `lighthouse restart`
and the agent service ensure it (lighthouse/core/services), and the supervisor starts it again if it dies; an agent
service that runs alone starts one of its own, ending with it (--parent). While it is down, a writer's call fails at
once (the client's LogDown: lighthouse/core/clients/log.py): the context service answers {"error"} and builds nothing, the
harness's own messages going through, logged; the agent service's writes retry.

THE DATABASE SERVICE (step 38): served by this process too, on run/db.sock -- lighthouse/core/db/server.py, started
with it and stopped with it: the one process that opens the home's databases for every other. Never in the log's way
(server.py's `Beside`): one that cannot start (its socket not to be made, an error of its own) is said in this log and
tried again every DB_RETRY seconds while the log goes on; an error in a session is that session's answer; one in its
own threads said and gone past.

THE PROTOCOL: utils/rpc's, its interface log.json (log 2.0; its client generated beside it, log_client.py): open,
declare, insert, withdraw, counts, body, query, follow (a feed), stats -- each request on a thread of its own, side by
side. (Its clients of before -- JSON lines, log 1 -- were answered on the same socket by legacy.py until step 22.5b's
full restart ended every process that spoke them.)

WRITES, AND THE GROUP COMMIT. Each database has one connection and one thread that writes it. A write is queued there
and answered once committed -- so a writer reads its own writes the moment it is answered. The thread commits at once
when it is idle; otherwise, once a commit is done, it takes whatever queued meanwhile into the next, each request in a
savepoint of its own (one that fails is undone alone, and answered its error). A commit takes at most MAX_REQUESTS
requests, MAX_EVENTS events, and BOUND seconds of work: what is left waits for the next, so the write lock is never
held long. No request waits for others to come: a batch adds no delay of its own. `tag` is the writer's own
({"gatherer": ...}), told back in `follow` alone.
"""

import argparse
import collections
import fcntl
import json
import os
import signal
import socket
import sqlite3
import sys
import threading
import time
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence

from lighthouse.core import home as homes
from lighthouse.core.db import write_gate
from lighthouse.core.log import read as reader, schema, store, sync
from lighthouse.core.log.read import Refused as Refused
from lighthouse.core.services import Service as Declared
from lighthouse.utils import rpc

NAME = "log"                        # its name in the supervisor
SOCKET = homes.LOG_SOCKET           # in the home's run/
LOG = "log-service.log"             # in the home's logs/
ENV = "LIGHTHOUSE_LOG_SOCKET"          # where its clients find it (lighthouse/core/clients/log.py)
INTERFACE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "log.json")
MAX_REQUESTS = 256                  # the most requests one commit takes
MAX_EVENTS = 20000                  # ... and events
BOUND = 0.05                        # once a commit's work has run this long, what is left waits for the next (seconds)
BUSY_MS = 8000                      # how long a commit waits for the write lock another writer holds
SLOW = 0.5                          # a commit (or a wait for the lock) this long is said in the log
FOLLOW_QUEUE = 10000                # changes a follower may be behind by: then it is let go (it follows again)
START_WAIT = 5.0                    # how long `ensure` waits for one it started to answer
STOP_WAIT = 15.0                    # how long the supervisor gives it to commit what it has, at its stop
LIMIT = 1 << 30                     # the longest line


def say(text: str) -> None:
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} log service {os.getpid()}: {text}", flush=True)


# -------------------------------------------------------------------------------------------- one database's writer


class Pending:
    __slots__ = ("op", "req", "reply", "size", "queued")

    def __init__(self, op: str, req: dict, reply: Callable[[dict], None]):
        self.op, self.req, self.reply = op, req, reply
        events = req.get("events")
        self.size = len(events) if isinstance(events, list) else 1
        self.queued = time.monotonic()


class Database:
    """One file the service writes: its connection, its thread, what is queued for it (module doc)."""

    def __init__(self, service: "Service", path: str):
        self.service, self.path = service, path
        self.queue: "collections.deque[Pending]" = collections.deque()
        self.cond = threading.Condition()
        self.conn: Optional[sqlite3.Connection] = None
        self.spec: Optional[store.Spec] = None
        self.version: Optional[int] = None             # PRAGMA schema_version the spec was read at
        self.stopping = False
        self.made = False                               # it made the file (`open` says so once)
        self.thread = threading.Thread(target=self._run, name=f"log-writer {os.path.basename(path)}", daemon=True)
        self.thread.start()

    def submit(self, pending: Pending) -> None:
        with self.cond:
            if self.stopping:
                pending.reply({"error": "the log service is stopping"})
                return
            self.queue.append(pending)
            self.cond.notify()

    def stop(self) -> None:
        with self.cond:
            self.stopping = True
            self.cond.notify()

    def _connect(self, create: bool) -> sqlite3.Connection:
        if self.conn is None:
            if not os.path.exists(self.path):
                if not create:
                    raise Refused(f"no database {self.path}")
                os.makedirs(os.path.dirname(self.path), exist_ok=True)
                self.made = True
            conn = sqlite3.connect(self.path, timeout=BUSY_MS / 1000, isolation_level=None, check_same_thread=False)
            conn.execute(f"PRAGMA busy_timeout={BUSY_MS}")
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA foreign_keys=ON")
            self.conn = conn
        return self.conn

    def _run(self) -> None:
        while True:
            with self.cond:
                while not self.queue and not self.stopping:
                    self.cond.wait()
                if not self.queue:
                    break
                batch: List[Pending] = []
                events = 0
                while self.queue and len(batch) < MAX_REQUESTS and events < MAX_EVENTS:
                    batch.append(self.queue.popleft())
                    events += batch[-1].size
            try:
                left = self._commit(batch)
            except Exception as exc:  # noqa: BLE001 - the thread never ends while the service runs: each answered
                say(f"a commit of {len(batch)} request(s) to {self.path} failed: {exc!r}")
                self._abandon(batch, f"not committed: {type(exc).__name__}: {exc}")
                left = []
            if left:
                with self.cond:
                    self.queue.extendleft(reversed(left))
        if self.conn is not None:
            self.conn.close()
            self.conn = None

    def _abandon(self, batch: List[Pending], why: str) -> None:
        self.spec = None
        try:
            if self.conn is not None and self.conn.in_transaction:
                self.conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        for p in batch:
            try:
                p.reply({"error": why})
            except Exception:  # noqa: BLE001
                pass

    def _commit(self, batch: List[Pending]) -> List[Pending]:
        """One transaction of `batch`'s requests, each in a savepoint: answered once committed -> those it left for the
        next (BOUND)."""
        stats = self.service.stats
        try:
            conn = self._connect(any(p.req.get("create") for p in batch))
        except (Refused, sqlite3.Error, OSError) as exc:
            for p in batch:
                p.reply({"error": str(exc)})
            return []
        # Schema changes and bulk imports can need large sorts. Choose before the transaction.
        disk_temp = self.spec is None or any(
            p.op in ("open", "declare") or p.req.get("bulk") for p in batch
        )
        conn.execute("PRAGMA temp_store = FILE" if disk_temp else "PRAGMA temp_store = MEMORY")
        asked = time.monotonic()
        try:
            conn.execute("BEGIN IMMEDIATE")
        except sqlite3.Error as exc:
            waited = time.monotonic() - asked
            say(f"no write lock on {self.path} in {waited:.2f} s: {exc}; {len(batch)} request(s) refused")
            stats["lock_failures"] += 1
            for p in batch:
                p.reply({"error": f"the log's write lock: {exc}"})
            return []
        begun = time.monotonic()
        waited = begun - asked
        stats["lock_wait_max"] = max(stats["lock_wait_max"], waited)
        stats["lock_wait_total"] += waited
        if waited >= 0.1:
            stats["lock_waits_slow"] += 1
        if waited >= SLOW:
            say(f"waited {waited:.2f} s for {self.path}'s write lock")
        done: List[tuple] = []
        changes: List[dict] = []
        left: List[Pending] = []
        try:
            version = conn.execute("PRAGMA schema_version").fetchone()[0]
            if self.spec is None or version != self.version:     # (first, or another writer declared since)
                making = time.monotonic()
                schema.create(conn)
                if time.monotonic() - making >= SLOW:           # (an index built on a file from before it, once)
                    say(f"{self.path}'s schema made in {time.monotonic() - making:.2f} s: its writes waited for it")
                self.spec, self.version = store.spec(conn), conn.execute("PRAGMA schema_version").fetchone()[0]
            for i, p in enumerate(batch):
                if i and time.monotonic() - begun > BOUND:
                    left = batch[i:]
                    break
                conn.execute("SAVEPOINT request")
                try:
                    result, more = self._apply(conn, p)
                except Exception as exc:  # noqa: BLE001 - this request's alone
                    conn.execute("ROLLBACK TO request")
                    conn.execute("RELEASE request")
                    self.spec = store.spec(conn)        # (a declare undone: read again)
                    done.append((p, {"error": f"{type(exc).__name__}: {exc}" if not isinstance(exc, Refused)
                                     else str(exc)}))
                    continue
                conn.execute("RELEASE request")
                done.append((p, result))
                changes += more
            conn.execute("COMMIT")
        except (sqlite3.Error, schema.OutdatedDatabase) as exc:
            say(f"a commit of {len(batch)} request(s) to {self.path} failed: {exc}")
            self._abandon(batch, f"{type(exc).__name__}: {exc}" if isinstance(exc, schema.OutdatedDatabase)
                          else f"not committed: {exc}")
            return []
        self.version = conn.execute("PRAGMA schema_version").fetchone()[0] if self.spec is not None else None
        ran = time.monotonic() - begun
        stats["commits"] += 1
        stats["requests"] += len(done)
        stats["events"] += sum(p.size for p, _ in done if p.op == "insert")
        stats["batch_max"] = max(stats["batch_max"], len(done))
        stats["commit_max"] = max(stats["commit_max"], ran)
        stats["commit_total"] += ran
        if ran >= SLOW:
            say(f"a commit of {len(done)} request(s) to {self.path} took {ran:.2f} s")
        for p, result in done:
            p.reply(result)
        for c in changes:
            c["db"] = self.path
        if changes:
            self.service.publish(changes)
        return left

    # ---- the requests

    def _apply(self, conn: sqlite3.Connection, p: Pending):
        req, op = p.req, p.op
        tag = req.get("tag") if isinstance(req.get("tag"), dict) else {}
        props = req.get("properties") if isinstance(req.get("properties"), dict) else {}
        if op == "open":
            schema.create(conn)
            self.spec = store.spec(conn)
            made, self.made = self.made, False
            return {"created": made}, []
        if op == "declare":
            types = req.get("types")
            if not isinstance(types, list):
                raise Refused("no types")
            also = [t for t in req.get("also") or () if isinstance(t, str)]
            before = set(self.spec.names) if self.spec else set()
            add = [n for n in req.get("add") or () if isinstance(n, str)]
            if add:                                     # properties of no type yet (a column for each)
                store.add_properties(conn, add, also)
            ids = store.declare(conn, types, also)
            self.spec = store.spec(conn)
            new = [n for n in self.spec.names if n not in before]
            return {"types": ids, "new": new}, [{"kind": "types", "types": ids, "new": new, "tag": tag}]
        if op == "sync_events":
            return sync.receive(self, conn, req)
        if op == "insert":
            return self._insert(conn, req, tag)
        if op == "withdraw":
            rows = req.get("rows")
            if not isinstance(rows, list):
                raise Refused("no rows")
            read_id = req.get("read_id") if isinstance(req.get("read_id"), int) else None
            n = store.withdraw(conn, rows, read_id)
            return {"withdrawn": n}, ([{"kind": "withdrawn", "rows": rows, "properties": props, "tag": tag}] if n else [])
        if op == "counts":
            counts = req.get("counts")
            if not isinstance(counts, dict):
                raise Refused("no counts")
            counts = {k: v for k, v in counts.items() if isinstance(k, str) and isinstance(v, int)
                      and not isinstance(v, bool) and v >= 0}
            n = store.set_counts(conn, props, counts)
            return {"events": n}, ([{"kind": "counts", "events": n, "properties": props, "tag": tag}] if n else [])
        raise Refused(f"no op {op!r}")

    def _add_types(self, conn: sqlite3.Connection, events: list, given: Sequence[str] = ()) -> None:
        """`add_types`: each event's type declared where it is not, with the properties its events carry, and a property
        an event carries of its own declared on its type -- all optional; one the request gave all its events (`given`)
        is not declared on a type that has the event (ag's `events_of` rule: refused where it does not declare it)."""
        sp = self.spec
        wanted: Dict[str, Dict[str, None]] = {}
        for e in events:
            name = e.get("type") if isinstance(e, dict) else None
            if not isinstance(name, str) or not name:
                continue
            own = e.get("properties") if isinstance(e.get("properties"), dict) else {}
            have = sp.types.get(sp.by_name[name], ("", {}))[1] if name in sp.by_name else None
            missing = [k for k, v in own.items() if isinstance(k, str) and v is not None
                       and (have is None or (k not in have and k not in given))]
            if have is None or missing:
                wanted.setdefault(name, {}).update(dict.fromkeys(missing))
        if wanted:
            store.declare(conn, [{"name": n, "properties": [{"name": k} for k in ps]} for n, ps in wanted.items()])
            self.spec = store.spec(conn)

    def _insert(self, conn: sqlite3.Connection, req: dict, tag: dict):
        events = req.get("events")
        if not isinstance(events, list):
            raise Refused("no events")
        if req.get("add_types"):
            self._add_types(conn, events, [g for g in req.get("given") or () if isinstance(g, str)])
        sp, bulk = self.spec, bool(req.get("bulk"))
        rows: List[Optional[int]] = []
        kept: List[int] = []
        made: Dict[str, dict] = {}
        changes: List[dict] = []
        for e in events:
            if not isinstance(e, dict):
                raise Refused(f"not an event: {str(e)[:120]}")
            type_id = e.get("type_id")
            if type_id is None and isinstance(e.get("type"), str):
                type_id = sp.by_name.get(e["type"])
                if type_id is None:
                    raise LookupError(f"no event type {e['type']!r} in this gatherer")
            own = e.get("properties") if isinstance(e.get("properties"), dict) else {}
            values = store.values(sp, type_id, own)
            event_id = e.get("id") or None
            if event_id is not None and not isinstance(event_id, str):
                raise TypeError(f"an event's id must be a string, not {event_id!r}")
            if not bulk and event_id and (e.get("stored") or store.stored(conn, sp, values, event_id)):
                back = store.revive(conn, sp, values, event_id)
                kept += back
                rows.append(None)
                if back:
                    changes.append({"kind": "revived", "rows": back, "properties": _set(own), "tag": tag})
                continue
            if e.get("stored"):
                rows.append(None)                       # (said stored, and not: nothing to store it with)
                continue
            raw = e.get("payload_json")
            if not isinstance(raw, str):
                if "payload" not in e:
                    raise Refused(f"an event with no payload: {str(e)[:120]}")
                raw = json.dumps(e["payload"], ensure_ascii=False)   # its keys as given (events.py's row_of)
            text = e.get("text") if isinstance(e.get("text"), str) else None
            tokens = e.get("tokens")
            if not isinstance(tokens, int) or isinstance(tokens, bool):
                tokens = store.rough_tokens(raw if text is None else text)
            at = e.get("at") if isinstance(e.get("at"), str) else store.now()
            row = store.insert_row(conn, sp.names, (at, event_id, type_id, raw, tokens, text, *values))
            rows.append(row)
            if row is not None:
                key = json.dumps(_set(own), sort_keys=True, default=str)
                c = made.get(key)
                if c is None:
                    c = made[key] = {"kind": "rows", "first": row, "row": row, "count": 0, "properties": _set(own),
                                     "tag": tag}
                c["row"], c["count"] = row, c["count"] + 1
        return {"rows": rows, "kept": kept}, changes + list(made.values())


def _set(properties: dict) -> dict:
    return {k: v for k, v in properties.items() if v is not None}


# -------------------------------------------------------------------------------------------- reads


_LOCAL = threading.local()


def _reader(path: str, *, memory_temp: bool = False) -> sqlite3.Connection:
    conns = getattr(_LOCAL, "conns", None)
    if conns is None:
        conns = _LOCAL.conns = {}
    key = (path, memory_temp)
    conn = conns.get(key)
    if conn is None:
        if not os.path.exists(path):
            raise Refused(f"no database {path}")
        from lighthouse.core.log import query
        conn = conns[key] = query.connect(path, memory_temp=memory_temp)
    return conn


def read(conn: sqlite3.Connection, op: str, req: Dict[str, Any]) -> Dict[str, Any]:
    """Answer a log read using the sync service's paging limits."""
    return reader.answer(conn, op, req, read_page=sync.page)


# -------------------------------------------------------------------------------------------- the service


class Follower:
    """One follower's changes, queued as they commit until it takes them (`take`): let go of (`gone`) once it is
    FOLLOW_QUEUE behind -- its feed ends, and it follows again, reading what it missed."""

    def __init__(self) -> None:
        self.queue: "collections.deque[dict]" = collections.deque()
        self.cond = threading.Condition()
        self.gone = False

    def tell(self, changes: List[dict]) -> None:
        with self.cond:
            if len(self.queue) + len(changes) > FOLLOW_QUEUE:
                self.gone = True                       # too far behind: let go of (it follows again, reading all)
            else:
                self.queue.extend(changes)
            self.cond.notify()

    def take(self, wait: float) -> List[dict]:
        """What is queued, waited for (`wait` seconds at most): [] for nothing yet."""
        with self.cond:
            if not self.queue and not self.gone:
                self.cond.wait(wait)
            changes = list(self.queue)
            self.queue.clear()
            return changes

    def end(self) -> None:
        with self.cond:
            self.gone = True
            self.cond.notify()


class Service:
    """The service's state: its databases, its followers, its counts (module doc)."""

    def __init__(self, home: str, gate: Optional[write_gate.Gate] = None):
        self.home = home
        self.gate = gate if gate is not None else write_gate.Gate(home)
        self.real = os.path.realpath(home)
        self.databases: Dict[str, Database] = {}
        self.named: Dict[str, Database] = {}             # each path a writer gave, once found in the home: its database
        self.lock = threading.Lock()
        self.followers: List[Follower] = []
        self.stopping = threading.Event()
        self.started = time.time()
        self.stats: Dict[str, Any] = collections.defaultdict(float)
        for k in ("commits", "requests", "events", "batch_max", "lock_waits_slow", "lock_failures", "follows"):
            self.stats[k] = 0

    def database(self, req: dict) -> Database:
        path = req.get("db")
        known = self.named.get(path) if isinstance(path, str) else None
        if known is not None:                           # (a path seen before, as given: found in the home then)
            return known
        if not isinstance(path, str) or not path:
            raise Refused("no db")
        given, path = path, os.path.abspath(path)
        if not os.path.realpath(path).startswith(self.real + os.sep):
            raise Refused(f"not a database of this home: {path}")
        with self.lock:
            db = self.databases.get(path)
            if db is None:
                db = self.databases[path] = Database(self, path)
            self.named[given] = db
            return db

    def publish(self, changes: List[dict]) -> None:
        with self.lock:
            followers = [f for f in self.followers if not f.gone]
            self.followers = followers
        for f in followers:
            f.tell(changes)

    def follower(self) -> Follower:
        f = Follower()
        with self.lock:
            self.followers.append(f)
        self.stats["follows"] += 1
        return f

    def counts(self) -> dict:
        return {**self.stats, "databases": sorted(self.databases), "followers": len(self.followers),
                "up": time.time() - self.started}

    def submit(self, op: str, req: dict, reply: Callable[[dict], None]) -> None:
        """A write (open, declare, insert, withdraw, counts) queued on its database: `reply` told its answer -- or
        {"error"} -- once committed."""
        self.gate.enter()
        admitted = True

        def completed(result: dict) -> None:
            nonlocal admitted
            if admitted:
                admitted = False
                self.gate.leave()
            reply(result)

        try:
            self.database(req).submit(Pending(op, req, completed))
        except BaseException:
            if admitted:
                self.gate.leave()
            raise

    def read(self, op: str, req: dict) -> dict:
        """A read (body, query), answered here and now."""
        return read(_reader(self.database(req).path, memory_temp=op == "body"), op, req)

    def stop(self) -> None:
        with self.lock:
            dbs = list(self.databases.values())
            followers, self.followers = self.followers, []
        for f in followers:
            f.end()
        for db in dbs:
            db.stop()
        for db in dbs:
            db.thread.join(STOP_WAIT)


def _words(exc: BaseException) -> str:
    """An exception as the service says it: a refusal in its own words, anything else its type first."""
    return str(exc) if isinstance(exc, Refused) else f"{type(exc).__name__}: {exc}"


class Handlers:
    """log.json's ops, answered by the service (rpc's handlers: each a method, its arguments by name). A write is
    "inline" (log.json): queued on its database as its connection's reading thread reads it, and answered later, by
    the thread that commits it -- no thread waiting between. A refusal, or a write that failed, is the error kind
    `refused`, its words the service's."""

    def __init__(self, service: Service):
        self.service = service

    def _write(self, op: str, req: Dict[str, Any]) -> Any:
        request = rpc.current()
        if request is None:                             # (called in this process: waited for)
            return self._waited(op, req)

        def reply(result: dict) -> None:
            if "error" in result:
                request.fail(rpc.Refused(str(result["error"])))
            else:
                request.answer(result)
        try:
            self.service.submit(op, req, reply)
        except rpc.Refused:
            raise
        except Exception as exc:  # noqa: BLE001 - said as the service of before said it
            raise rpc.Refused(_words(exc)) from None
        return request.later()

    def _waited(self, op: str, req: Dict[str, Any]) -> Any:
        done = threading.Event()
        answer: List[dict] = []

        def reply(result: dict) -> None:
            answer.append(result)
            done.set()
        self.service.submit(op, req, reply)
        done.wait()
        if "error" in answer[0]:
            raise rpc.Refused(str(answer[0]["error"]))
        return answer[0]

    def open(self, db: str, create: bool = False) -> Any:
        return self._write("open", {"db": db, "create": create})

    def declare(self, db: str, types: List[Any], add: List[Any] = [], also: List[Any] = [],  # noqa: B006
                tag: Any = {}) -> Any:  # noqa: B006 - (rpc gives every argument: its defaults are never used)
        return self._write("declare", {"db": db, "types": types, "add": add, "also": also, "tag": tag})

    def insert(self, db: str, events: List[Any], tag: Any = {}, add_types: bool = False,  # noqa: B006
               given: List[Any] = [], bulk: bool = False, create: bool = False) -> Any:  # noqa: B006
        return self._write("insert", {"db": db, "events": events, "tag": tag, "add_types": add_types,
                                      "given": given, "bulk": bulk, "create": create})

    def sync_events(self, db: str, instance: str, first: int, events: List[Any]) -> Any:
        return self._write("sync_events", {"db": db, "instance": instance, "first": first, "events": events})

    def synced_events(self, db: str, after: int = 0, limit: int = sync.BATCH) -> dict:
        return self._read("synced_events", {"db": db, "after": after, "limit": limit})

    def withdraw(self, db: str, rows: List[Any], read_id: Any = None, properties: Any = {},  # noqa: B006
                 tag: Any = {}) -> Any:  # noqa: B006
        return self._write("withdraw", {"db": db, "rows": rows, "read_id": read_id, "properties": properties,
                                        "tag": tag})

    def counts(self, db: str, counts: Dict[str, Any], properties: Any = {}, tag: Any = {}) -> Any:  # noqa: B006
        return self._write("counts", {"db": db, "counts": counts, "properties": properties, "tag": tag})

    def _read(self, op: str, req: Dict[str, Any]) -> dict:
        try:
            return self.service.read(op, req)
        except Exception as exc:  # noqa: BLE001
            raise rpc.Refused(_words(exc)) from None

    def body(self, db: str, row: Any) -> dict:
        return self._read("body", {"db": db, "row": row})

    def query(self, db: str, after: Any = 0, types: Any = None, match: Any = None, limit: Any = 500,
              withdrawn: bool = False) -> dict:
        return self._read("query", {"db": db, "after": after, "types": types, "match": match, "limit": limit,
                                    "withdrawn": withdrawn})

    def follow(self) -> Iterator[dict]:
        request = rpc.current()
        f = self.service.follower()
        try:
            while not f.gone and not self.service.stopping.is_set():
                changes = f.take(1.0)
                if request is not None and request.stopped():
                    return
                yield from changes
        finally:
            f.end()

    def stats(self) -> dict:
        return self.service.counts()


_interface: Optional[rpc.Interface] = None


def interface() -> rpc.Interface:
    global _interface
    if _interface is None:
        _interface = rpc.Interface.load(INTERFACE_FILE)
    return _interface


def declared() -> Declared:
    """The log service as core/services runs it: needing none, restarted if it dies, stopped after every writer
    (stop_order), given STOP_WAIT to commit what it has; its socket the home's data folder's (`data`: a split home's
    server runs it, DESIGN.md step 42 -- core/home.py's `log_socket`)."""
    return Declared(NAME, "lighthouse.core.log.service", SOCKET, needs=(), restart="always", stop_wait=STOP_WAIT, log=LOG,
                    labels={"kind": "log_service"}, start_wait=START_WAIT, stop_order=1, data=True)


def _listen(path: str) -> socket.socket:
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    listener.bind(path)                             # (no umask about it: the process's own, which its other threads'
    os.chmod(path, 0o600)                           # files and folders take meanwhile; its folder is the owner's)
    listener.listen(512)                            # (the system caps it: somaxconn)
    listener.settimeout(0.25)                       # (a stop is seen within it)
    return listener


def serve(home: str, path: Optional[str] = None, parent: Optional[int] = None) -> int:
    """The service on `path` (the home's log socket by default), until it is stopped (SIGTERM, SIGINT, SIGHUP), its
    socket or its run/ folder is gone, its supervisor is gone, or -- `parent` -- that process is no longer its parent;
    then what is queued committed, and it ends."""
    from lighthouse.core import lifeline
    home = homes.data(home)                         # (step 42) a split home's data folder: the server's, whoever starts it
    run = homes.run(home, make=True)
    lock = open(homes.log_lock(home), "a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        say(f"another log service runs for {home}: not started")
        time.sleep(2.0)
        return 3
    path = path or homes.log_socket(home)
    service = Service(home)
    server = rpc.Server(path, interface(), Handlers(service), name="log",
                        hello={"schema": schema.VERSION, "data_folder": os.path.realpath(home)},
                        check_args=False)          # (its arguments checked by the service, as they always were)
    control = write_gate.serve(service.gate)
    if homes.is_server(home):
        handoff = write_gate.serve(service.gate, export=True)
        probe = write_gate.serve_probe(service.gate)
    else:
        handoff = probe = None
    listener = _listen(path)
    inode = os.stat(path).st_ino
    server.inode = inode                            # (listened on here: its socket's stop and its home's seen)
    stop = service.stopping
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, lambda *_: stop.set())
    lifeline.watch()
    if parent:
        def parent_gone() -> None:
            while os.getppid() == parent and not stop.is_set():
                time.sleep(1.0)
            stop.set()
        threading.Thread(target=parent_gone, name="log-parent", daemon=True).start()
    say(f"serving {path} for {home} (log {interface().version}; read schema {schema.VERSION}): the home's one "
        f"writer of events")
    from lighthouse.core.db import server as db_server   # (step 38) the database service, in this process: its socket
    db = db_server.Beside(home, stop, say, service.gate)            # beside this one, run/db.sock -- a fault of its never the log's
    while not stop.is_set():
        try:
            sock, _ = listener.accept()
        except socket.timeout:
            try:
                if os.stat(path).st_ino != inode or not os.path.isdir(run):
                    break
            except OSError:
                break                                   # its socket gone (its home removed): it ends
            continue
        except OSError:
            if stop.is_set():
                break
            continue
        sock.settimeout(None)
        server.adopt(sock)
    say("stopping: what is queued committed first")
    listener.close()
    control.stop(1.0)
    if handoff is not None:
        handoff.stop(1.0)
    if probe is not None:
        probe.stop(1.0)
    db.stop()                                       # (its sessions closed: their open transactions rolled back)
    try:
        if os.stat(path).st_ino == inode:
            os.unlink(path)
    except OSError:
        pass
    service.stop()
    server.stop(1.0)
    say(f"stopped ({service.stats['commits']:.0f} commits, {service.stats['requests']:.0f} requests)")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m lighthouse.core.log.service")
    ap.add_argument("--home", required=True, help="Lighthouse's home")
    ap.add_argument("--socket", help="its socket (default: the home's run/log.sock)")
    ap.add_argument("--parent", type=int, default=0, help="end once this process is no longer its parent")
    a = ap.parse_args(argv)
    home = os.path.abspath(os.path.expanduser(a.home))
    scratch = os.path.join(homes.run(homes.data(home), make=True), "sqlite-tmp")
    os.makedirs(scratch, mode=0o700, exist_ok=True)
    if os.environ.get("SQLITE_TMPDIR") != scratch:
        # Some SQLite builds read the process's starting environment. Set it before either service opens a connection.
        command = [sys.executable, "-P", "-m", "lighthouse.core.log.service", *(sys.argv[1:] if argv is None else argv)]
        os.execve(sys.executable, command, {**os.environ, "SQLITE_TMPDIR": scratch})
    return serve(home, a.socket, a.parent or None)


if __name__ == "__main__":
    sys.exit(main())
