"""The database service (DESIGN.md, step 38): the one process that opens the home's databases -- log.db,
agents/context.db, agents/agents.db, lighthouse.db -- for every other process, which reads and writes them through it.
Served by the log service's process (lighthouse/core/log/service.py: `start`, beside log.sock) on run/db.sock
(lighthouse/core/home.py's `db_socket`), over utils/rpc; its interface db.json, its Python client client.py, the
platform's lighthouse/platform/src/connections/services/db_client.ts. Standard library, lighthouse.core and lighthouse.utils alone.

SESSIONS. A client's `open` makes a session: one SQLite connection inside the service, read-only unless asked for
writing, with the other databases it joins across attached (the context side reads the log beside its own tables).
Its statements run one at a time, as SQLite runs them: many readers at once (WAL), one write transaction a database
at a time. A session belongs to the client's connection: when that ends, each of its sessions is closed, an open
transaction rolled back -- what keeps a client that crashed, or whose link dropped, from holding a lock.

THE WRITE LOCK, IN TURN. A write session's transaction -- a BEGIN, a SAVEPOINT that opens one, a write run on its own
-- first takes its database's turn: a queue, first come first served, waited for the session's `timeout` at most, then
"database is locked" (SQLite's own words, as a busy timeout says them today). The turn is the service's fairness
alone: SQLite's lock stays the rule, so processes that open the file themselves (older code, during an update) write
beside the service's sessions, waited for as SQLite waits (busy_timeout). No exclusive locking mode, no cache that
assumes the service is the only writer.

A TRANSACTION LEFT IDLE. A write transaction whose client sends nothing for IDLE_LIMIT seconds while another session
waits for the turn is rolled back, its client told at its next statement ({"rolled_back": why}). Never cut:
- a statement running, however long (a VACUUM, a migration's UPDATE, an index made): only a transaction idle between
  statements is;
- a transaction no other session waits for;
- a session opened `long` (its reason said: a migration, the list's conversion, a context build that holds its
  transaction across work of its own);
- a backup (`backup`): the service's own, no client transaction.

WRITES RECORDED, SO A RETRY NEVER WRITES TWICE. A write carries its client's id (`txid`): a transaction's, sent with
its BEGIN and its COMMIT, or a write run on its own (an INSERT, UPDATE, DELETE, REPLACE or WITH statement, run in a
transaction of its own). Where it changed anything, the id is written to the database's COMMITS table in the same
transaction, just before its COMMIT -- committed with it or not at all. A client that lost the answer (the service
died, the link dropped) asks `committed` once the service is back: it answers once no session still settles that id
(a statement still running finishes first, and one whose client hung up is rolled back rather than committed), from
the table. Kept KEEP_COMMITS seconds. A statement of another kind run on its own (CREATE, ALTER, a PRAGMA) is
retried as it is: schema statements are made to run twice (IF NOT EXISTS).

FOLLOWING. `follow` tells each commit to a database, whoever made it: a thread reads each database's
`PRAGMA data_version` every WATCH_TICK seconds (at once after a session's commit), which moves when any other
connection commits -- a session's, or another process's on the file.

COPIES (step 45, R2: lighthouse/core/db/changes.py). While the server's copies.json lists a copy -- an instance on
another machine, reading copies of these databases -- each database records what changes (`changes.ensure`, made
again as its schema moves; taken away once no copy is listed), and a copy asks: `changes` (what changed after its
position), `snapshot` (its first: a file of the database as it is now, sent by `piece`, then `release`d). A copy not
listed is refused. An in-place VACUUM, which may renumber rowids, is refused while copies are kept.

    start(home, stopping)     the service on the home's db socket: its server and threads, until stopped (`stop()`)
    Beside(home, stop, said)  the same in the log service's process, never in the log's way: one that cannot
                              start said in the log and tried again every DB_RETRY seconds
    main()                    the service on its own, for every database under a folder: the test suite's
                              (`python -P -m lighthouse.core.db.server --root F --socket S --parent P`)
    Service, Database, Session, Handlers
"""

import base64
import collections
import itertools
import json
import os
import re
import socket
import sqlite3
import threading
import time
import zlib
from contextlib import closing, nullcontext
from typing import Any, Callable, Deque, Dict, Iterator, List, Optional, Sequence, Set, Tuple, cast
from urllib.parse import quote

from lighthouse.core import home as homes
from lighthouse.core.db import changes as recording
from lighthouse.core.db import initial_filing
from lighthouse.core.db import scope as scopes
from lighthouse.core.db.write_gate import Gate
from lighthouse.core.db.overlay import Writes
from lighthouse.core.db.sql import DML, ENDS, READS, keyword, savepoint_name, statements, value_in, value_out
from lighthouse.utils import rpc
from lighthouse.utils.rpc.link import Link

INTERFACE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "db.json")
NAME = "db"
PAGE = 2000                     # rows an answer carries, at most, by default: the rest by `more`
MAX_CURSORS = 64                # cursors a session keeps open for `more`: past it, the oldest let go of
IDLE_LIMIT = 30.0               # seconds a write transaction may sit idle holding the turn while another waits
MONITOR_TICK = 1.0              # how often idle transactions are looked at
WATCH_TICK = 0.05               # how often each database's data_version is read
IDLE_TICK = 1.0                 # ... how often the watch wakes while no database is known yet (an idle service's cost)
KEEP_COMMITS = 86400.0          # how long a write's id is kept (seconds)
PRUNE_EVERY = 500               # ... the old ones deleted once every this many recorded
COMMITS = "_db_service_commits"
SETTLE_WAIT = 10.0              # how long `committed` waits for a session still settling the id, by default
DB_RETRY = 5.0                  # seconds between tries of a service that could not start beside the log (Beside)
COPIES_TICK = 5.0               # (step 45) how often whether the server keeps copies is looked at, and its recording made
PRUNE_TICK = 600.0              # ... and what no copy needs pruned
PIECE = 4 * 1024 * 1024         # a snapshot's piece, at most, before it is compressed
COPIES_RUN = "copies"           # the snapshots being sent, in the home's run/
#: A test's (the retry test): the service ends at that point of a commit -- "before_commit" or "after_commit" -- once,
#: while the file TEST_EXIT_MARK names exists (removed as it ends), so the service started again goes on.
TEST_EXIT, TEST_EXIT_MARK = "LIGHTHOUSE_DB_TEST_EXIT", "LIGHTHOUSE_DB_TEST_EXIT_MARK"

_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def say(text: str) -> None:
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} db service {os.getpid()}: {text}", flush=True)


def _test_exit(point: str) -> None:
    if os.environ.get(TEST_EXIT) != point:
        return
    mark = os.environ.get(TEST_EXIT_MARK)
    if not mark:
        return
    try:
        os.unlink(mark)
    except OSError:
        return
    say(f"a test's exit at {point}")
    os._exit(17)


# -------------------------------------------------------------------------------------------- values, both ways


