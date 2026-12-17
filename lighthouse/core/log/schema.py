"""The log's read schema, declared and versioned (DESIGN.md, "Steps 16-21", 3.2): what every reader of the events may
count on, and the events side's tables as the log service makes and upgrades them. Standard library only.

    VERSION              the read schema's version: a change to a table's columns or to a rule below moves it on
    TABLES               {table: its columns, in order}: events, event_types, event_type_properties, _withdrawn
    PREFIX, column(n)    the p_<name> rule: each declared property a column of its own, `p_<name>`, NULL = unset
    MUTABLE              {table: the columns that can change once a row is stored}: events' tokens and counted alone
    RULES                the rules, in words: properties, identity, kept, what can change
    KEPT, kept(alias)    the kept rule as SQL: a condition on an events row leaving out the withdrawn
    describe()           all of it as data (JSON): what a reader in another language reads it from
    check(conn)          what of the declared schema a file lacks: [] for a file as declared

    create(conn)         the events side's tables made where absent, and an older file's upgraded (the columns added
                         since); within a transaction holding the write lock, or one of its own
    property_names(conn) the properties the file has columns for, in the order they were added
    identifying_names(conn)  those of them some type declares `identifies`: an event's identity, with its id
    events_index(conn)   the unique index that is the identity rule, (re)made where it differs (OutdatedDatabase where
                         the events stored break it) -- and the conversations' indexes over the same properties
                         (`conversation_index_sql`, `conversation_type_index_sql`)

The context side's tables of the same file (until step 21's split: the read log, made items, preambles, the policy's
own) are ag's (lighthouse/agents/context/store/schema.py), which makes them beside these.
"""

import json
import re
import sqlite3
from typing import Dict, List, Tuple

VERSION = 1

PREFIX = "p_"

TABLES: Dict[str, Tuple[str, ...]] = {
    "events": ("row_id", "inserted_at", "event_id", "event_type_id", "payload_json", "tokens", "text", "counted"),
    "event_types": ("event_type_id", "name", "created_at"),
    "event_type_properties": ("event_type_id", "name", "required", "identifies"),
    "_withdrawn": ("row_id", "withdrawn_at", "read_id"),
}

#: The columns of a stored row that can change: the provider's count set after the fact (`record_counts`). Nothing else
#: of a row ever does, and no row is deleted -- but `_withdrawn`'s, which go as an event withdrawn is sent again.
MUTABLE: Dict[str, Tuple[str, ...]] = {"events": ("tokens", "counted"), "_withdrawn": ("row_id",)}

RULES: Dict[str, str] = {
    "properties": "each property a type declares is a column of events, p_<name> (PREFIX), NULL where an event does not "
                  "carry it; every type's properties share the columns (one per name). Their order is the order added",
    "identity": "an event is its event_id with the properties some type declares `identifies` (identifying_names): "
                "one stored with the same id and the same values of those (NULL and '' the same) is the same event, a "
                "re-send, and is not stored again (the unique index events_id); an event with no id is always its own",
    "kept": "a row in _withdrawn is an event the harness took back: left out of every read of the conversation (KEPT), "
            "until it is sent again (its _withdrawn row then deleted)",
    "mutable": "tokens and counted can change after a row is stored (the provider's count, counted = 1); nothing else "
               "of a row does, and rows are never deleted: row_id is the order stored, and never reused",
    "tokens": "the writer's count of the event (a tokenizer's of its text, else of its payload's JSON), or, where the "
              "writer gave none (an app's record), a rough one: its characters over 4",
}

#: Until step 21 splits the file, the other tables of it that carry a column per property (the context side's: the
#: made items and the read log): each property declared gets its column in each of them that the file has, in the
#: same transaction as its events' column -- whoever declares it (store.py's `declare`).
SHARED_PROPERTY_TABLES = ("_made_items", "_reads")

#: The kept rule (RULES["kept"]) as a condition on `e`, an events row: ` AND NOT EXISTS (...)`.
KEPT = " AND NOT EXISTS (SELECT 1 FROM _withdrawn w WHERE w.row_id = e.row_id)"


