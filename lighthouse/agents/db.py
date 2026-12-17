"""The agent layer's own database, <lighthouse home>/agents/agents.db (core's home.py), and how it opens the log -- shared
by the parts (DESIGN.md, "Step 22: the agent layer by its parts": the store's db.py until step 22.4a), each of its
tables declared by the part that owns it: `sessions` execution's (runtime/agents.py), its facts (runtime/facts.py),
the sessions' claims (runtime/claims.py), their runs' tokens' hashes (runtime/run_tokens.py) and the runs still on the
old rule (runtime/old_rule.py),
`scopes` and `merged_groups` organization's, `agent_states` and the home's index knowledge's caches, `watches` the
agent service's (OWNERS). I/O alone: it knows no part's rows. (A home's file may still hold `git_read` and
`git_found`, what git did to files as knowledge found it until step 39: read by nothing since. The application keeps its
own in a database of its own, <lighthouse home>/lighthouse.db: lighthouse/platform/src/shared/store.ts.)

Each table of agent.db is declared once, by the module that keeps it (`table`): its statements (CREATE TABLE, its
indexes), the columns added to it since, and what becomes of its rows when what they name changes -- and (step 45) a
rule in lighthouse/core/db/scope.py, what a copy by group on another machine keeps of it (none: those copies never see
it; test_db_copy_scope.py fails until it has one):

    an actor moves to another group (groups.py's `move`)   a table with `actor` (the column naming an actor: a channel,
                                                           or a session's id) has that actor's rows moved; `on_move`, a
                                                           function of the table's own, does instead what it needs
    a group is merged into another (groups.py's `merge`)   `merged`: MOVE (its rows to the other group's name), DROP
                                                           (the group is gone: so are they), STAY (left: another part
                                                           of the platform follows them), or a function of its own
    an actor is discarded (sessions.py's `discard`)        a table with `actor` loses its rows, unless `discarded` is
                                                           False (a row that stands for something outside the table)

and `tidy`, run after any of those has changed it. A move or a merge can be made `within` some packages: only the tables
their modules declared (each table knows its `owner`, the module that declared it). The agent layer moves its own, and
tells the application, which moves its own in its own database. A table that names a group (a `group_name` column) must
say what a merge does to it: there is no default, so one added later is decided, not forgotten.

Opened through the home's database service (DESIGN.md, step 38.2; lighthouse/core/db/client.py), never as a file: each
`read()` and `write()` a session there, read and written as a sqlite3 connection. The service down, a statement
raises the client's DbDown (an sqlite3.OperationalError, as a lock waited for too long does); a transaction the service
rolled back -- it restarted, or the link dropped -- raises TransactionLost, nothing of it committed: a `with
transaction(...)` block is not run again by itself (its body is the caller's), so it raises as a lock timeout does.

A table is made when it is first written to (`write`, `transaction`), not before -- some tell "never kept" by its
absence (seen.py's) -- and, once made, given the columns added since, once per database a process opens. Read with
`read()`, read-only, None while the file does not exist, and `has()`: a missing file or table is nothing kept; any
other error (the database locked past TIMEOUT seconds) is raised, never taken for nothing kept.

`gatherer(name)` opens a group's database (ag's: the home's one, or the group's own), read-only; `kept_group_db(name)`
lends one kept open between asks (step 39c: SQLite's own page cache warm, no file opened and attached each time) --
the one place a process keeps such connections. Both open the log and context.db themselves (core's query.py's
`connect`), not through the database service as agents.db is: step 38's phase 5 switches them (test_db_guard.py)."""
import importlib
import os
import random
import re
import sqlite3
import sys
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from typing import (Any, Callable, Dict, Generator, Iterable, Iterator, List, Optional, Sequence, Set, Tuple, Union,
                    cast)

from lighthouse.agents.model.agent import GroupId

from lighthouse.core import home
from lighthouse.core import home as own

TIMEOUT = 8                      # seconds a connection waits on another's lock before it raises

MOVE, DROP, STAY = "move", "drop", "stay"
GROUP_COLUMN = re.compile(r"[(,]\s*group_name\s+\w")     # a table's `group_name` column, in its CREATE TABLE
Merged = Union[str, Callable[[sqlite3.Connection, str, str], None]]


@dataclass(frozen=True)
class Table:
    name: str
    statements: Tuple[str, ...]
    added: Tuple[Tuple[str, str], ...] = ()                       # (column, its type) added since the table was first made
    on_added: Optional[Callable[[sqlite3.Connection, str], None]] = None   # after a column is added to a table from before
    actor: Optional[str] = None                                   # the column naming an actor
    merged: Optional[Merged] = None
    on_move: Optional[Callable[[sqlite3.Connection, str, str, Sequence[str]], None]] = None
    discarded: bool = True
    tidy: Optional[Callable[[sqlite3.Connection, str], None]] = None
    owner: str = ""                                               # the module that declared it (`table`'s caller)


