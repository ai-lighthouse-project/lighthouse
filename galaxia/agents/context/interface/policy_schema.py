"""Persisted schema shared by the built-in context policy and owner replication."""

import sqlite3


SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    channel_key    TEXT    NOT NULL,
    task_index     INTEGER NOT NULL,
    name           TEXT    NOT NULL,
    description    TEXT,
    first_row      INTEGER NOT NULL,
    last_row       INTEGER NOT NULL,
    tokens         INTEGER,
    retention_json TEXT,
    PRIMARY KEY (channel_key, task_index)
);

-- A user message with its boilerplate removed -- the wrapper a harness or template puts
-- around every request: a notice repeated on each message, a standard instruction on how
-- or where to deliver the answer -- the request's words kept exactly. Written by the
-- summarize call when the message's task finished; what the sections show of it.
-- row_id is the original message's `events` row: the [id N] the context names it by.
CREATE TABLE IF NOT EXISTS cleaned_messages (
    row_id      INTEGER PRIMARY KEY,
    text        TEXT    NOT NULL,
    build_id    INTEGER                  -- the build whose summary wrote it
);

CREATE TABLE IF NOT EXISTS _builds (
    build_id          INTEGER PRIMARY KEY,
    channel_key       TEXT NOT NULL,
    status            TEXT NOT NULL,     -- running / ready / failed / nothing
    started_at        REAL NOT NULL,
    finished_at       REAL,
    through_row       INTEGER,           -- the last row the build saw
    open_from_row     INTEGER,           -- where the running (open) task starts
    ranking_json      TEXT,              -- earlier tasks, most relevant first: [[channel_key, task_index], ...]
    parallel_mark     INTEGER,           -- other channels' rows up to here were seen
    error             TEXT,
    reason            TEXT               -- why it was started: limit / boundary / request / direct /
                                         -- compaction / join / asked / regrouped
);
CREATE INDEX IF NOT EXISTS _builds_channel ON _builds (channel_key, build_id);

-- The boundary check's verdict on a user message: does it start a new task?
-- A row is claimed (new_task NULL) when the check is spawned, so it is asked
-- once; the worker fills it in.
CREATE TABLE IF NOT EXISTS _boundaries (
    row_id      INTEGER PRIMARY KEY,     -- the user message (an events row)
    channel_key TEXT NOT NULL,
    asked_at    REAL NOT NULL,
    decided_at  REAL,
    new_task    INTEGER,                 -- 1 / 0; NULL = not decided yet
    why         TEXT
);
"""


def create(conn: sqlite3.Connection) -> None:
    """Create every table that is absent, and add the columns a database made by
    an older version lacks. Idempotent."""
    conn.executescript(SCHEMA)
    if "reason" not in {row[1] for row in conn.execute("PRAGMA table_info(_builds)")}:
        with conn:
            conn.execute("ALTER TABLE _builds ADD COLUMN reason TEXT")     # older builds: NULL
