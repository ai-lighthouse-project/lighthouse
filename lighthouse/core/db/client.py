"""The database service's Python client (DESIGN.md, step 38; the service: server.py, its interface db.json):
connections that read and write the home's databases through the service as sqlite3's connections do -- execute,
executemany, executescript, cursors, fetchone / fetchmany / fetchall and iteration, rows by name (Row, as sqlite3.Row
reads), transactions by SQL or by `with conn:` and sqlite3's legacy transaction control (isolation_level), sqlite3's
own exceptions with SQLite's words -- so code written for a sqlite3 connection runs on one unchanged. Standard library,
lighthouse.core and lighthouse.utils alone.

    connect(database, read_only=False, timeout=8.0, isolation_level="", attach=(), long="", home=None,
            socket=None, name="", overlay=False)  -> Connection: a session of the service on `database` (a file of its
            home); `overlay` (db 1.1): read only, its writes kept apart in copies (lighthouse/core/db/overlay.py)
    socket_for(database, home, env)   where the service is: LIGHTHOUSE_DB_SOCKET (ENV), else the home's run/db.sock
                                      (its home: `home`, else the database's folder -- agents/'s parent for the agent
                                      layer's)
    DbDown           (sqlite3.OperationalError) the service did not answer within RECONNECT_WAIT -- said plainly: it
                     is not running, or is starting again. The next statement tries again (nothing to reopen).
    TransactionLost  (sqlite3.OperationalError) the transaction this statement was part of was rolled back -- the
                     service started again, the link dropped, or the service rolled back one left idle: nothing of it
                     was committed. Run it again (the transaction helpers do, once).
    follow(socket, dbs, on_change, on_lost)   a thread told each commit to those databases (the service's `follow`)
    ping(socket), wait_for(socket, seconds), backup(database, to), check(database), stats(socket)

ONE CONNECTION A PROCESS. Every Connection of a process reaches the service over one rpc connection (its calls side
by side), each its own session there. When that connection ends -- the service stops or dies -- every session ends
with it, its open transaction rolled back by SQLite. The next statement connects again, and on a new session:

- outside a transaction, a statement whose answer was lost is run again -- but a write (an INSERT, UPDATE, DELETE,
  REPLACE or WITH run on its own) only once the service says it was not committed (`committed`, by the id it carried:
  server.py's "Writes recorded"); where it was, its answer is what the service recorded (rowcount, lastrowid);
- inside a transaction, the statement raises TransactionLost -- unless it was the COMMIT, and the service says the
  transaction was committed: then it is answered as committed.
So a write is never applied twice: a test kills the service between a commit and its answer (tests/test_db_service.py).
"""

import collections
import contextlib
import os
import re
import sqlite3
import threading
import time
import uuid
from typing import (Any, Callable, ContextManager, Deque, Dict, Generator, Iterable, List, Mapping, Optional,
                    Sequence, Tuple, cast)

from lighthouse.core import home as homes
from lighthouse.core.db.sql import DML, ENDS, LEGACY_DML, expanded, keyword, savepoint_name, value_in, value_out
from lighthouse.utils import rpc

ENV = "LIGHTHOUSE_DB_SOCKET"
_TABLE_INFO = re.compile(r"\s*PRAGMA\s+(?:[A-Za-z_][A-Za-z0-9_]*\.)?table_info\s*\(", re.I)
_schema_epoch = 0                       # moved on by `schema_may_change`: every kept table's columns asked again
INTERFACE, VERSION = "db", "1.0"        # db.json's
CONNECT_WAIT = 0.5                      # how long one connect is tried for
RECONNECT_WAIT = 3.0                    # how long a statement waits for the service to answer again: then DbDown
MOVE_WAIT = 30.0                       # only for writes the service explicitly refused during a cutover
OUTCOME_WAIT = 30.0                     # how long a lost write's outcome is waited for (the supervisor restarting it)
STATEMENT_WAIT = 24 * 3600.0            # a statement's answer waited for: a long one (VACUUM, a migration) runs on

_SQLITE: Dict[str, type] = {n: getattr(sqlite3, n) for n in (
    "Error", "DatabaseError", "OperationalError", "IntegrityError", "ProgrammingError", "InterfaceError", "DataError",
    "NotSupportedError", "InternalError", "Warning")}


