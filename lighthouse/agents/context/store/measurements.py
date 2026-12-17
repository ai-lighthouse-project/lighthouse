"""Provider counts accepted on the owning instance. A count updates an existing read, so it can
be uploaded by (read_id, read_at) without allocating an event or translating a row number.
Only the context worker that drains the queue opens a write session on the server.
"""
import fcntl
import os
import sqlite3
import threading
from contextlib import closing
from typing import Callable, Optional, cast

from lighthouse.core import home as homes
from lighthouse.core.db import changes, client

from ..feed import changed
from . import owner

BATCH = 128


class Measurements:
    def __init__(self, home: str):
        self.home = home
        self.path = os.path.join(home, "agents", "read-measurements.db")

    def enabled(self) -> bool:
        # Continue draining this instance's writes across a server move.
        return os.path.isfile(self.path) or homes.copied(self.home)

    def _local(self) -> sqlite3.Connection:
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        conn = sqlite3.connect(self.path, timeout=8)
        try:
            if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='counts'").fetchone():
                # Two workers changing a new database to WAL together can get SQLITE_BUSY immediately.
                with open(self.path + ".init.lock", "a") as lock:
                    fcntl.flock(lock, fcntl.LOCK_EX)
                    conn.execute("PRAGMA journal_mode=WAL")
                    conn.execute("CREATE TABLE IF NOT EXISTS counts (seq INTEGER PRIMARY KEY AUTOINCREMENT, "
                                 "read_id INTEGER NOT NULL, read_at TEXT NOT NULL, tokens INTEGER NOT NULL, "
                                 "grp TEXT NOT NULL, through INTEGER, UNIQUE(read_id, read_at))")
        except BaseException:
            conn.close()
            raise
        return conn

    def _session(self, read_only: bool):
        return client.connect(homes.context_db(self.home), read_only=read_only, socket=homes.db_socket(self.home),
                              name="provider measurements", isolation_level=None, down_wait=1.0)

    def record(self, group: str, read_id: int, tokens: int) -> bool:
        """True once durable here. A read missing from the replica needs the existing authoritative lookup."""
        if not os.path.isfile(homes.context_db(self.home)):
            return False
        with closing(self._session(True)) as replica:
            try:
                row = replica.execute("SELECT read_at FROM _reads WHERE read_id=?", (read_id,)).fetchone()
            except sqlite3.OperationalError as exc:
                if "no such table: _reads" in str(exc):
                    return False
                raise
        if not row:
            return False
        with closing(self._local()) as conn, conn:
            conn.execute("INSERT OR REPLACE INTO counts(read_id, read_at, tokens, grp) VALUES (?,?,?,?)",
                         (read_id, row[0], tokens, group))
        return True

    def last_read(self, read: Callable[[], Optional[dict]]) -> Optional[dict]:
        """Hold a snapshot of outstanding counts while reading the policy's base row. An acknowledgment
        racing that read cannot remove the count between reading the base row and looking up its correction."""
        if not os.path.isfile(self.path):
            return read()
        with closing(self._local()) as conn:
            conn.execute("BEGIN")
            conn.execute("SELECT seq FROM counts LIMIT 1").fetchone()
            base = read()
            if base is not None:
                row = conn.execute("SELECT tokens FROM counts WHERE read_id=? AND read_at=?",
                                   (base["read_id"], base["read_at"])).fetchone()
                if row:
                    base["real_tokens"] = row[0]
            return base

    def send_batch(self) -> int:
        """Single sender. Hold no local transaction during the upload. A newer correction gets a new seq."""
        if not os.path.isfile(self.path):
            return 0
        with closing(self._local()) as conn:
            copied = homes.copied(self.home)
            if conn.execute("SELECT 1 FROM counts WHERE through IS NOT NULL LIMIT 1").fetchone():
                # A copy can acknowledge a commit before its mirror has caught up.
                if copied:
                    with closing(self._session(True)) as replica:
                        applied = changes.held(cast(sqlite3.Connection, replica))
                    if applied:
                        with conn:
                            # Move the overlay into the writable local snapshot before retiring it.
                            # Counts for legacy reads can arrive before that snapshot is initialized.
                            conn.execute("BEGIN IMMEDIATE")
                            acknowledged = conn.execute("SELECT tokens,read_id,read_at FROM counts WHERE through<=?",
                                                        (applied["seq"],)).fetchall()
                            owner.apply_measurements(self.home, acknowledged)
                            conn.execute("DELETE FROM counts WHERE through <= ?", (applied["seq"],))
                else:
                    with conn:
                        conn.execute("DELETE FROM counts WHERE through IS NOT NULL")
            rows = conn.execute("SELECT seq, read_id, read_at, tokens, grp FROM counts "
                                "WHERE through IS NULL ORDER BY seq LIMIT ?", (BATCH,)).fetchall()
            if not rows:
                return 0
            # The service commits this single executemany before answering. Looking up the
            # watermark afterwards keeps the write lock off the network between statements.
            with closing(self._session(False)) as server:
                server.executemany("UPDATE _reads SET real_tokens=? WHERE read_id=? AND read_at=? "
                                   "AND real_tokens IS NOT ?", [(n, r, at, n) for _, r, at, n, _ in rows])
                through = changes.position(cast(sqlite3.Connection, server), log=False)["seq"] if copied else None
            keys = [(seq,) for seq, *_ in rows]
            with conn:
                if through is None:
                    conn.executemany("DELETE FROM counts WHERE seq=?", keys)
                else:
                    conn.executemany("UPDATE counts SET through=? WHERE seq=?", [(through, seq) for seq, in keys])
        for _, read_id, _, _, group in rows:
            changed(group, "counts", row=read_id, home=self.home)
        return len(rows)

    def run(self, stopping: threading.Event, warn: Callable[[str], None]) -> None:
        """Resume on worker startup, even when no harness submits another count."""
        previous_error = ""
        while not stopping.is_set():
            try:
                sent = self.send_batch()
                previous_error = ""
                if sent == BATCH:
                    continue
            except (OSError, sqlite3.Error) as exc:
                if str(exc) != previous_error:
                    warn(f"provider measurements still queued: {exc}")
                    previous_error = str(exc)
            stopping.wait(1.0)
