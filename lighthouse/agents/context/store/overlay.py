"""A group's database read in place, its writes kept apart: what a read that must change nothing reads through
(the manager's `context_only`, for a harness's side call).

    Overlay(path, log)  a session of the database service on the file, read only, the log (`log`: log.db) attached to
                        it read only as the context side's own connection has it, as the sqlite3 connection a policy
                        is given: a statement that writes a table of the file writes a copy of that table instead,
                        made in the session's own temp schema at the first such write (the table's rows, indexes and
                        triggers) and read from then on in its place -- SQLite looks a name up in temp first. The
                        copies go with the session: close() throws them away. Nothing of the file is written.

Since step 38.4 the copies are made by the database service, where the session's connection is (an authorizer is a
callback of the connection: lighthouse/core/db/overlay.py, a session opened `overlay`). Which tables a statement writes,
SQLite says as it prepares it, the triggers it would fire included: a write to the file's is refused there, the tables
it names are copied, and the statement runs again. A read that writes nothing copies nothing, and costs what it reads
-- where a copy of the whole file cost as much memory as the file and seconds of the session's lane (30 s on a home of
3.6 GB). The file is read as the manager's own connection reads it, statement by statement, as other connections
write it.

The log's tables are never written by a side call: a policy writes events through no call of its interface (it
inserts none; its store makes items, logs reads, keeps its own tables), so what a side call writes is the context
side's alone, copied. A write to the log (none is made) is refused, not copied: its tables are the log service's, and
a copy of `events` would be the whole log (DESIGN.md, "Steps 16-21", 8).
"""

import sqlite3
from typing import Any, Optional, cast


class Overlay:
    def __init__(self, path: str, log: Optional[str] = None, timeout: float = 8.0):
        from lighthouse.core.db import client
        from lighthouse.core import home as homes
        from . import owner, paths
        if homes.copied(paths.home()) and path == paths.context_db():
            self.conn = cast(sqlite3.Connection, owner.ReadOverlay(owner.seed(paths.home())))
            return
        attach = [{"db": log, "as": "log"}] if log is not None else []
        self.conn = cast(sqlite3.Connection, client.connect(path, read_only=True, timeout=timeout, attach=attach,
                                                            overlay=True, name="context overlay"))

    def has_copy(self, table: str) -> bool:
        return self.conn.execute("SELECT 1 FROM temp.sqlite_master WHERE type = 'table' AND name = ?",
                                 (table,)).fetchone() is not None

    # the sqlite3 connection's own methods, as a policy and the store's operations use them
    def execute(self, sql: str, parameters: Any = ()) -> Any:
        return self.conn.execute(sql, parameters)

    def executemany(self, sql: str, parameters: Any) -> Any:
        return self.conn.executemany(sql, list(parameters))

    def __getattr__(self, name: str) -> Any:
        return getattr(self.conn, name)

    def __enter__(self) -> "Overlay":
        self.conn.__enter__()
        return self

    def __exit__(self, *exc: Any) -> Any:
        return self.conn.__exit__(*exc)

    def close(self) -> None:
        self.conn.close()