class DbDown(sqlite3.OperationalError):
    """The database service did not answer (module doc). Over a service's rpc it goes as a refusal saying so
    (`rpc_kind`, `rpc_details`: the agent service's rpc_error) -- not the kind "unavailable", which the platform reads
    as the agent service itself stopping and asks again elsewhere (37.3a) -- and the platform says it as the
    database service's absence, a 503 with these words (http_answers.ts's `unavailable`)."""

    rpc_kind = "refused"
    rpc_details = {"unavailable": "database"}


class UpstreamDown(DbDown):
    """The local copy refused a database connection because its upstream is unavailable."""


class TransactionLost(sqlite3.OperationalError):
    """The transaction was rolled back, not by its client (module doc)."""


class _Lost(Exception):
    """The answer was lost: the statement may or may not have run."""


class _Gone(Exception):
    """The session is not there: the statement did not run."""


class _RolledBack(Exception):
    """The service rolled the transaction back (an idle one), and says why."""


# -------------------------------------------------------------------------------------------- where, and the link


def home_of(database: str) -> str:
    folder = os.path.dirname(os.path.abspath(database))
    return os.path.dirname(folder) if os.path.basename(folder) == "agents" else folder


def socket_for(database: str, home: Optional[str] = None, env: Optional[Mapping[str, str]] = None) -> str:
    env = os.environ if env is None else env
    named = (env.get(ENV) or "").strip()
    if named:
        return homes.refused_socket(named, ENV)
    return homes.db_socket(home or home_of(database))


_clients: Dict[Tuple[int, str], rpc.Client] = {}
_clients_lock = threading.Lock()


def _client(sock: str) -> rpc.Client:
    key = (os.getpid(), sock)                   # (a process forked gets its own)
    with _clients_lock:
        c = _clients.get(key)
        if c is None:
            c = _clients[key] = rpc.Client(sock, interface=INTERFACE, version=VERSION, timeout=STATEMENT_WAIT,
                                           connect_wait=CONNECT_WAIT, lazy=True, name="db-client")
        return c


def _down(sock: str, why: str) -> DbDown:
    return DbDown(f"the database service does not answer at {sock} ({why}): it is not running, or is starting "
                  f"again -- Lighthouse's supervisor starts it again by itself; try again in a moment")


def _connected(c: rpc.Client, sock: str, wait: float) -> None:
    """`c` connected: tried until `wait` seconds have passed (DbDown)."""
    end = time.monotonic() + wait
    while True:
        try:
            c.connect()
            return
        except rpc.Mismatch as exc:
            raise _down(sock, exc.message) from None
        except (rpc.Error, OSError) as exc:
            if time.monotonic() >= end:
                raise _down(sock, getattr(exc, "message", None) or str(exc) or type(exc).__name__) from None
            time.sleep(0.1)


def _call(c: rpc.Client, sock: str, op: str, args: Dict[str, Any], wait: float = RECONNECT_WAIT,
          timeout: Optional[float] = None) -> Any:
    """`op` answered: connected first (waited for, `wait` seconds); its errors as sqlite3's, or _Lost/_Gone/
    _RolledBack (module doc)."""
    move_until: Optional[float] = None
    while True:
        connect_wait = wait if move_until is None else max(0.0, move_until - time.monotonic())
        _connected(c, sock, connect_wait)
        try:
            return c.call(op, args, timeout=timeout)
        except rpc.Refused as exc:
            d = exc.details
            if d.get("server_move") is True:
                if move_until is None:
                    move_until = time.monotonic() + MOVE_WAIT
                left = move_until - time.monotonic()
                if left > 0:
                    time.sleep(min(left, 0.1))
                    continue
            if d.get("unavailable") == "database" and op == "open":
                raise UpstreamDown(exc.message) from None
            if d.get("sqlite"):
                raise _SQLITE.get(str(d["sqlite"]), sqlite3.OperationalError)(exc.message) from None
            if d.get("lost"):
                raise _Gone(exc.message) from None
            if d.get("rolled_back"):
                raise _RolledBack(exc.message) from None
            raise sqlite3.OperationalError(f"the database service refused {op}: {exc.message}") from None
        except (rpc.Lost, rpc.Unavailable) as exc:
            raise _Lost(exc.message or exc.kind) from None
        except rpc.Error as exc:
            raise sqlite3.OperationalError(f"the database service: {exc.kind}: {exc.message}") from None