def params_in(p: Any) -> Any:
    if p is None:
        return ()
    if isinstance(p, dict) and not (len(cast(Dict[str, Any], p)) == 1 and ("$b" in p or "$f" in p)):
        return {str(k).lstrip("$:@"): value_in(v) for k, v in cast(Dict[str, Any], p).items()}
    if isinstance(p, (list, tuple)):
        return [value_in(v) for v in cast(Sequence[Any], p)]
    raise rpc.Invalid(f"a statement's parameters are a list or an object, not {type(cast(object, p)).__name__}")


def rows_out(rows: Sequence[Sequence[Any]]) -> List[List[Any]]:
    return [[value_out(v) for v in r] for r in rows]


def refused(exc: sqlite3.Error) -> rpc.Refused:
    """An SQLite error as an answer says it: its class's name, its words, its error name where SQLite gives one."""
    details: Dict[str, Any] = {"sqlite": type(exc).__name__}
    name = getattr(exc, "sqlite_errorname", None)
    if name:
        details["errorname"] = name
    code = getattr(exc, "sqlite_errorcode", None)
    if isinstance(code, int):
        details["errorcode"] = code
    return rpc.Refused(str(exc), details)


def _uri(path: str, read_only: bool) -> str:
    return f"file:{quote(path)}" + ("?mode=ro" if read_only else "")


# -------------------------------------------------------------------------------------------- a database


class Database:
    """One file the service opens: its turn for writing, and what is known of its changes (module doc)."""

    def __init__(self, service: "Service", path: str):
        self.service, self.path = service, path
        self.cond = threading.Condition()
        self.holder: Optional["Session"] = None
        self.queue: Deque["Session"] = collections.deque()
        self.version = 0                                # this service's sightings of its changes
        self.watch: Optional[sqlite3.Connection] = None
        # The watch connection is the watch thread's, and closed by `stop` from another: held around each use of it
        # and around its close, so it is never closed under a statement (SQLite's connection, closed while another
        # thread runs a statement on it, ends the process: a segmentation fault).
        self.watching = threading.Lock()
        self.seen: Optional[int] = None                 # its data_version, as last read
        self.recorded = 0
        self.commits_ready = False                      # its writes' records' table known to be there

    def take(self, s: "Session", timeout: float) -> None:
        """The turn for `s`, waited for in order (`timeout` seconds at most: "database is locked")."""
        stats = self.service.stats
        with self.cond:
            if self.holder is s:
                return
            self.service.gate.check_open()
            self.queue.append(s)
            asked = time.monotonic()
            end = asked + timeout
            try:
                while self.holder is not None or self.queue[0] is not s:
                    self.service.gate.check_open()
                    left = end - time.monotonic()
                    if left <= 0:
                        stats["turns_refused"] += 1
                        raise sqlite3.OperationalError("database is locked")
                    self.cond.wait(min(left, 1.0))
                self.service.gate.enter()
                self.holder = s
                s.holding_since = time.monotonic()
                waited = s.holding_since - asked
                stats["turns"] += 1
                stats["turn_wait_total"] += waited
                stats["turn_wait_max"] = max(stats["turn_wait_max"], waited)
            finally:
                try:
                    self.queue.remove(s)
                except ValueError:
                    pass
                self.cond.notify_all()

    def let_go(self, s: "Session") -> None:
        with self.cond:
            if self.holder is s:
                self.holder = None
                self.service.gate.leave()
                self.cond.notify_all()

    def waiting(self) -> int:
        with self.cond:
            return len(self.queue)

    def rang(self) -> None:
        """A session committed here: its followers told at once, not at the next tick."""
        self.service.rung.set()


# -------------------------------------------------------------------------------------------- a session