def kept(alias: str = "e") -> str:
    """The kept rule as a condition on the events row `alias`, beginning with AND."""
    return KEPT if alias == "e" else f" AND NOT EXISTS (SELECT 1 FROM _withdrawn w WHERE w.row_id = {alias}.row_id)"


def column(name: str) -> str:
    """The column of the property `name`: p_<name>."""
    return PREFIX + name


def describe() -> dict:
    """The read schema as data: its version, its tables' columns, the property rule, what can change, the rules."""
    return {"version": VERSION, "tables": {t: list(c) for t, c in TABLES.items()}, "property_prefix": PREFIX,
            "mutable": {t: list(c) for t, c in MUTABLE.items()}, "rules": dict(RULES)}


def check(conn: sqlite3.Connection) -> List[str]:
    """What of the declared schema the file lacks, in words: [] for a file as declared."""
    out = []
    for table, columns in TABLES.items():
        have = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        if not have:
            out.append(f"no table {table}")
            continue
        out += [f"{table} has no column {c}" for c in columns if c not in have]
    return out


SCHEMA = """
CREATE TABLE IF NOT EXISTS event_types (
    event_type_id INTEGER PRIMARY KEY,
    name        TEXT    NOT NULL UNIQUE,  -- what identifies the type (e.g. user_message)
    created_at  TEXT    NOT NULL    -- UTC time the type was defined
);

CREATE TABLE IF NOT EXISTS events (
    row_id      INTEGER PRIMARY KEY,  -- insertion order; what `read` sorts by. Not
                                      -- AUTOINCREMENT: that spends an id (and a
                                      -- write) on every duplicate DO NOTHING
                                      -- skips. Rows are never deleted, so ids
                                      -- are never reused either way.
    inserted_at TEXT    NOT NULL,   -- UTC time the event was first stored
    event_id    TEXT,               -- the caller's id for the event: what makes a
                                    -- re-sent event a duplicate. NULL = the caller
                                    -- gave none; the row is then its own event,
                                    -- known by row_id, and never a duplicate.
    event_type_id INTEGER NOT NULL REFERENCES event_types (event_type_id),
    payload_json TEXT   NOT NULL,   -- the payload, as given
    tokens      INTEGER NOT NULL,   -- the caller's count if it gave one, else the
                                    -- tokenizer's count of `text` (of payload_json
                                    -- without one), taken at insert
    text        TEXT,               -- the event's readable text, as the caller gave it:
                                    -- what a policy shows and counts of it. NULL: none
    counted     INTEGER             -- 1: `tokens` is the model's provider's count, set after
                                    -- insert (`record_counts`); NULL: the caller's or the tokenizer's
                                    -- given; its payload as JSON stands in
                                    -- (then a p_<name> column per property: add_properties)
);
CREATE INDEX IF NOT EXISTS events_type ON events (event_type_id);

-- The properties each type declares: what its events may carry.
CREATE TABLE IF NOT EXISTS event_type_properties (
    event_type_id INTEGER NOT NULL REFERENCES event_types (event_type_id),
    name        TEXT    NOT NULL,   -- the property; its column is p_<name>
    required    INTEGER NOT NULL,   -- 1: an event of the type must carry it
    identifies  INTEGER NOT NULL DEFAULT 0,   -- 1: part of an event's identity, with its id
    PRIMARY KEY (event_type_id, name)
);

-- The events the harness took back: stored for a model call it hung up on before the answer came (the
-- user stopped it), and not in what it sent after -- Claude Code puts the user's message back in its input
-- box. Kept, but in no read (`rows`) and not where a request picks up its history (`latest`). An event
-- sent again is stored again as itself: its row is no longer withdrawn (`insert`).
CREATE TABLE IF NOT EXISTS _withdrawn (
    row_id       INTEGER PRIMARY KEY,  -- the event (an events row)
    withdrawn_at TEXT    NOT NULL,     -- when (UTC, ISO)
    read_id      INTEGER               -- the read of the call it came with; NULL = not known
);
"""


class OutdatedDatabase(RuntimeError):
    """The file was written by an earlier schema: it has an `items` table and no `events`, or it holds one event twice
    by the identity its types now declare. It is not migrated; delete it, or load the gatherer again."""