def _params(p: Any) -> Any:
    if p is None:
        return None
    if isinstance(p, Mapping):
        return {str(k): value_out(v) for k, v in cast(Mapping[Any, Any], p).items()}
    if isinstance(p, (str, bytes)):
        raise sqlite3.ProgrammingError("parameters are of unsupported type")
    return [value_out(v) for v in p]


# -------------------------------------------------------------------------------------------- rows and cursors


class Row:
    """A row read by index or by its column's name (any case), as sqlite3.Row reads (`row_factory = sqlite3.Row`)."""

    __slots__ = ("_cols", "_values")

    def __init__(self, cursor: Any, values: Sequence[Any]):
        desc = getattr(cursor, "description", None) or ()
        self._cols: Tuple[str, ...] = tuple(d[0] for d in desc)
        self._values: Tuple[Any, ...] = tuple(values)

    def keys(self) -> List[str]:
        return list(self._cols)

    def __getitem__(self, key: Any) -> Any:
        if isinstance(key, (int, slice)):
            return self._values[key]
        if isinstance(key, str):
            low = key.lower()
            for i, c in enumerate(self._cols):
                if c.lower() == low:
                    return self._values[i]
        raise IndexError("No item with that key")

    def __len__(self) -> int:
        return len(self._values)

    def __iter__(self) -> Any:
        return iter(self._values)

    def __eq__(self, other: Any) -> bool:
        if isinstance(other, Row):
            return self._cols == other._cols and self._values == other._values
        return NotImplemented

    def __hash__(self) -> int:
        return hash((self._cols, self._values))

    def __repr__(self) -> str:
        return f"<Row {dict(zip(self._cols, self._values))!r}>"


class Cursor:
    """A statement's rows, read as a sqlite3 cursor's are: the first page with its answer, the rest asked for."""

    def __init__(self, connection: "Connection"):
        self.connection = connection
        self.arraysize = 1
        self.description: Optional[Tuple[Tuple[Any, ...], ...]] = None
        self.rowcount = -1
        self.lastrowid: Optional[int] = None
        self.row_factory = connection.row_factory
        self._rows: Deque[Tuple[Any, ...]] = collections.deque()
        self._cursor: Optional[int] = None
        self._sid: Optional[int] = None

    def execute(self, sql: str, parameters: Any = None) -> "Cursor":
        self.close()
        self._take(self.connection.statement_of_cursor(sql, parameters, False))
        return self

    def executemany(self, sql: str, seq_of_parameters: Iterable[Any]) -> "Cursor":
        self.close()
        self._take(self.connection.statement_of_cursor(sql, list(seq_of_parameters), True))
        return self

    def executescript(self, sql_script: str) -> "Cursor":
        self.close()
        self._take(self.connection.script_of_cursor(sql_script))
        return self

    def _take(self, r: Dict[str, Any]) -> None:
        cols = r.get("columns")
        self.description = tuple((c, None, None, None, None, None, None) for c in cols) if cols is not None else None
        self._rows = collections.deque(tuple(value_in(v) for v in row) for row in r.get("rows") or ())
        self._cursor, self._sid = r.get("cursor"), r.get("_session")
        self.rowcount = r.get("rowcount", -1) if r.get("rowcount") is not None else -1
        self.lastrowid = r.get("lastrowid")

    def _fill(self) -> None:
        if self._rows or self._cursor is None:
            return
        got = self.connection.more_of_cursor(self._sid, self._cursor)
        self._cursor = got.get("cursor")
        self._rows.extend(tuple(value_in(v) for v in row) for row in got.get("rows") or ())

    def _make(self, values: Tuple[Any, ...]) -> Any:
        factory = self.row_factory
        if factory is None:
            return values
        if factory is sqlite3.Row or factory is Row:
            return Row(self, values)
        return factory(self, values)

    def fetchone(self) -> Any:
        self._fill()
        if not self._rows:
            return None
        return self._make(self._rows.popleft())

    def fetchmany(self, size: Optional[int] = None) -> List[Any]:
        n = self.arraysize if size is None else size
        out: List[Any] = []
        while len(out) < n:
            row = self.fetchone()
            if row is None:
                break
            out.append(row)
        return out

    def fetchall(self) -> List[Any]:
        out: List[Any] = []
        while True:
            self._fill()
            if not self._rows:
                return out
            out.extend(self._make(v) for v in self._rows)
            self._rows.clear()

    def __iter__(self) -> "Cursor":
        return self

    def __next__(self) -> Any:
        row = self.fetchone()
        if row is None:
            raise StopIteration
        return row

    def close(self) -> None:
        cid, self._cursor = self._cursor, None
        self._rows.clear()
        if cid is not None and self._sid is not None:
            self.connection.forget_of_cursor(self._sid, cid)

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:  # noqa: BLE001 - (a cursor let go of as the process ends)
            pass