class Session:
    """One SQLite connection a client opened (module doc)."""

    def __init__(self, service: "Service", sid: int, db: Database, write: bool, attach: Sequence[Any], long: str,
                 timeout: float, name: str, overlay: bool = False, writable: bool = False):
        self.service, self.id, self.db, self.write, self.long, self.timeout, self.name = \
            service, sid, db, write, long, timeout, name
        self.writable = writable
        if overlay and write:
            raise rpc.Invalid("an overlay session is read only: its writes go to copies (overlay.py)")
        self.lock = threading.Lock()                    # one statement at a time
        # (an overlay session's connection begins its transactions as sqlite3's legacy control does -- after a
        # statement is prepared, so the copies its writes make come before its transaction, as the context side's
        # own connection had them; its client sends no BEGIN of its own: client.py)
        self.conn = sqlite3.connect(_uri(db.path, not write), uri=True, timeout=timeout,
                                    isolation_level=cast(Any, "" if overlay else None), check_same_thread=False)
        try:
            self.conn.execute(f"PRAGMA busy_timeout={int(timeout * 1000)}")
            if not write and not overlay and not long:
                self.conn.execute("PRAGMA temp_store = MEMORY")
            for given in attach:
                a = cast(Dict[str, Any], given) if isinstance(given, dict) else {}
                alias = a.get("as")
                if not isinstance(a.get("db"), str) or not isinstance(alias, str) or not _IDENT.match(alias):
                    raise rpc.Invalid(f"an attachment is {{db, as, write?}}, `as` a name: not {given!r}")
                other = service.database(a["db"])
                self.conn.execute(f"ATTACH DATABASE ? AS {alias}", (_uri(other.path, not a.get("write")),))
            #: (step 38.4) its writes kept apart, in copies of the tables in its temp schema (overlay.py)
            self.overlay: Optional[Writes] = Writes(self.conn) if overlay else None
            if not writable and not overlay:
                # Configured attachments above are opened read-only. SQL cannot
                # attach a writable file through an already-read-only session.
                self.conn.set_authorizer(_read_only_attach)
            if write and not db.commits_ready:         # (the writes' records' table made as the first write session
                self._commits_table()                   # opens, not at a first write: what a client reads of the
                db.commits_ready = True                 # file's schema then stays as it is: step 38.4)
        except BaseException:
            self.conn.close()
            raise
        self.cursors: "collections.OrderedDict[int, sqlite3.Cursor]" = collections.OrderedDict()
        self.made = itertools.count(1)
        self.txid: Optional[str] = None                 # the open transaction's id, its client's
        self.base = 0                                   # total_changes as it began
        self.opened_by: Optional[str] = None            # the savepoint that opened it
        self.holding = False                            # it holds its database's turn
        self.holding_since = 0.0
        self.busy = False                               # a statement of its runs now
        self.last = time.monotonic()                    # its last statement's end
        self.rolled_back: Optional[str] = None          # why the service rolled its transaction back: told once
        self.closed = False

    # -- running a statement

    def run(self, sql: str, params: Any, many: bool, script: bool, txid: Optional[str], page: int) -> Dict[str, Any]:
        conn = self.conn
        if script:
            return self._script(sql)
        kw = keyword(sql)
        if not conn.in_transaction:
            if kw in ("BEGIN", "SAVEPOINT"):
                return self._begin(sql, params, txid, kw, page)
            if self.write and kw in DML:
                return self._alone(sql, params, many, txid)
            if self.writable and kw not in READS:          # a schema statement, a VACUUM, ...: the turn while it runs
                self._take()
                try:
                    out = self._answer(self._exec(sql, params, many), None)
                finally:
                    if not conn.in_transaction:
                        self._ended(None)
                return out
            if self.writable and kw == "PRAGMA":
                # Some PRAGMAs change the file as their result is consumed.
                with self.service.gate.writing():
                    return self._answer(self._exec(sql, params, many), None)
            return self._answer(self._exec(sql, params, many), page)
        ends = kw in ENDS or (kw == "RELEASE" and self.opened_by is not None
                              and savepoint_name(sql) == self.opened_by)
        if ends and self.write:
            if self.txid and conn.total_changes != self.base:
                self._record(self.txid, None, None)
            _test_exit("before_commit")
            if _hung_up():
                conn.execute("ROLLBACK")
                self._ended(None)
                raise rpc.Lost("its client hung up before its COMMIT: rolled back")
        try:
            cur = self._exec(sql, params, many)
            out = self._answer(cur, page)
        finally:
            if not conn.in_transaction:
                self._ended(None)
        if ends:
            _test_exit("after_commit")
        return out

    def _begin(self, sql: str, params: Any, txid: Optional[str], kw: str, page: int) -> Dict[str, Any]:
        conn = self.conn
        if self.writable:
            self._take()
        try:
            cur = self._exec(sql, params, False)
        except BaseException:
            if not conn.in_transaction:
                self._ended(None)
            raise
        if conn.in_transaction:
            self.txid, self.base = txid, conn.total_changes
            self.opened_by = savepoint_name(sql) if kw == "SAVEPOINT" else None
            if txid:
                self.service.settling(txid, +1)
        else:
            self._ended(None)
        return self._answer(cur, page)

    def _alone(self, sql: str, params: Any, many: bool, txid: Optional[str]) -> Dict[str, Any]:
        """A write run on its own: a transaction of its own, its id recorded with its commit (module doc)."""
        conn = self.conn
        self._take()
        if txid:
            self.service.settling(txid, +1)
        changed = False
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                before = conn.total_changes
                out = self._answer(self._exec(sql, params, many), None)    # (every row, RETURNING's, before it ends)
                changed = conn.total_changes != before
                if txid and changed:
                    self._record(txid, out["rowcount"], out["lastrowid"])
                _test_exit("before_commit")
                if _hung_up():
                    raise rpc.Lost("its client hung up before its commit: rolled back")
                conn.execute("COMMIT")
            except BaseException:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise
            _test_exit("after_commit")
        finally:
            if txid:
                self.service.settling(txid, -1)
            self._let_go()
        if changed:
            self.db.rang()
        out["changes"], out["in_transaction"] = conn.total_changes, conn.in_transaction
        return out

    def _script(self, sql: str) -> Dict[str, Any]:
        conn = self.conn
        if self.writable and not self.holding:
            self._take()
        before = conn.total_changes
        try:
            for statement in statements(sql):           # (one by one in the session's own transaction: never the
                self._exec(statement, None, False)      # COMMIT executescript makes first -- a client wanting that,
        finally:                                        # Python's, sends it: client.py's script_of_cursor)
            if not conn.in_transaction:
                self._ended(None)
        if conn.total_changes != before:
            self.db.rang()
        return {"columns": None, "rows": [], "cursor": None, "rowcount": -1, "lastrowid": None,
                "changes": conn.total_changes, "in_transaction": conn.in_transaction}

    def _exec(self, sql: str, params: Any, many: bool) -> sqlite3.Cursor:
        if many:
            if not isinstance(params, list):
                raise rpc.Invalid("`many`: its parameters are a list of each statement's")
            rows = [params_in(p) for p in cast(List[Any], params)]
            if self.overlay is not None:
                return cast(sqlite3.Cursor, self.overlay.again(self.conn.executemany, sql, rows))
            return self.conn.executemany(sql, rows)
        # (none given -- not even an empty list -- bound as sqlite3 binds none: unbound marks read as NULL, what
        # an EXPLAIN of a statement with marks is asked with)
        args = (sql,) if params is None else (sql, params_in(params))
        if self.overlay is not None:
            return cast(sqlite3.Cursor, self.overlay.again(self.conn.execute, *args))
        if not self.writable and keyword(sql) == "VACUUM":
            # VACUUM INTO attaches its output internally. Some readers use
            # it for a backup before migrating a database.
            with self.service.gate.writing():
                self.conn.set_authorizer(None)
                try:
                    return self.conn.execute(*args)
                finally:
                    self.conn.set_authorizer(_read_only_attach)
        return self.conn.execute(*args)

    def _answer(self, cur: sqlite3.Cursor, page: Optional[int]) -> Dict[str, Any]:
        cols = [d[0] for d in cur.description] if cur.description else None
        rows: List[Any] = []
        kept = None
        if cols is not None:
            if page is None:
                rows = cur.fetchall()
            else:
                rows = cur.fetchmany(max(1, page))
                if len(rows) >= max(1, page):
                    kept = self._keep(cur)
        return {"columns": cols, "rows": rows_out(rows), "cursor": kept, "rowcount": cur.rowcount,
                "lastrowid": cur.lastrowid, "changes": self.conn.total_changes,
                "in_transaction": self.conn.in_transaction}

    def _keep(self, cur: sqlite3.Cursor) -> int:
        cid = next(self.made)
        self.cursors[cid] = cur
        while len(self.cursors) > MAX_CURSORS:
            _, old = self.cursors.popitem(last=False)
            old.close()
        return cid

    def more(self, cid: int, page: int) -> Dict[str, Any]:
        cur = self.cursors.get(cid)
        if cur is None:
            raise rpc.Refused(f"no cursor {cid} in session {self.id}: read to its end, or let go of")
        rows = cur.fetchmany(max(1, page))
        more: Optional[int] = cid
        if len(rows) < max(1, page):
            self.cursors.pop(cid, None)
            cur.close()
            more = None
        return {"rows": rows_out(rows), "cursor": more}

    def forget(self, cid: int) -> None:
        cur = self.cursors.pop(cid, None)
        if cur is not None:
            cur.close()

    # -- the turn, the transaction's end, the record

    def _take(self) -> None:
        if not self.holding:
            self.db.take(self, self.timeout)
            self.holding = True

    def _let_go(self) -> None:
        if self.holding:
            self.holding = False
            self.db.let_go(self)

    def _ended(self, why: Optional[str]) -> None:
        """Its transaction over -- committed, rolled back by its client, or by the service (`why`)."""
        changed = self.conn.total_changes != self.base if self.txid is not None or self.holding else False
        if self.txid:
            self.service.settling(self.txid, -1)
        self.txid, self.opened_by = None, None
        self._let_go()
        if why:
            self.rolled_back = why
        if changed:
            self.db.rang()

    def _commits_table(self) -> None:
        """The writes' records' table (COMMITS), made where the file has none yet."""
        if self.conn.execute("SELECT 1 FROM main.sqlite_master WHERE type = 'table' AND name = ?",
                             (COMMITS,)).fetchone() is None:
            self.conn.execute(f"CREATE TABLE IF NOT EXISTS main.{COMMITS} (id TEXT PRIMARY KEY, at REAL NOT NULL, "
                              "rowcount INTEGER, lastrowid INTEGER)")

    def _record(self, txid: str, rowcount: Optional[int], lastrowid: Optional[int]) -> None:
        conn = self.conn
        conn.execute(f"CREATE TABLE IF NOT EXISTS main.{COMMITS} (id TEXT PRIMARY KEY, at REAL NOT NULL, "
                     "rowcount INTEGER, lastrowid INTEGER)")
        now = time.time()
        conn.execute(f"INSERT OR REPLACE INTO main.{COMMITS} VALUES (?, ?, ?, ?)", (txid, now, rowcount, lastrowid))
        self.db.recorded += 1
        self.service.stats["writes_recorded"] += 1
        if self.db.recorded % PRUNE_EVERY == 1:
            conn.execute(f"DELETE FROM main.{COMMITS} WHERE at < ?", (now - KEEP_COMMITS,))

    def roll_back_idle(self, why: str) -> bool:
        """Its transaction rolled back by the service (an idle one, holding the turn while others wait): False where a
        statement of its runs now (never cut) or it holds none."""
        if not self.lock.acquire(blocking=False):
            return False
        try:
            if self.busy or not self.holding or not self.conn.in_transaction:
                return False
            try:
                self.conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            self._ended(why)
            return True
        finally:
            self.lock.release()

    def close(self) -> None:
        with self.lock:
            if self.closed:
                return
            self.closed = True
            for cur in self.cursors.values():
                try:
                    cur.close()
                except sqlite3.Error:
                    pass
            self.cursors.clear()
            try:
                if self.conn.in_transaction:
                    self.conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            self._ended(None)
            self.conn.close()