#: The modules that declare tables (a test checks it is all of them): each imported before a move, a merge or a
#: discard, so every table is there to follow it, whatever the process has loaded so far.
OWNERS = ("lighthouse.agents.execution.runtime.agents", "lighthouse.agents.organization.merged", "lighthouse.agents.service.watches",
          "lighthouse.agents.organization.kept_scopes", "lighthouse.agents.knowledge.state.follow",
          "lighthouse.agents.execution.runtime.facts", "lighthouse.agents.execution.runtime.claims",
          "lighthouse.agents.execution.runtime.run_tokens", "lighthouse.agents.knowledge.agents.home_index",
          "lighthouse.agents.execution.runtime.old_rule", "lighthouse.agents.execution.runtime.instances",
          "lighthouse.agents.execution.runtime.shared_settings")
TABLES: Dict[str, Table] = {}
# (database file) -> (its schema's version then, the tables made and given their columns at it), in this process: a
# change to its schema since (another process's, or a table dropped and made again) has them looked at again. The file
# is told by its path, device and inode, and by a token kept in it (`PRAGMA user_version`, set once, when it is 0): a
# file deleted and made again at the same path can be given the same inode (Linux does), and a new one's schema
# version can match the old one's, but a new file's token is 0 -- it is looked at again.
_made: Dict[Tuple[Any, ...], Tuple[int, Set[str]]] = {}
_lock = threading.Lock()


def table(name: str, *statements: str, added: Iterable[Tuple[str, str]] = (),
          on_added: Optional[Callable[[sqlite3.Connection, str], None]] = None, actor: Optional[str] = None,
          merged: Optional[Merged] = None,
          on_move: Optional[Callable[[sqlite3.Connection, str, str, Sequence[str]], None]] = None,
          discarded: bool = True, tidy: Optional[Callable[[sqlite3.Connection, str], None]] = None) -> Table:
    """The table `name` declared (module doc) -> it. ValueError for one naming a group (a `group_name` column) that does
    not say what a merge does to it."""
    if not statements or name not in statements[0]:
        raise ValueError(f"{name}: its CREATE TABLE first")
    if merged is None and GROUP_COLUMN.search(statements[0]):
        raise ValueError(f"{name} names a group: say what a merge does to its rows (merged=MOVE, DROP, STAY or a function)")
    if isinstance(merged, str) and merged not in (MOVE, DROP, STAY):
        raise ValueError(f"{name}: merged is MOVE, DROP, STAY or a function")
    caller = sys._getframe(1)  # pyright: ignore[reportPrivateUsage]
    owner = str(caller.f_globals.get("__name__", ""))           # the module declaring it
    t = Table(name, tuple(statements), tuple(added), on_added, actor, merged, on_move, discarded, tidy, owner)
    TABLES[name] = t
    return t


def path(root: Optional[str] = None) -> str:
    """The database of the home this process keeps to, or of the home `root` (a command run for another home's)."""
    return own.agent_database() if root is None else own.agents_db(root)       # (step 42: in its data folder)


def exists() -> bool:
    """Whether the database is there yet (it is made at its first write)."""
    return os.path.exists(path())


def has(conn: sqlite3.Connection, name: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)).fetchone() is not None


def columns(conn: sqlite3.Connection, name: str) -> Set[str]:
    return {str(r[1]) for r in conn.execute(f"PRAGMA table_info({name})")}


def _session(root: Optional[str], read_only: bool, timeout: float) -> sqlite3.Connection:
    """A session of the home's database service on the database (step 38: lighthouse/core/db/client.py), read and
    written as a sqlite3 connection is -- autocommit, as `isolation_level=None` makes one -- so typed as one."""
    from lighthouse.core.db import client
    return cast(sqlite3.Connection, client.connect(path(root), read_only=read_only, timeout=timeout,
                                                   isolation_level=None, home=root, name="agents.db"))


def read(rows: bool = False, root: Optional[str] = None) -> Optional[sqlite3.Connection]:
    """The database, read-only (`rows`: as sqlite3.Row); None while the file does not exist."""
    if not os.path.exists(path(root)):
        return None
    conn = _session(root, True, TIMEOUT)
    if rows:
        conn.row_factory = sqlite3.Row
    return conn


@contextmanager
def reading(rows: bool = False, root: Optional[str] = None) -> Generator[Optional[sqlite3.Connection], None, None]:
    """`read()`, closed after."""
    conn = read(rows, root)
    try:
        yield conn
    finally:
        if conn is not None:
            conn.close()