#: The name the log is attached under to a connection of another database's (the context side's, agents/context.db:
#: lighthouse/agents/context/store/schema.py), whose unqualified names then find its tables -- but what is made: the
#: events side's tables and indexes are made in it by name (`where`).
ATTACHED = "log"


def where(conn: sqlite3.Connection) -> str:
    """The schema of `conn` the log's tables are in: ATTACHED where the log is attached to it, else its main one."""
    return ATTACHED if any(row[1] == ATTACHED for row in conn.execute("PRAGMA database_list")) else "main"


def _file(conn: sqlite3.Connection) -> str:
    w = where(conn)
    return next((row[2] for row in conn.execute("PRAGMA database_list") if row[1] == w), "?")


def _in(w: str, statement: str) -> str:
    """A CREATE statement of SCHEMA made in schema `w` (its object named `w.name`)."""
    if w == "main":
        return statement
    return re.sub(r"^(CREATE (?:UNIQUE )?(?:TABLE|INDEX) (?:IF NOT EXISTS )?)", rf"\g<1>{w}.", statement.lstrip(),
                  flags=re.M)


def add_column(conn: sqlite3.Connection, table: str, definition: str) -> None:
    """`ALTER TABLE table ADD COLUMN definition`, unless another connection has just added it."""
    try:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {definition}")
    except sqlite3.OperationalError as exc:
        if "duplicate column name" not in str(exc):
            raise


def statements(script: str) -> List[str]:
    """The statements of an SQL script, each whole (a `;` in a comment is no end)."""
    out, part = [], ""
    for line in script.splitlines(keepends=True):
        part += line
        if sqlite3.complete_statement(part):
            out.append(part.strip())
            part = ""
    return [s for s in out if s]


def create(conn: sqlite3.Connection) -> None:
    """The events side's tables made where absent, an older file's upgraded (its columns added since), and the identity's
    index and the conversations' two made where the file lacks one (`events_index`: on a file from before one of the
    conversations' indexes, built once -- it reads every event, under the write lock: the log service's first commit
    after it starts, the writes queued meanwhile; 22 s on a log of 5.5 GB for the one by type). Idempotent.

    Raises:
        OutdatedDatabase: the file predates the events table.
    """
    w = where(conn)
    names = {n for (n,) in conn.execute(f"SELECT name FROM {w}.sqlite_master WHERE type = 'table'")}
    if "items" in names and "events" not in names:
        raise OutdatedDatabase(f"{_file(conn)}: written before the events table (it has `items`); "
                               "delete it or load the gatherer again")
    if not {"events", "event_types", "event_type_properties", "_withdrawn"} <= names:
        for statement in statements(SCHEMA):        # (not executescript: it commits whatever transaction is open)
            conn.execute(_in(w, statement))
    have = {c[1] for c in conn.execute("PRAGMA table_info(events)")}
    if "text" not in have:
        add_column(conn, "events", "text TEXT")                       # a file from before events had text
    if "counted" not in have:
        add_column(conn, "events", "counted INTEGER")                 # ... from before counts were set
    if "identifies" not in {c[1] for c in conn.execute("PRAGMA table_info(event_type_properties)")}:
        add_column(conn, "event_type_properties", "identifies INTEGER NOT NULL DEFAULT 0")
    made = {n for (n,) in conn.execute(f"SELECT name FROM {w}.sqlite_master WHERE type = 'index' AND name IN (?, ?, ?)",
                                       EVENTS_INDEXES)}
    if len(made) < len(EVENTS_INDEXES):
        events_index(conn)                          # (checked again there, under the write lock)


def property_names(conn: sqlite3.Connection) -> List[str]:
    """The properties the file has columns for, in the order they were added."""
    return [c[len(PREFIX):] for c in (r[1] for r in conn.execute("PRAGMA table_info(events)")) if c.startswith(PREFIX)]


def identifying_names(conn: sqlite3.Connection) -> List[str]:
    """The properties that are part of an event's identity -- those a type declares `identifies` -- in the order they
    were added."""
    marked = {n for (n,) in conn.execute("SELECT DISTINCT name FROM event_type_properties WHERE identifies = 1")}
    return [n for n in property_names(conn) if n in marked]