# -------------------------------------------------------------------------------------------- the connection


class Connection:
    """A session of the service, read and written as a sqlite3 connection is (module doc)."""

    def __init__(self, database: str, *, read_only: bool = False, timeout: float = 8.0,
                 isolation_level: Optional[str] = "", attach: Sequence[Mapping[str, Any]] = (), long: str = "",
                 home: Optional[str] = None, socket: Optional[str] = None, name: str = "", overlay: bool = False,
                 down_wait: float = RECONNECT_WAIT):
        self.database = os.path.abspath(database)
        self._down_wait = down_wait             # how long it waits for the service to answer again: then DbDown
        self.socket = socket or socket_for(self.database, home)
        self.isolation_level = isolation_level
        self.row_factory: Any = None
        self.text_factory: Any = str
        self._opts: Dict[str, Any] = {"db": self.database, "write": not read_only, "long": long,
                                      "timeout": float(timeout), "name": name,
                                      "attach": [{"db": os.path.abspath(str(a["db"])), "as": str(a["as"]),
                                                  "write": bool(a.get("write"))} for a in attach]}
        if overlay:                                     # (db 1.1's; asked only where wanted, so a 1.0 service serves
            self._opts["overlay"] = True                # every other session as before)
        self._rpc = _client(self.socket)
        self._lock = threading.RLock()
        self.session_generation = 0  # Increases even when a restarted database service reuses a session id.
        self._sid: Optional[int] = None
        self._in_tx = False
        self._txid: Optional[str] = None
        self._opened_by: Optional[str] = None
        self._changes = 0
        self._closed = False
        self._trace: Optional[Callable[[str], Any]] = None
        self._overlay = overlay
        #: `PRAGMA table_info(...)` asked again in the same transaction, answered from here: its first answer read the
        #: schema in the transaction's snapshot, which no other connection's change reaches until it ends (as SQLite's
        #: own: tested), so only this session's own statements could change it -- any but a read empties it (an
        #: overlay's write may make a copy in temp). A context read asked the same columns ~35 times, a round trip each.
        self._columns: Dict[str, Dict[str, Any]] = {}
        self._keeping = 0                       # `kept_columns` scopes open: the same kept outside a transaction too
        self._epoch = _schema_epoch
        self._open()

    # -- the session

    def _open(self) -> None:
        end = time.monotonic() + self._down_wait
        while True:
            try:
                got = _call(self._rpc, self.socket, "open", self._opts, wait=max(0.0, end - time.monotonic()))
                self._sid = int(got["session"])
                self.session_generation += 1
                return
            except (_Lost, _Gone) as exc:
                if time.monotonic() >= end:
                    raise _down(self.socket, str(exc)) from None
                time.sleep(0.05)

    def _check(self) -> None:
        if self._closed:
            raise sqlite3.ProgrammingError("Cannot operate on a closed database.")

    def _tx_over(self) -> None:
        self._in_tx, self._txid, self._opened_by = False, None, None
        if not self._keeping:
            self._columns.clear()

    @contextlib.contextmanager
    def kept_columns(self) -> Generator[None, None, None]:
        """Within it, a table's columns (`PRAGMA table_info`) asked once: as they were when first asked, as a snapshot
        has them, its own changes and `schema_may_change` having them asked again. For one unit of work that asks the
        same columns many times (a context read asked the log's events' ~35 times, a round trip each), begun after
        what it must see."""
        with self._lock:
            self._keeping += 1
        try:
            yield
        finally:
            with self._lock:
                self._keeping -= 1
                if not self._keeping and not self._in_tx:
                    self._columns.clear()

    def _outcome(self, txid: str) -> Dict[str, Any]:
        """Whether the write `txid` was committed: the service asked once it answers again (OUTCOME_WAIT)."""
        end = time.monotonic() + OUTCOME_WAIT
        while True:
            try:
                got = _call(self._rpc, self.socket, "committed", {"db": self.database, "txid": txid},
                            wait=max(0.0, end - time.monotonic()))
            except _Lost:
                if time.monotonic() >= end:
                    raise _down(self.socket, "a write's outcome could not be asked") from None
                continue
            if got.get("settling"):
                raise sqlite3.OperationalError("the database service is still settling a write whose answer was lost: "
                                               "whether it was committed is not known yet")
            return got

    def _statement(self, sql: str, params: Any, many: bool = False, script: bool = False) -> Dict[str, Any]:
        """One statement run in the session, its loss handled (module doc): the service's answer."""
        with self._lock:
            self._check()
            kw = "" if script else keyword(sql)
            was_in = self._in_tx
            txid: Optional[str] = None
            ends = False
            if not script:
                if not was_in:
                    if kw in ("BEGIN", "SAVEPOINT") or kw in DML:
                        txid = uuid.uuid4().hex
                else:
                    ends = kw in ENDS or (kw == "RELEASE" and self._opened_by is not None
                                          and savepoint_name(sql) == self._opened_by)
                    if ends:
                        txid = self._txid
            args: Dict[str, Any] = {"sql": sql, "params": _params(params) if not many else
                                    [_params(p) for p in params], "many": many, "script": script, "txid": txid}
            columns = not script and not many and not params and _TABLE_INFO.match(sql) is not None
            if self._epoch != _schema_epoch:
                self._columns.clear()
                self._epoch = _schema_epoch
            if columns and (was_in or self._keeping) and sql in self._columns and self._sid is not None:
                if self._trace is not None:
                    self._trace(sql)
                return dict(self._columns[sql], changes=self._changes, in_transaction=True, _session=self._sid)
            if not columns and not (kw in ("SELECT", "VALUES", "EXPLAIN") or kw == "PRAGMA" and "=" not in sql):
                self._columns.clear()                   # (a statement that may change the schema: asked again)
            if self._trace is not None:                 # (sqlite3's set_trace_callback: each statement as it is run,
                for each in ([params] if not many else list(params or [])):  # its values written in, as SQLite's
                    self._trace(sql if script else expanded(sql, each))      # trace has it; executemany of none
                #                                                              runs, and so tells, nothing)
            tries = 0
            while True:
                tries += 1
                try:
                    if self._sid is None:
                        if was_in:
                            raise _Gone("its session ended")
                        self._open()
                    args["session"] = self._sid
                    got = _call(self._rpc, self.socket, "run", args, wait=self._down_wait)
                    break
                except _RolledBack as exc:
                    self._tx_over()
                    raise TransactionLost(str(exc)) from None
                except (_Lost, _Gone) as exc:
                    lost = isinstance(exc, _Lost)
                    self._sid = None
                    if was_in:
                        self._tx_over()
                        if ends and txid and lost and self._outcome(txid).get("committed"):
                            return self._as_answer({"rowcount": -1, "lastrowid": None})
                        raise TransactionLost(f"the database service lost this transaction ({exc}): nothing of it "
                                              "was committed; run it again") from None
                    if lost and txid and kw in DML:
                        done = self._outcome(txid)
                        if done.get("committed"):
                            return self._as_answer({"rowcount": done.get("rowcount"),
                                                    "lastrowid": done.get("lastrowid")})
                    if tries >= 3:
                        raise _down(self.socket, f"lost {tries} times: {exc}") from None
            self._changes = int(got.get("changes") or self._changes)
            now_in = bool(got.get("in_transaction"))
            if now_in and not was_in:
                self._txid = txid
                self._opened_by = savepoint_name(sql) if kw == "SAVEPOINT" else None
            if not now_in:
                self._tx_over()
            self._in_tx = now_in
            if columns and (was_in and now_in or self._keeping) and got.get("cursor") is None:
                self._columns[sql] = got
            got["_session"] = self._sid
            return got

    def _as_answer(self, done: Dict[str, Any]) -> Dict[str, Any]:
        return {"columns": None, "rows": [], "cursor": None, "rowcount": done.get("rowcount"),
                "lastrowid": done.get("lastrowid"), "changes": self._changes, "in_transaction": False,
                "_session": self._sid}

    def statement_of_cursor(self, sql: str, params: Any, many: bool) -> Dict[str, Any]:
        with self._lock:
            if self.isolation_level is not None and not self._in_tx and keyword(sql) in LEGACY_DML \
                    and not self._overlay:              # (an overlay session's: the service's connection begins it)
                self._statement("BEGIN " + self.isolation_level, None)
            return self._statement(sql, params, many)

    def script_of_cursor(self, sql: str) -> Dict[str, Any]:
        with self._lock:
            if self._in_tx:
                self.commit()
            return self._statement(sql, None, script=True)

    def more_of_cursor(self, sid: Optional[int], cursor: int) -> Dict[str, Any]:
        with self._lock:
            if sid is None or sid != self._sid:
                raise sqlite3.OperationalError("the database service lost this cursor's rows (its session ended): "
                                               "run its statement again")
            try:
                return _call(self._rpc, self.socket, "more", {"session": sid, "cursor": cursor})
            except (_Lost, _Gone):
                self._sid = None
                self._tx_over()
                raise sqlite3.OperationalError("the database service lost this cursor's rows (its session ended): "
                                               "run its statement again") from None

    def forget_of_cursor(self, sid: int, cursor: int) -> None:
        if sid != self._sid or self._closed:
            return
        try:
            self._rpc.tell("forget", {"session": sid, "cursor": cursor})
        except Exception:  # noqa: BLE001 - let go of as it can be
            pass

    # -- sqlite3's

    def set_trace_callback(self, trace_callback: Optional[Callable[[str], Any]]) -> None:
        """sqlite3's: `trace_callback` called with each statement's SQL as this connection runs it (None: no more) --
        the statements the client sends; a trigger's are the service's, run inside the one that fired it."""
        self._trace = trace_callback

    def cursor(self) -> Cursor:
        self._check()
        return Cursor(self)

    def execute(self, sql: str, parameters: Any = None) -> Cursor:
        return self.cursor().execute(sql, parameters)

    def executemany(self, sql: str, seq_of_parameters: Iterable[Any]) -> Cursor:
        return self.cursor().executemany(sql, seq_of_parameters)

    def executescript(self, sql_script: str) -> Cursor:
        return self.cursor().executescript(sql_script)

    def commit(self) -> None:
        with self._lock:
            self._check()
            if self._in_tx:
                self._statement("COMMIT", None)

    def rollback(self) -> None:
        with self._lock:
            self._check()
            if self._in_tx:
                try:
                    self._statement("ROLLBACK", None)
                except TransactionLost:
                    pass                                # (rolled back already: what was asked)

    @property
    def in_transaction(self) -> bool:
        return self._in_tx

    @property
    def total_changes(self) -> int:
        return self._changes

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            sid, self._sid = self._sid, None
            self._tx_over()
        if sid is not None:
            try:
                self._rpc.call("close", {"session": sid}, timeout=5.0)
            except Exception:  # noqa: BLE001 - its session ends with the connection anyway
                pass

    def __enter__(self) -> "Connection":
        return self

    def __exit__(self, exc_type: Any, *_: Any) -> bool:
        if exc_type is None:
            self.commit()
        else:
            self.rollback()
        return False

    def __del__(self) -> None:
        try:
            if not self._closed and self._sid is not None:
                self._closed = True
                self._rpc.tell("close", {"session": self._sid})
        except Exception:  # noqa: BLE001 - (a connection let go of as the process ends)
            pass