def _read_only_attach(op: int, _arg: Any, _other: Any, _db: Any, _source: Any) -> int:
    return sqlite3.SQLITE_DENY if op == sqlite3.SQLITE_ATTACH else sqlite3.SQLITE_OK


def _hung_up() -> bool:
    request = rpc.current()
    return request is not None and request.stopped()


# -------------------------------------------------------------------------------------------- the service


class Follower:
    def __init__(self, paths: Optional[Set[str]]):
        self.paths = paths
        self.queue: Deque[Dict[str, Any]] = collections.deque()
        self.cond = threading.Condition()
        self.gone = False

    def tell(self, item: Dict[str, Any]) -> None:
        if self.paths is not None and item["db"] not in self.paths:
            return
        with self.cond:
            if len(self.queue) > 10000:
                self.gone = True
            else:
                self.queue.append(item)
            self.cond.notify()

    def take(self, wait: float) -> List[Dict[str, Any]]:
        with self.cond:
            if not self.queue and not self.gone:
                self.cond.wait(wait)
            items = list(self.queue)
            self.queue.clear()
            return items

    def end(self) -> None:
        with self.cond:
            self.gone = True
            self.cond.notify()


class Service:
    """The service's state (module doc)."""

    def __init__(self, home: str, stopping: threading.Event, gate: Optional[Gate] = None):
        self.home, self.stopping = home, stopping
        self.gate = gate if gate is not None else Gate(home)
        self.real = os.path.realpath(home)
        self.lock = threading.Lock()
        self.databases: Dict[str, Database] = {}
        self.sessions: Dict[int, Session] = {}
        self.ids = itertools.count(1)
        self.settled = threading.Condition()
        self._settling: Dict[str, int] = {}
        self.followers: List[Follower] = []
        self.rung = threading.Event()
        self.started = time.time()
        self._said: Dict[str, str] = {}                # what each of its threads last said of an error
        self.stats: Dict[str, Any] = collections.defaultdict(float)
        for k in ("sessions", "statements", "turns", "turns_refused", "rolled_back_idle", "writes_recorded",
                  "follows", "hung_up", "copies_asked", "snapshots"):
            self.stats[k] = 0
        # (step 45) the copies kept: whether changes are recorded, each copy's last position by database, the
        # snapshots being sent
        self.recording = False
        self.positions: Dict[str, Dict[str, int]] = {}
        self.sent: Dict[str, str] = {}
        self.snapshots = itertools.count(1)
        self.schema_seen: Dict[str, int] = {}
        self.copies_rung = threading.Event()
        self.unkept: Dict[str, Set[Any]] = {}             # (copy, database, table) said once: no rule keeps it

    def database(self, path: Any) -> Database:
        if not isinstance(path, str) or not path:
            raise rpc.Invalid("no db")
        path = os.path.abspath(path)
        if not os.path.realpath(path).startswith(self.real + os.sep):
            raise rpc.Refused(f"not a database of this home ({self.home}): {path}")
        with self.lock:
            db = self.databases.get(path)
            if db is None:
                db = self.databases[path] = Database(self, path)
                self.rung.set()                         # (watched from now on)
            return db

    def open(self, db: str, write: bool, attach: Sequence[Any], long: str, timeout: float, name: str,
             overlay: bool = False) -> Session:
        d = self.database(db)
        sid = next(self.ids)
        writable = write or any(isinstance(a, dict) and cast(Dict[str, Any], a).get("write") for a in attach)
        with self.gate.writing() if writable else nullcontext():
            s = Session(self, sid, d, write, attach, long, timeout, name, overlay, writable)
        with self.lock:
            self.sessions[sid] = s
        self.stats["sessions"] += 1
        return s

    def closed(self, s: Session) -> None:
        s.close()
        with self.lock:
            self.sessions.pop(s.id, None)

    def hung_up(self, link: Link) -> None:
        """A client's connection ended: its sessions closed (on a thread: a statement of one may still run)."""
        sessions = cast(Dict[int, Session], link.data.pop("db_sessions", None) or {})
        if not sessions:
            return
        self.stats["hung_up"] += 1

        def close() -> None:
            for s in list(sessions.values()):
                self.closed(s)
        threading.Thread(target=close, name="db-hung-up", daemon=True).start()

    # -- writes being settled

    def settling(self, txid: str, by: int) -> None:
        with self.settled:
            n = self._settling.get(txid, 0) + by
            if n > 0:
                self._settling[txid] = n
            else:
                self._settling.pop(txid, None)
                self.settled.notify_all()

    def committed(self, db: str, txid: str, wait: float) -> Dict[str, Any]:
        d = self.database(db)
        end = time.monotonic() + max(0.0, wait)
        with self.settled:
            while self._settling.get(txid) and time.monotonic() < end:
                self.settled.wait(max(0.01, end - time.monotonic()))
            still = bool(self._settling.get(txid))
        row = None
        if os.path.exists(d.path):
            conn = sqlite3.connect(_uri(d.path, True), uri=True, timeout=8.0)
            try:
                row = conn.execute(f"SELECT rowcount, lastrowid FROM {COMMITS} WHERE id = ?", (txid,)).fetchone()
            except sqlite3.OperationalError as exc:
                if "no such table" not in str(exc):
                    raise
            finally:
                conn.close()
        return {"committed": row is not None, "rowcount": row[0] if row else None,
                "lastrowid": row[1] if row else None, "settling": still}

    # -- following

    def follow(self, dbs: Optional[Sequence[str]]) -> Iterator[Dict[str, Any]]:
        paths = {self.database(d).path for d in dbs} if dbs else None
        f = Follower(paths)
        with self.lock:
            self.followers.append(f)
            known = list(self.databases.values())
        self.stats["follows"] += 1
        request = rpc.current()
        try:
            for d in known:
                if paths is None or d.path in paths:
                    yield {"db": d.path, "version": d.version}
            while not f.gone and not self.stopping.is_set():
                items = f.take(1.0)
                if request is not None and request.stopped():
                    return
                yield from items
        finally:
            f.end()
            with self.lock:
                if f in self.followers:
                    self.followers.remove(f)

    def _publish(self, item: Dict[str, Any]) -> None:
        with self.lock:
            followers = list(self.followers)
        for f in followers:
            f.tell(item)

    def watch(self) -> None:
        """Each database's data_version read every WATCH_TICK (at once once rung): a change told (module doc). An
        error of its own said once and gone past: the thread never ends before the service does."""
        while not self.stopping.is_set():
            with self.lock:
                none = not self.databases
            self.rung.wait(IDLE_TICK if none else WATCH_TICK)     # (none known yet: rung as the first is)
            self.rung.clear()
            try:
                self._watch_once()
            except Exception as exc:  # noqa: BLE001 - never the log's trouble, nor the service's end
                self._said_once("watch", exc)

    def _said_once(self, where: str, exc: BaseException) -> None:
        said = f"{type(exc).__name__}: {exc}"
        if self._said.get(where) != said:
            self._said[where] = said
            say(f"its {where} thread met an error, and goes on: {said}")

    def _watch_once(self) -> None:
        with self.lock:
            dbs = list(self.databases.values())
        for d in dbs:
            with d.watching:
                if self.stopping.is_set():          # (stopped meanwhile: its connections are closed, none made again)
                    return
                try:
                    if d.watch is None:
                        # (not before the file holds a database: a connection made on an empty file never sees a
                        # change made after -- what changed meanwhile is told as it is first read, below)
                        if not os.path.exists(d.path) or os.path.getsize(d.path) == 0:
                            continue
                        d.watch = sqlite3.connect(_uri(d.path, True), uri=True, timeout=1.0, check_same_thread=False)
                    version = d.watch.execute("PRAGMA data_version").fetchone()[0]
                except (sqlite3.Error, OSError):
                    if d.watch is not None:
                        d.watch.close()
                    d.watch = None
                    continue
                schema = None                       # (read in the same hold where it will be asked for, below)
                if self.recording and d.seen is not None and version != d.seen:
                    try:
                        schema = d.watch.execute("PRAGMA schema_version").fetchone()[0]
                    except sqlite3.Error:
                        schema = None
            if d.seen is None:                      # (first read: what may have changed since it was known, told)
                d.seen = version
                d.version += 1
                self._publish({"db": d.path, "version": d.version})
            elif version != d.seen:
                d.seen = version
                d.version += 1
                self._publish({"db": d.path, "version": d.version})
                # (step 45: a table made since is recorded as soon as seen)
                if schema is not None and self.schema_seen.get(d.path) != schema:
                    self.schema_seen[d.path] = schema
                    self.copies_rung.set()

    def monitor(self) -> None:
        """Idle write transactions holding a turn others wait for, rolled back (module doc); an error of its own said
        once and gone past."""
        while not self.stopping.wait(MONITOR_TICK):
            try:
                self._monitor_once()
            except Exception as exc:  # noqa: BLE001 - never the log's trouble, nor the service's end
                self._said_once("monitor", exc)

    def _monitor_once(self) -> None:
        with self.lock:
            dbs = list(self.databases.values())
        now = time.monotonic()
        for d in dbs:
            with d.cond:
                holder, waiting = d.holder, len(d.queue)
            if holder is None or not waiting or holder.long or holder.busy:
                continue
            idle = now - holder.last
            if idle < IDLE_LIMIT:
                continue
            why = (f"rolled back by the database service: this transaction held {os.path.basename(d.path)}'s write "
                   f"lock {idle:.0f} s with no statement while {waiting} other session(s) waited (the limit is "
                   f"{IDLE_LIMIT:g} s; a session opened `long` has none). Nothing of it was committed: run it "
                   f"again.")
            if holder.roll_back_idle(why):
                self.stats["rolled_back_idle"] += 1
                say(f"{why} (session {holder.id} {holder.name!r})")

    # -- copies (step 45)

    def served(self) -> List[str]:
        """The home's four databases (each that is there): what a copy keeps."""
        paths = [homes.log_db(self.home), os.path.join(homes.data(self.home), "lighthouse.db"),
                 homes.agents_db(self.home), homes.context_db(self.home)]
        return [p for p in paths if os.path.exists(p) and os.path.getsize(p) > 0]

    @staticmethod
    def is_log(path: str) -> bool:
        return os.path.basename(path) == homes.LOG_DB

    def copies(self) -> None:
        """Whether the server keeps copies looked at every COPIES_TICK (at once once rung: a schema moved): each of its
        databases' recording made or taken away to match; what no copy needs pruned every PRUNE_TICK. An error of
        its own said once and gone past (a database locked: tried again next time)."""
        pruned = time.monotonic()
        first = True
        while not self.stopping.is_set():
            try:
                with self.gate.writing(required=False) as admitted:
                    if admitted:
                        self._copies_once(first)
                        first = False
                        if self.recording and time.monotonic() - pruned >= PRUNE_TICK:
                            pruned = time.monotonic()
                            self._prune()
            except Exception as exc:  # noqa: BLE001 - never the log's trouble, nor the service's end
                self._said_once("copies", exc)
            self.copies_rung.wait(COPIES_TICK)
            self.copies_rung.clear()

    def _copies_once(self, first: bool) -> None:
        listed = recording.enabled(self.home)
        was, self.recording = self.recording, listed
        if listed != was:
            say(f"copies of this server's databases {'listed' if listed else 'no longer listed'}: their changes "
                f"{'recorded' if listed else 'no longer recorded'}")
        if not listed and not first and not was:
            return                                      # (none listed, nothing left to take away: a stat alone)
        for path in self.served():
            conn = sqlite3.connect(path, timeout=10.0, isolation_level=None)
            try:
                if listed:
                    self.database(path)                     # (watched: its schema's moves ring this)
                    new = recording.ensure(conn, log=self.is_log(path))
                    if new:
                        say(f"{os.path.basename(path)}: changes recorded for {', '.join(new)}")
                elif recording.disable(conn):
                    say(f"{os.path.basename(path)}: changes no longer recorded (no copy listed)")
            finally:
                conn.close()

    def _prune(self) -> None:
        listed = recording.copies(self.home)
        for path in self.served():
            seen = [self.positions.get(c, {}).get(path) for c in listed]
            behind = min(cast(List[int], seen)) if seen and all(p is not None for p in seen) else None
            conn = sqlite3.connect(path, timeout=10.0, isolation_level=None)
            try:
                n = recording.prune(conn, behind)
                if n:
                    say(f"{os.path.basename(path)}: {n} recorded changes pruned (no copy needs them)")
            finally:
                conn.close()

    def recorded_now(self, path: str) -> None:
        """A database a listed copy asks of, its changes recorded now where they are not yet (one made since the last
        look -- a home's first platform makes lighthouse.db): its copy is never told `fresh` for want of them."""
        if not os.path.exists(path):
            return
        with self.gate.writing(required=False) as admitted:
            if admitted:
                self._record_now(path)
        self.database(path)

    def _record_now(self, path: str) -> None:
        conn = sqlite3.connect(path, timeout=10.0, isolation_level=None)
        try:
            if not recording.recorded(conn) or recording.missing(conn):
                new = recording.ensure(conn, log=self.is_log(path))
                if new:
                    say(f"{os.path.basename(path)}: changes recorded for {', '.join(new)} (a copy asked)")
        finally:
            conn.close()

    def _copy(self, copy: str) -> Dict[str, Any]:
        listed = recording.copies(self.home)
        if copy not in listed:
            raise rpc.Refused(f"no copy {copy!r} is listed in this server's {recording.COPIES_FILE}: a copy is added "
                              "with `lighthouse server add --on <machine>`")
        return listed[copy]

    def _scoped(self, copy: str, path: str) -> Tuple[Optional[Set[str]], Optional[Dict[str, Optional[str]]],
                                                      Optional[Set[str]]]:
        """A copy's scope (scope.py): its groups (None: whole), the rules of the database at `path` (None: every
        row), its channels now."""
        groups = scopes.scope_of(self._copy(copy))
        if groups is None:
            return None, None, None
        keep = scopes.keep(path)
        if not keep:
            say(f"{os.path.basename(path)}: no rule says what a copy by group keeps of it -- sent empty")
        return groups, keep, self.channels(groups)

    def channels(self, groups: Set[str]) -> Set[str]:
        """A copy by group's channels now (scope.py's `channels`), on connections of the service's own."""
        opened: List[Optional[sqlite3.Connection]] = []
        try:
            for path in (homes.log_db(self.home), homes.agents_db(self.home)):
                opened.append(sqlite3.connect(_uri(path, True), uri=True, timeout=8.0) if os.path.exists(path) else None)
            return scopes.channels(opened[0], opened[1], groups)
        finally:
            for c in opened:
                if c is not None:
                    c.close()

    @staticmethod
    def _packed(out: Dict[str, Any], compress: bool) -> Dict[str, Any]:
        if not compress:
            return out
        raw = json.dumps(out, separators=(",", ":")).encode()
        return {"z": base64.b64encode(zlib.compress(raw, 6)).decode("ascii"), "bytes": len(raw)}

    def file_initial(self, peer: socket.socket, expected_copy: str, actor: str, created: str,
                     group: str, folder: str) -> Dict[str, Any]:
        from lighthouse.core.machines.move_roster import locked_move_roster
        from lighthouse.core.router.bound_socket import binding, replica

        platform = self.database(os.path.join(self.home, "lighthouse.db")).path
        agents = self.database(homes.agents_db(self.home)).path
        log = self.database(homes.log_db(self.home)).path
        if not all(os.path.isfile(path) for path in (platform, agents, log)):
            return {"state": "waiting"}
        # The gate admits the operation before any DB lock. Neither the SQLite
        # transaction nor the roster lock is held when the gate is left.
        with self.gate.writing(), closing(sqlite3.connect(_uri(platform, False), uri=True, timeout=2.0)) as conn:
            conn.execute("ATTACH DATABASE ? AS agency", (_uri(agents, False),))
            conn.execute("ATTACH DATABASE ? AS history", (_uri(log, False),))
            # Lock against session changes and membership events as well as
            # tree writes. A conflicting writer can make us retry.
            conn.execute("BEGIN IMMEDIATE")
            with locked_move_roster(self.home) as roster:
                # (the replica the connection came through, by the mark its link bound it with: bound_socket.py)
                bound = replica(binding(peer, expected_copy), roster["copies"])
                if bound is None or bound != expected_copy:
                    return {"state": "declined"}
                state = initial_filing.place(conn, roster, bound, actor, created, group, folder)
                conn.commit()
        return {"state": state}

    def changes(self, db: str, copy: str, since: Dict[str, Any], compress: bool) -> Dict[str, Any]:
        d = self.database(db)
        groups, keep, chans = self._scoped(copy, d.path)
        fp = scopes.fingerprint(groups)
        self.stats["copies_asked"] += 1
        if since.get("scope") not in (None, fp):
            return self._packed({"fresh": True, "why": "the copy's scope changed (the server's copies.json)"}, compress)
        joined: Set[str] = set()
        if chans is not None:
            held = set(since.get("channels") or ())
            left = held - chans
            if left:
                return self._packed({"fresh": True, "why": f"{len(left)} channel(s) left the copy's groups: nothing of "
                                     "them is kept there"}, compress)
            joined = chans - held
        self.recorded_now(d.path)
        conn = sqlite3.connect(_uri(d.path, True), uri=True, timeout=8.0, isolation_level=None)
        try:
            if keep is not None and chans is not None and groups is not None:
                scopes.prepare(conn, chans, groups, joined)
            out = recording.changes(conn, since, self.is_log(d.path), keep=keep, joined=bool(joined))
        finally:
            conn.close()
        for table in out.pop("outside", None) or ():
            said = self.unkept.setdefault(copy, set())
            if (d.path, table) not in said:
                said.add((d.path, table))
                say(f"{os.path.basename(d.path)}: {table} changed, but no rule of scope.py keeps it in a copy by group: "
                    f"copy {copy} gets none of it (a write to it from there is not read back there)")
        if not out.get("fresh"):
            out["scope"] = fp
            if chans is not None and (joined or "channels" not in since):
                out["channels"] = sorted(chans)
            self.positions.setdefault(copy, {})[d.path] = int(since.get("seq") or 0)
        return self._packed(out, compress)

    def snapshot(self, db: str, copy: str) -> Dict[str, Any]:
        d = self.database(db)
        groups, keep, chans = self._scoped(copy, d.path)
        folder = os.path.join(homes.run(self.home, make=True), COPIES_RUN)
        os.makedirs(folder, mode=0o700, exist_ok=True)
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", copy)[:40]
        name = f"{safe}-{os.path.basename(d.path)}-{os.getpid()}-{next(self.snapshots)}"
        to = os.path.join(folder, name)
        self.recorded_now(d.path)
        conn = sqlite3.connect(d.path, timeout=8.0, isolation_level=None)
        try:
            if keep is not None and chans is not None and groups is not None:
                scopes.prepare(conn, chans, groups)
            pos = recording.snapshot(conn, to, self.is_log(d.path), keep)
            pos["scope"] = scopes.fingerprint(groups)
            if chans is not None:
                pos["channels"] = sorted(chans)
        except BaseException:
            for p in (to, to + "-journal"):
                if os.path.exists(p):
                    os.unlink(p)
            raise
        finally:
            conn.close()
        os.chmod(to, 0o600)
        with self.lock:
            self.sent[name] = to
        self.stats["snapshots"] += 1
        return {"name": name, "size": os.path.getsize(to), "position": pos}

    def piece(self, name: str, offset: int, size: int) -> Dict[str, Any]:
        with self.lock:
            path = self.sent.get(name)
        if path is None:
            raise rpc.Refused(f"no snapshot {name!r} (released, or the service started again): ask for another")
        with open(path, "rb") as f:
            f.seek(max(0, int(offset)))
            data = f.read(max(1, min(int(size), PIECE)))
            end = f.tell() >= os.fstat(f.fileno()).st_size
        return {"data": base64.b64encode(zlib.compress(data, 6)).decode("ascii"), "size": len(data), "end": end}

    def release(self, name: str) -> None:
        with self.lock:
            path = self.sent.pop(name, None)
        if path and os.path.exists(path):
            os.unlink(path)

    def sent_cleared(self) -> None:
        """Snapshots an earlier run left (it ended while sending one): removed."""
        folder = os.path.join(homes.run(self.home), COPIES_RUN)
        try:
            names = os.listdir(folder)
        except OSError:
            return
        for n in names:
            try:
                os.unlink(os.path.join(folder, n))
            except OSError:
                pass

    # -- the rest

    def backup(self, db: str, to: str) -> Dict[str, Any]:
        d = self.database(db)
        target = os.path.abspath(to)
        if not os.path.realpath(os.path.dirname(target)).startswith(self.real):
            raise rpc.Refused(f"a backup goes in this home ({self.home}): not {target}")
        with self.gate.writing():
            return self._backup(d.path, target)

    @staticmethod
    def _backup(source: str, target: str) -> Dict[str, Any]:
        src = sqlite3.connect(_uri(source, True), uri=True, timeout=8.0)
        try:
            dst = sqlite3.connect(target)
            try:
                src.backup(dst)
                pages = dst.execute("PRAGMA page_count").fetchone()[0]
            finally:
                dst.close()
        finally:
            src.close()
        return {"pages": pages}

    def check(self, db: str) -> Dict[str, Any]:
        d = self.database(db)
        conn = sqlite3.connect(_uri(d.path, True), uri=True, timeout=8.0)
        try:
            rows = [r[0] for r in conn.execute("PRAGMA quick_check").fetchall()]
        finally:
            conn.close()
        return {"ok": rows == ["ok"], "problems": [] if rows == ["ok"] else rows}

    def counts(self) -> Dict[str, Any]:
        with self.lock:
            sessions = len(self.sessions)
            dbs = {p: {"version": d.version, "waiting": len(d.queue), "held": d.holder is not None}
                   for p, d in self.databases.items()}
        return {**self.stats, "open_sessions": sessions, "databases": dbs, "followers": len(self.followers),
                "up": time.time() - self.started}

    def stop(self) -> None:
        with self.lock:
            sessions, self.sessions = list(self.sessions.values()), {}
            followers, self.followers = self.followers, []
            dbs = list(self.databases.values())
        for f in followers:
            f.end()
        for s in sessions:
            try:
                s.close()
            except Exception:  # noqa: BLE001 - each closed as it can be
                pass
        for d in dbs:
            with d.watching:                        # (never under the watch thread's statement)
                if d.watch is not None:
                    d.watch.close()
                    d.watch = None
        with self.lock:
            sent, self.sent = list(self.sent.values()), {}
        for p in sent:
            try:
                os.unlink(p)
            except OSError:
                pass
        self.copies_rung.set()