def write(*tables: str, rows: bool = False, timeout: float = TIMEOUT, root: Optional[str] = None) -> sqlite3.Connection:
    """The database for a change (autocommit; `transaction` for several statements as one), `tables` made first;
    waiting `timeout` seconds at most on another's lock. `root`: another home's (`path`)."""
    os.makedirs(os.path.dirname(path(root)), exist_ok=True)
    conn = _session(root, False, timeout)
    if rows:
        conn.row_factory = sqlite3.Row
    try:
        prepare(conn, tables, root)
    except BaseException:
        conn.close()
        raise
    return conn


@contextmanager
def transaction(*tables: str, rows: bool = False, timeout: float = TIMEOUT, root: Optional[str] = None
                ) -> Generator[sqlite3.Connection, None, None]:
    """`write(*tables)` in a transaction of its own (BEGIN IMMEDIATE): committed at the end, rolled back if it
    raises."""
    conn = write(*tables, rows=rows, timeout=timeout, root=root)
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def prepare(conn: sqlite3.Connection, tables: Iterable[str], root: Optional[str] = None) -> None:
    """`tables` made on `conn` (the database, autocommit), and given the columns added since: once per database file."""
    st = os.stat(path(root))
    token = conn.execute("PRAGMA user_version").fetchone()[0]
    if not token:                                       # a file new to this store (or from before it): told apart
        token = random.randint(1, 2 ** 31 - 1)
        conn.execute(f"PRAGMA user_version = {token}")
        token = conn.execute("PRAGMA user_version").fetchone()[0]   # (another process's, if it set one first)
    key = (path(root), st.st_dev, st.st_ino, token)
    version = conn.execute("PRAGMA schema_version").fetchone()[0]
    with _lock:
        seen, done = _made.get(key, (None, set[str]()))
        done = set(done) if seen == version else set[str]()
        wanted = [TABLES[t] for t in tables if t not in done]
    if not wanted:
        return
    for t in wanted:
        if not has(conn, t.name):
            _make(conn, t)
        else:
            have = columns(conn, t.name)
            for name, kind in t.added:
                if name in have:
                    continue
                try:
                    conn.execute(f"ALTER TABLE {t.name} ADD COLUMN {name} {kind}")
                except sqlite3.OperationalError:         # another added it meanwhile
                    continue
                if t.on_added:
                    t.on_added(conn, name)
            for statement in t.statements[1:]:          # its indexes: one added since is made too
                conn.execute(statement)
        done.add(t.name)
    with _lock:
        _made[key] = (conn.execute("PRAGMA schema_version").fetchone()[0], done)