def schema_may_change() -> None:
    """Another way than a session's own statements may have changed a schema (a write sent to the log service, which
    may add a column): every `kept_columns` scope's columns asked again."""
    global _schema_epoch
    _schema_epoch += 1


def kept_columns(conn: Any) -> ContextManager[None]:
    """`Connection.kept_columns` of a session; of anything else (a plain sqlite3 connection), nothing."""
    keep = getattr(conn, "kept_columns", None)
    return keep() if keep is not None else contextlib.nullcontext()


def connect(database: str, read_only: bool = False, timeout: float = 8.0, isolation_level: Optional[str] = "",
            attach: Sequence[Mapping[str, Any]] = (), long: str = "", home: Optional[str] = None,
            socket: Optional[str] = None, name: str = "", overlay: bool = False,
            down_wait: float = RECONNECT_WAIT) -> Connection:
    return Connection(database, read_only=read_only, timeout=timeout, isolation_level=isolation_level, attach=attach,
                      long=long, home=home, socket=socket, name=name, overlay=overlay, down_wait=down_wait)


# -------------------------------------------------------------------------------------------- the rest


def ping(sock: str, timeout: float = 1.0) -> bool:
    return os.path.exists(sock) and rpc.ping(sock, timeout) is not None


def wait_for(sock: str, seconds: float) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if ping(sock, 0.5):
            return True
        time.sleep(0.05)
    return False