class Handlers:
    """db.json's ops (rpc's handlers): an SQLite error answered `refused` with {"sqlite": its class}."""

    def __init__(self, service: Service):
        self.service = service

    @staticmethod
    def _sessions() -> Dict[int, Session]:
        request = rpc.current()
        if request is None:
            return {}
        return cast(Dict[int, Session], request.link.data.setdefault("db_sessions", {}))

    def _session(self, session: int) -> Session:
        s = self._sessions().get(session)
        if s is None or s.closed:
            raise rpc.Refused(f"no session {session} on this connection: its connection to the database service "
                              "ended, or the service started again", {"lost": True})
        return s

    def open(self, db: str, write: bool = False, attach: Any = (), long: str = "", timeout: float = 8.0,
             name: str = "", overlay: bool = False) -> Dict[str, Any]:
        request = rpc.current()
        try:
            s = self.service.open(db, write, attach or (), long, float(timeout), name, bool(overlay))
        except sqlite3.Error as exc:
            raise refused(exc) from None
        if request is not None:
            self._sessions()[s.id] = s
        return {"session": s.id, "db": s.db.path, "write": s.write}

    def run(self, session: int, sql: str, params: Any = None, many: bool = False, script: bool = False,
            txid: Optional[str] = None, page: int = PAGE) -> Dict[str, Any]:
        s = self._session(session)
        with s.lock:
            if s.closed:
                raise rpc.Refused(f"session {session} is closed", {"lost": True})
            if s.rolled_back:
                why, s.rolled_back = s.rolled_back, None
                raise rpc.Refused(why, {"rolled_back": why})
            if self.service.recording and keyword(sql) == "VACUUM" and not re.search(r"\bINTO\b", sql, re.I):
                raise rpc.Refused("an in-place VACUUM is refused while this server's databases are copied to other "
                                  "machines: it may renumber rows the copies know them by (VACUUM INTO a file is "
                                  "allowed)", {"sqlite": "OperationalError"})
            s.busy = True
            try:
                self.service.stats["statements"] += 1
                return s.run(sql, params, many, script, txid, page)
            except sqlite3.Error as exc:
                raise refused(exc) from None
            finally:
                s.busy = False
                s.last = time.monotonic()

    def more(self, session: int, cursor: int, page: int = PAGE) -> Dict[str, Any]:
        s = self._session(session)
        with s.lock:
            try:
                return s.more(cursor, page)
            except sqlite3.Error as exc:
                raise refused(exc) from None

    def forget(self, session: int, cursor: int) -> None:
        try:
            s = self._session(session)
        except rpc.Refused:
            return
        with s.lock:
            s.forget(cursor)

    def close(self, session: int) -> None:
        s = self._sessions().pop(session, None)
        if s is not None:
            self.service.closed(s)

    def committed(self, db: str, txid: str, wait: float = SETTLE_WAIT) -> Dict[str, Any]:
        try:
            return self.service.committed(db, txid, float(wait))
        except sqlite3.Error as exc:
            raise refused(exc) from None

    def follow(self, dbs: Optional[List[str]] = None) -> Iterator[Dict[str, Any]]:
        return self.service.follow(dbs)

    def backup(self, db: str, to: str) -> Dict[str, Any]:
        try:
            return self.service.backup(db, to)
        except sqlite3.Error as exc:
            raise refused(exc) from None

    def check(self, db: str) -> Dict[str, Any]:
        try:
            return self.service.check(db)
        except sqlite3.Error as exc:
            raise refused(exc) from None

    def stats(self) -> Dict[str, Any]:
        return self.service.counts()

    def file_initial(self, copy: str, actor: str, created: str, group: str, folder: str,
                     server: Optional[str] = None, move: Optional[str] = None) -> Dict[str, Any]:
        from lighthouse.core.router.bound_socket import binding, replica

        request = rpc.current()
        if request is None or not copy or replica(binding(request.link.sock, copy), (copy,)) != copy:
            return {"state": "declined"}
        if not actor or ":" in actor or not created or not group or not re.fullmatch(r"folder:[0-9]+", folder):
            raise rpc.Invalid("initial filing requires a session, creation time, group and folder")
        try:
            return self.service.file_initial(request.link.sock, copy, actor, created, group, folder)
        except sqlite3.Error as exc:
            raise refused(exc) from None

    def changes(self, db: str, copy: str, since: Any = None, compress: bool = True) -> Dict[str, Any]:
        try:
            return self.service.changes(db, copy, cast(Dict[str, Any], since or {}), bool(compress))
        except sqlite3.Error as exc:
            raise refused(exc) from None

    def snapshot(self, db: str, copy: str) -> Dict[str, Any]:
        try:
            return self.service.snapshot(db, copy)
        except sqlite3.Error as exc:
            raise refused(exc) from None

    def piece(self, name: str, offset: int = 0, size: int = PIECE) -> Dict[str, Any]:
        return self.service.piece(name, offset, size)

    def release(self, name: str) -> None:
        self.service.release(name)


