"""Opening the context side's database: agents/context.db, every group's, with the log (log.db) attached to it as the
log's schema, its tables made where absent (schema.py's `create`) -- and this thread's connection to it, kept.

    connect(group)       a new connection (the caller closes it): the files, their folders, their tables made if absent
    connection(group)    this thread's connection, opened on first use and kept until the thread ends (`release`)
    opened(group)        this thread's connection, if `connection` has opened one
    left_open()          this thread's connections still in a transaction
    release()            this thread's connections closed: what a thread that ends does

On a copy, context uses its own writable snapshot of the local replica and uploads in the background.
On the server, `connect` opens a session of the home's database service with the log attached.

`group` names the database the context side opens for a group: one file for every group since step 21 (paths.py's
`db_path`), so every group's connection is one connection.
"""

import os
import sqlite3
import threading
from typing import List, Optional, cast

from lighthouse.core.log import schema as events_schema

from . import log_writes, schema
from .paths import db_path, log_db

#: How long a context session waits for the database service to answer again, then DbDown: it is in the log service's
#: process, so down with it -- a model call's insert then fails at once (log_writes), and so does its session, soon,
#: the call answered with an error and the harness's own messages sent (ops.py `_rewrite`), not held 3 s.
DOWN_WAIT = 1.0


def ensure_schema(conn: sqlite3.Connection) -> None:
    """Recheck the shared tables when either file's schema changes or the service reopens the session."""
    from lighthouse.core.db.client import Connection
    if not isinstance(conn, Connection) or conn.in_transaction:
        schema.create(conn)
        return
    generation = conn.session_generation
    main = conn.execute("PRAGMA main.schema_version").fetchone()[0]
    log = conn.execute("PRAGMA log.schema_version").fetchone()[0]
    versions = (generation, main, log)
    if getattr(conn, "_context_schema", None) != versions or generation != conn.session_generation:
        schema.create(conn)
        # Save the versions from before validation. Any migration or concurrent DDL forces a recheck.
        setattr(conn, "_context_schema", versions)


def connect(group: str) -> sqlite3.Connection:
    """Open the context side's database (agents/context.db: every group's), the log attached to it as the log's schema
    (events_schema.ATTACHED: its tables found by their names, as they were when the two were one file) -- read only
    where the log service writes it (no lock of it taken by this connection's transactions), else read and written
    here -- creating the files, their folders and their schema if absent. Where the log service writes the log, it
    makes the log's file first. A session of the home's database service (step 38.4)."""
    from lighthouse.core import home as homes
    from lighthouse.core.db import client
    from . import owner, owner_updates, paths
    if homes.copied(paths.home()):
        conn = owner.connect(paths.home())
        try:
            schema.create(conn)
            owner_updates.track(conn)
        except BaseException:
            conn.close()
            raise
        return conn
    path = db_path(group)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    served = log_writes.service() is not None
    if served and not os.path.exists(log_db()):
        log_writes.call("open", db=log_db(), create=True)
    conn = cast(sqlite3.Connection, client.connect(
        path, timeout=8, attach=[{"db": log_db(), "as": events_schema.ATTACHED, "write": not served}],
        name="context.db", down_wait=DOWN_WAIT))
    # WAL with synchronous=NORMAL: a commit does not wait for the disk (with
    # the rollback journal every insert, even a duplicate, paid for fsyncs).
    # A power loss can drop the last few commits, never corrupt the file. WAL
    # also lets readers run while a writer writes. The journal mode is stored
    # in the file, so it holds for every connection.
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    # Per connection: every event's type must exist.
    conn.execute("PRAGMA foreign_keys=ON")
    if not served:
        conn.execute(f"PRAGMA {events_schema.ATTACHED}.journal_mode=WAL")
        conn.execute(f"PRAGMA {events_schema.ATTACHED}.synchronous=NORMAL")
    ensure_schema(conn)
    return conn


# One open connection per database for each thread, kept until the thread ends
# (`release`). `insert` is called once per event, and the server inserts every
# event of a request on every model call, so opening a connection (and re-running
# the schema) each time would dominate its cost. Per thread, as a connection is
# used by one thread at a time: the server answers each channel's requests on a
# thread of its own, side by side (lighthouse/agents/context/ops.py's lanes).
_LOCAL = threading.local()


def connection(group: str) -> sqlite3.Connection:
    """This thread's connection to the group's database, opened on first use."""
    path = db_path(group)
    connections = getattr(_LOCAL, "connections", None)
    if connections is None:
        connections = _LOCAL.connections = {}
    conn = connections.get(path)
    if conn is None:
        conn = connections[path] = connect(group)
    else:
        from lighthouse.core import home as homes
        from . import owner, owner_scope, paths
        copied = homes.copied(paths.home())
        if copied != isinstance(conn, owner.Connection) or (copied and conn.owner_root != owner.folder(paths.home())):
            conn.close()
            conn = connections[path] = connect(group)
        elif copied:
            owner_scope.check(paths.home())
    return conn


def opened(group: str) -> Optional[sqlite3.Connection]:
    """This thread's connection to the group's database, if `connection` has opened one."""
    return (getattr(_LOCAL, "connections", None) or {}).get(db_path(group))


def left_open() -> List[sqlite3.Connection]:
    """This thread's connections (`connection`) still in a transaction: a write begun and never committed holds the
    database's write lock until it is -- every other writer waits on it, then fails (`busy_timeout`)."""
    return [c for c in (getattr(_LOCAL, "connections", None) or {}).values() if c.in_transaction]


def release() -> None:
    """Close this thread's connections (`connection`): what a thread that ends does."""
    connections, _LOCAL.connections = getattr(_LOCAL, "connections", None) or {}, {}
    for conn in connections.values():
        conn.close()