def backup(database: str, to: str, home: Optional[str] = None) -> Dict[str, Any]:
    sock = socket_for(database, home)
    try:
        return _call(_client(sock), sock, "backup", {"db": os.path.abspath(database), "to": os.path.abspath(to)},
                     timeout=STATEMENT_WAIT)
    except (_Lost, _Gone) as exc:
        raise _down(sock, str(exc)) from None


def check(database: str, home: Optional[str] = None) -> Dict[str, Any]:
    sock = socket_for(database, home)
    try:
        return _call(_client(sock), sock, "check", {"db": os.path.abspath(database)}, timeout=STATEMENT_WAIT)
    except (_Lost, _Gone) as exc:
        raise _down(sock, str(exc)) from None


def stats(sock: str) -> Dict[str, Any]:
    try:
        return _call(_client(sock), sock, "stats", {})
    except (_Lost, _Gone) as exc:
        raise _down(sock, str(exc)) from None


class Follow:
    """A thread told each commit to `dbs` (None: every database the service has): `on_change({db, version})`; when
    the service's feed ends (it stopped, or started again) `on_lost(why)`, and it follows again once the service
    answers -- a follower reads what it keeps again then, as a version may have moved meanwhile. `close()` ends it."""

    def __init__(self, sock: str, dbs: Optional[Sequence[str]], on_change: Callable[[Dict[str, Any]], None],
                 on_lost: Optional[Callable[[str], None]] = None):
        self.sock, self.on_change, self.on_lost = sock, on_change, on_lost
        self.dbs = [os.path.abspath(d) for d in dbs] if dbs else None
        self._stop = threading.Event()
        self._feed: Any = None
        self._client = rpc.Client(sock, interface=INTERFACE, version=VERSION, timeout=None, connect_wait=CONNECT_WAIT,
                                  lazy=True, name="db-follow")
        self.thread = threading.Thread(target=self._run, name="db-follow", daemon=True)
        self.thread.start()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self._client.connect()
                self._feed = self._client.feed("follow", {"dbs": self.dbs})
                for item in self._feed:
                    if self._stop.is_set():
                        return
                    self.on_change(item)
                why = "the service ended its feed"
            except Exception as exc:  # noqa: BLE001 - followed again, whatever ended it
                why = getattr(exc, "message", None) or str(exc) or type(exc).__name__
            if self._stop.is_set():
                return
            if self.on_lost is not None:
                self.on_lost(why)
            self._stop.wait(0.2)

    def close(self) -> None:
        self._stop.set()
        feed = self._feed
        if feed is not None:
            try:
                feed.close()
            except Exception:  # noqa: BLE001
                pass
        self._client.close()


def follow(sock: str, dbs: Optional[Sequence[str]], on_change: Callable[[Dict[str, Any]], None],
           on_lost: Optional[Callable[[str], None]] = None) -> Follow:
    return Follow(sock, dbs, on_change, on_lost)