_interface: Optional[rpc.Interface] = None


def interface() -> rpc.Interface:
    global _interface
    if _interface is None:
        _interface = rpc.Interface.load(INTERFACE_FILE)
    return _interface


class Running:
    """The service as `start` started it: `stop()` ends it -- its sessions closed, their transactions rolled back."""

    def __init__(self, service: Service, server: rpc.Server, path: str):
        self.service, self.server, self.path = service, server, path

    def stop(self, wait: float = 1.0) -> None:
        self.service.stopping.set()
        self.server.stop(wait)
        self.service.stop()


#: The files the service's process may hold open, at least: each session holds its database's file, its -wal and
#: -shm, and those of what it attaches -- the macOS default of 256 is met by a few dozen sessions (a test run's
#: hundreds of threads' connections, a busy home's workers): past it, "unable to open database file".
OPEN_FILES = 10240


def _more_files() -> None:
    """The process's limit of open files raised to OPEN_FILES (or its hard limit, if lower) -- once, as it serves."""
    try:
        import resource
        soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
        want = OPEN_FILES if hard == resource.RLIM_INFINITY else min(OPEN_FILES, hard)
        if soft != resource.RLIM_INFINITY and soft < want:
            resource.setrlimit(resource.RLIMIT_NOFILE, (want, hard))
    except (ImportError, ValueError, OSError):
        pass                                            # (as it was: said by SQLite when met)