def _make(conn: sqlite3.Connection, t: Table) -> None:
    """`t` made on `conn` (autocommit), in a transaction of its own, unless another made it meanwhile: its
    statements."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        if not has(conn, t.name):
            for statement in t.statements:
                conn.execute(statement)
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise


def _within(module: str, packages: Optional[Sequence[str]]) -> bool:
    """Whether `module` is of one of `packages` (None: of any)."""
    return packages is None or any(module == p or module.startswith(p + ".") for p in packages)


def _present(conn: sqlite3.Connection, within: Optional[Sequence[str]] = None) -> Iterator[Table]:
    """The tables `conn` has, of those declared by the modules of `within` (None: every one)."""
    for owner in OWNERS:
        if _within(owner, within):
            importlib.import_module(owner)
    for t in list(TABLES.values()):
        if _within(t.owner, within) and has(conn, t.name):
            yield t


def _tidy(conn: sqlite3.Connection, changed: Iterable[Table], *groups: str) -> None:
    """Each changed table's `tidy` for `gatherers`, once every table has changed: what one table's tidy reads of another
    (tasks.py's: `tasked` and `tasks`) is then as the change left it, whatever order the tables were declared in."""
    for t in changed:
        if t.tidy:
            for g in groups:
                t.tidy(conn, g)


def move_actors(conn: sqlite3.Connection, group: GroupId, to: str, actors: Sequence[str],
                within: Optional[Sequence[str]] = None) -> None:
    """In `conn`'s transaction: the rows of `actors` (channels, and so session ids) moved from the group `gatherer` to
    `to`, in every table that keeps any -- of those the modules of the packages `within` declared (None: every
    table's) (module doc)."""
    if not actors:
        return
    marks = ", ".join("?" * len(actors))
    changed: List[Table] = []
    for t in list(_present(conn, within)):
        if t.on_move:
            t.on_move(conn, group, to, actors)
        elif t.actor:
            conn.execute(f"UPDATE {t.name} SET group_name = ? WHERE group_name = ? AND {t.actor} IN ({marks})",
                         (to, group, *actors))
        else:
            continue
        changed.append(t)
    _tidy(conn, changed, group, to)


def merge_group(conn: sqlite3.Connection, group: GroupId, to: str, within: Optional[Sequence[str]] = None) -> None:
    """In `conn`'s transaction: every table's rows of the group `gatherer`, merged into `to`, as each says -- of the
    tables the modules of the packages `within` declared (None: every one) (module doc)."""
    changed: List[Table] = []
    for t in list(_present(conn, within)):
        if t.merged == MOVE:
            conn.execute(f"UPDATE {t.name} SET group_name = ? WHERE group_name = ?", (to, group))
        elif t.merged == DROP:
            conn.execute(f"DELETE FROM {t.name} WHERE group_name = ?", (group,))
        elif callable(t.merged):
            t.merged(conn, group, to)
        else:
            continue
        changed.append(t)
    _tidy(conn, changed, to)


def discard_actor(conn: sqlite3.Connection, group: GroupId, actor: str) -> None:
    """In `conn`'s transaction: every row kept of the actor `actor` of `gatherer`, gone (module doc)."""
    changed: List[Table] = []
    for t in list(_present(conn)):
        if t.actor and t.discarded:
            conn.execute(f"DELETE FROM {t.name} WHERE group_name = ? AND {t.actor} = ?", (group, actor))
            changed.append(t)
    _tidy(conn, changed, group)


def history_files(name: str) -> Tuple[str, Optional[str]]:
    """The event log and context records in the same row namespace as the agent's writes."""
    if home.copied(home.HOME):
        from lighthouse.agents.context.store import owner
        for source in (home.log_db(home.HOME), home.context_db(home.HOME)):
            if not os.path.exists(source):
                raise FileNotFoundError(source)
        pair = owner.seed(home.HOME)
        return str(pair / "log.db"), str(pair / "context.db")
    return home.db_path(name), None


def group_db(name: str) -> Optional[sqlite3.Connection]:
    """The log, every group's events (`name`: any), read-only, the context side's database attached to it (core's query
    library's `connect`), its rows as sqlite3.Row; None while there is none."""
    from lighthouse.core.log import query
    try:
        p, context = history_files(name)
    except FileNotFoundError:
        return None
    return query.connect(p, TIMEOUT, context=context) if os.path.exists(p) else None


def harness_log(name: str) -> Optional[sqlite3.Connection]:
    """Read the event order used by a harness handoff on this machine."""
    from lighthouse.agents.context.store import owner

    root = home.lighthouse()
    if owner.active_log(root):
        return owner.readonly(owner.seed(root) / "log.db")
    return group_db(name)


#: Connections to the log kept open between asks (`kept_group_db`), by its file: each lent to one thread at a time.
_KEPT_CONNS: Dict[str, List[Tuple[sqlite3.Connection, int]]] = {}
_KEPT_CONNS_LOCK = threading.Lock()
KEPT_CONNS = 4                   # the most kept open, idle, for one file (more lent at once: closed as each is given back)


@contextmanager
def kept_group_db(name: str) -> Generator[Optional[sqlite3.Connection], None, None]:
    """`group_db`'s connection, kept open between asks (module doc): lent here, given back after -- the same
    connection's SQLite page cache warm for the next ask, no file opened and attached each time. Given back holding no
    read: a statement left open, or a transaction, would keep the log's WAL from being checkpointed past it (a read
    held open stops the WAL's checkpoints). Opened again where the file is another than it was (the log made again at
    its path: a new inode) or a read through it failed; the context side's database attached once there is one; None
    while there is no log. What reads through it reads as
    through `group_db`'s, and does not close it."""
    from lighthouse.core.log import query
    try:
        p, context = history_files(name)
        inode = os.stat(p).st_ino
    except FileNotFoundError:
        yield None
        return
    conn: Optional[sqlite3.Connection] = None
    with _KEPT_CONNS_LOCK:
        for other in [o for o in _KEPT_CONNS if o != p]:   # another home's log (one home a process): none kept
            for c, _ in _KEPT_CONNS.pop(other):
                c.close()
        idle = _KEPT_CONNS.setdefault(p, [])
        while idle and conn is None:
            c, was = idle.pop()
            if was == inode:
                conn = c
            else:
                c.close()
    if conn is None:
        conn = query.connect(p, TIMEOUT, context=context)
    else:
        query.attach_context(conn, p, context=context)            # (the context side's database, made since it was opened)
    ok = False
    try:
        yield conn
        ok = True
    finally:
        if conn.in_transaction:
            conn.rollback()
        with _KEPT_CONNS_LOCK:
            idle = _KEPT_CONNS.setdefault(p, [])
            if ok and len(idle) < KEPT_CONNS:
                idle.append((conn, inode))
                conn = None
        if conn is not None:
            conn.close()


def close_kept() -> None:
    """Every connection `kept_group_db` keeps, closed: the agent layer pointed at another home (where.py's
    `point_at`: a test's home taken away), a test home's tearDown beside the context side's `connection.release()`."""
    with _KEPT_CONNS_LOCK:
        for idle in _KEPT_CONNS.values():
            for c, _ in idle:
                c.close()
        _KEPT_CONNS.clear()