def events_index_sql(conn: sqlite3.Connection) -> str:
    """The identity's unique index as the file's types declare it now."""
    keys = "".join(f"ifnull({column(n)}, ''), " for n in identifying_names(conn))
    return f"CREATE UNIQUE INDEX events_id ON events ({keys}event_id)"


#: The conversations' index (`conversation_index_sql`).
CONVERSATION_INDEX = "events_conversation"


def conversation_index_sql(conn: sqlite3.Connection) -> str:
    """The conversations' index as the file's types declare them now: each conversation's events -- its identifying
    properties' values, ifnull'd as `events_id` has them -- in the order stored, each with its type; of the events with
    an id alone (the rest are no conversation's history). Where a conversation's newest events of some types are found
    (the context side's `latest`: every model call's), and its events from a row on, reading those and no more -- by
    `events_id`, ordered by event id, SQLite read every event of the conversation and sorted them. row_id is named so
    that the type follows it: read from the index, an event of another type is passed over without its row."""
    keys = "".join(f"ifnull({column(n)}, ''), " for n in identifying_names(conn))
    return f"CREATE INDEX {CONVERSATION_INDEX} ON events ({keys}row_id, event_type_id) WHERE event_id IS NOT NULL"


#: The conversations' index by type (`conversation_type_index_sql`).
CONVERSATION_TYPE_INDEX = "events_conversation_type"


def conversation_type_index_sql(conn: sqlite3.Connection) -> str:
    """Each conversation's events by type, each type's in the order stored: its identifying properties' values, ifnull'd
    as `events_id` has them, then the type, then the row -- of every event, with an id or not (a record has none). Where
    a conversation's newest events of one type are found, or its events of a type between two rows, reading those and no
    more: by `events_type` SQLite read every conversation's events of the type, and by `events_id` every event of the
    conversation (DESIGN.md, step 39)."""
    keys = "".join(f"ifnull({column(n)}, ''), " for n in identifying_names(conn))
    return f"CREATE INDEX {CONVERSATION_TYPE_INDEX} ON events ({keys}event_type_id, row_id)"


#: The indexes `events_index` makes, by name: what `create` looks for.
EVENTS_INDEXES = ("events_id", CONVERSATION_INDEX, CONVERSATION_TYPE_INDEX)


def events_index(conn: sqlite3.Connection) -> None:
    """(Re)make the unique index on events that is the identity rule -- one row per event id per combination of
    identifying properties (`identifying_names`) -- where it differs. ifnull() because SQLite treats NULLs as distinct in
    a unique index, which would let events with a property unset duplicate. event_id is left bare for exactly that
    reason: rows without an id never collide, so each is stored. The conversations' index, over the same properties
    (`conversation_index_sql`), likewise.

    Its check and its making are one step under the database's write lock: within the caller's transaction (a writer's,
    begun IMMEDIATE), else in one of its own -- where two connections make a new file's index at once (ag on its own and
    a writer of the platform's, each its connection), the second finds the first's, as declared, and leaves it. Made on
    a file with events, an index reads every one of them: writes wait that long (a few seconds a GB of events).

    Raises:
        OutdatedDatabase: the events already stored hold one event twice by the new identity (a file from before
            properties were identifying).
    """
    if conn.in_transaction:
        _events_index(conn)
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        _events_index(conn)
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def _events_index(conn: sqlite3.Connection) -> None:
    """`events_index`, within a transaction that holds the write lock."""
    w = where(conn)
    for name, sql in (("events_id", events_index_sql(conn)), (CONVERSATION_INDEX, conversation_index_sql(conn)),
                      (CONVERSATION_TYPE_INDEX, conversation_type_index_sql(conn))):
        found = conn.execute(f"SELECT sql FROM {w}.sqlite_master WHERE type = 'index' AND name = ?", (name,)).fetchone()
        if found is not None and found[0] == sql:
            continue
        conn.execute(f"DROP INDEX IF EXISTS {w}.{name}")
        try:
            conn.execute(_in(w, sql))
        except sqlite3.IntegrityError as exc:
            raise OutdatedDatabase(f"{_file(conn)}: holds the same event more than once by its identifying properties "
                                   f"(written before they were declared); delete the gatherer") from exc


if __name__ == "__main__":                       # the read schema, as data
    print(json.dumps(describe(), indent=1))