def _serve(service: Service, path: str) -> Running:
    _more_files()
    server = rpc.Server(path, interface(), Handlers(service), name=NAME, on_closed=service.hung_up,
                        hello={"data_folder": service.real})
    server.start()
    service.sent_cleared()
    for target, name in ((service.watch, "db-watch"), (service.monitor, "db-monitor"), (service.copies, "db-copies")):
        threading.Thread(target=target, name=name, daemon=True).start()
    return Running(service, server, path)


def start(home: str, stopping: Optional[threading.Event] = None, path: Optional[str] = None,
          gate: Optional[Gate] = None) -> Running:
    """The database service for `home` on `path` (its db socket by default), answering from now on (module doc)."""
    service = Service(home, stopping or threading.Event(), gate)
    homes.run(home, make=True)
    path = path or homes.db_socket(home)
    running = _serve(service, path)
    say(f"serving {path} for {home} (db {interface().version})")
    return running


class Beside:
    """The service in the log service's process (lighthouse/core/log/service.py), never in the log's way: started now,
    or -- where it cannot be (its socket not to be made, an error of its own) -- that said in the log (`said`) and
    tried again every DB_RETRY seconds while the log goes on; its own stop, set by `stop()` alone, so nothing of it
    ends the log. An error in a session is that session's answer (rpc's); one in its threads said and gone past."""

    def __init__(self, home: str, log_stopping: threading.Event, said: Callable[[str], None],
                 gate: Optional[Gate] = None):
        self.home, self.said, self.gate = home, said, gate
        self.stopping = threading.Event()               # its own: the log's stop is not handed to it
        self.log_stopping = log_stopping
        self.running: Optional[Running] = None
        self.lock = threading.Lock()
        self.last = ""
        if not self._try(first=True):
            threading.Thread(target=self._again, name="db-start", daemon=True).start()

    def _try(self, first: bool = False) -> bool:
        try:
            running = start(self.home, self.stopping, gate=self.gate)
        except Exception as exc:  # noqa: BLE001 - whatever it is, the log goes on
            why = f"{type(exc).__name__}: {exc}"
            if first or why != self.last:
                self.said(f"the database service could not start ({why}): the log goes on without it, and it is "
                          f"tried again every {DB_RETRY:g} s")
            self.last = why
            return False
        with self.lock:
            if self.stopping.is_set():                  # (stopped meanwhile)
                running.stop()
                return True
            self.running = running
        if not first:
            self.said("the database service started")
        return True

    def _again(self) -> None:
        while not self.stopping.wait(DB_RETRY) and not self.log_stopping.is_set():
            if self._try():
                return

    def stop(self) -> None:
        with self.lock:
            self.stopping.set()
            running, self.running = self.running, None
        if running is not None:
            try:
                running.stop()
            except Exception as exc:  # noqa: BLE001 - the log's stop goes on
                self.said(f"the database service's stop: {type(exc).__name__}: {exc}")


