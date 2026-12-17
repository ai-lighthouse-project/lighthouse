"""A session's writes kept apart (step 38.4: the context side's overlay, lighthouse/agents/context/store/overlay.py, as the
database service runs it -- an authorizer is a callback of the connection, so it lives where the connection does):
the database read in place, read only, and a statement that writes one of its tables writes a copy of that table
instead, made in the session's own temp schema at the first such write (`copy`: the table's rows, indexes and
triggers) and read from then on in its place -- SQLite looks a name up in temp first. The copies go with the session.
Nothing of the file is written. Standard library only.

    Writes(conn)              the overlay set on a connection: temp in memory, its authorizer (the file's writes refused,
                              the tables they name noted)
    writes.again(run, *args)  `run(*args)` with the tables it writes copied first: run, refused, copied, run again
    writes.has_copy(table), writes.copy(table)

Which tables a statement writes, SQLite says as it prepares it (`set_authorizer`), the triggers it would fire
included. A read that writes nothing copies nothing, and costs what it reads. An attached database's tables (the log)
are never copied: a write to one is refused by SQLite itself (attached read only) -- its tables are the log
service's, and a copy of `events` would be the whole log."""

import sqlite3
from typing import Any, Callable, List

#: What an authorizer is asked for a statement that writes a table's rows: the table its first argument.
WRITES = (sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE)
TEMP = "temp"
MAIN = "main"


def _quoted(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


class Writes:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        conn.execute("PRAGMA temp_store = MEMORY")                  # the copies in memory, never in a file
        self.wanted: List[str] = []                                  # the file's tables a statement would write
        conn.set_authorizer(self._authorize)

    def _authorize(self, action: int, table: Any, column: Any, db: Any, trigger: Any) -> int:
        if action == sqlite3.SQLITE_ATTACH:
            return sqlite3.SQLITE_DENY
        if action in WRITES and db == MAIN:
            self.wanted.append(str(table))
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    def again(self, run: Callable[..., Any], *args: Any) -> Any:
        """`run(*args)` -- one statement, or one for many rows -- with the tables it writes copied first: run,
        refused, the copies made, run again."""
        while True:
            self.wanted = []
            try:
                return run(*args)
            except sqlite3.DatabaseError:
                wanted = [t for t in dict.fromkeys(self.wanted) if not self.has_copy(t)]
                if not wanted:                   # refused for another reason, or by a table that cannot be copied
                    raise
                for table in wanted:
                    self.copy(table)

    def has_copy(self, table: str) -> bool:
        return self.conn.execute("SELECT 1 FROM temp.sqlite_master WHERE type = 'table' AND name = ?",
                                 (table,)).fetchone() is not None

    def copy(self, table: str) -> None:
        """A copy of the file's `table` in the temp schema, where its name finds it first: its definition, its rows,
        then its indexes and triggers. At once, or not at all: within a transaction rolled back after, it goes too
        (`has_copy`, then, says to make it again).

        Raises:
            sqlite3.OperationalError: the file has no such table (a view: never written here).
        """
        found = self.conn.execute("SELECT sql FROM main.sqlite_master WHERE type = 'table' AND name = ?",
                                  (table,)).fetchone()
        if found is None or not (found[0] or "").startswith("CREATE TABLE"):
            raise sqlite3.OperationalError(f"{table}: no table of the database to copy; not written")
        rest = [sql if kind == "index" else sql.replace("CREATE TRIGGER", "CREATE TEMP TRIGGER", 1)
                for kind, sql in self.conn.execute("SELECT type, sql FROM main.sqlite_master WHERE tbl_name = ? AND "
                                                   "type IN ('index', 'trigger') AND sql IS NOT NULL ORDER BY type",
                                                   (table,))]
        self.conn.execute("SAVEPOINT overlay_copy")
        try:
            self.conn.execute(found[0].replace("CREATE TABLE", "CREATE TEMP TABLE", 1))
            self.conn.execute(f"INSERT INTO temp.{_quoted(table)} SELECT * FROM main.{_quoted(table)}")
            for sql in rest:                         # an index on the copy is made in the temp schema, with it
                self.conn.execute(sql)
        except BaseException:
            self.conn.execute("ROLLBACK TO overlay_copy")
            self.conn.execute("RELEASE overlay_copy")
            raise
        self.conn.execute("RELEASE overlay_copy")