def main(argv: Optional[Sequence[str]] = None) -> int:
    """The service on its own, for every database under a folder -- the test suite's (tests/_suite_home): its homes are
    throwaway folders of the temporary folder, with no log service of their own, so one service serves them all.
    A home's own service is its log service's process's (`start`).

        python -P -m lighthouse.core.db.server --root FOLDER --socket PATH [--parent PID]

    It ends on SIGTERM or SIGINT, and once the process `--parent` names is no longer its parent."""
    import argparse
    import signal
    a = argparse.ArgumentParser(prog="lighthouse.core.db.server")
    a.add_argument("--root", required=True, help="the folder whose databases it serves")
    a.add_argument("--socket", required=True, help="the socket it serves on")
    a.add_argument("--parent", type=int, default=0, help="end once this process is no longer its parent")
    args = a.parse_args(argv)
    stopping = threading.Event()

    def stop(_sig: int, _frame: Any) -> None:
        stopping.set()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, stop)
    root = os.path.realpath(args.root)
    running = _serve(Service(root, stopping), args.socket)
    say(f"serving {args.socket} for every database under {root} (db {interface().version})")
    while not stopping.wait(0.5):
        if args.parent and os.getppid() != args.parent:
            break
    running.stop()
    try:
        os.unlink(args.socket)
    except OSError:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
