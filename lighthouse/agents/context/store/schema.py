"""The context side's tables -- what every policy shares -- made in its database (agents/context.db: every group's,
the log attached to it; connection.py opens it), and kept as the log's properties grow. (Step 45) A table added here
needs a rule in lighthouse/core/db/scope.py: what a copy by group on another machine keeps of it -- none, and those copies
never see it (test_db_copy_scope.py fails until it has one).

    event_types, event_type_properties, events, _withdrawn
                         the log's (lighthouse/core/log/schema.py), read here attached: every event type, the properties
                         each declares, every event stored, the events the harness took back
    _made_items          items a policy MADE (e.g. condensation messages), exactly as sent, each once; never read back
                         as history
    _reads, _contexts, _stays, _read_items
                         the read log: each read (what responded to which event, its sizes, its preamble, its process),
                         the contexts reads share (`_contexts`: the reads with the same properties), and what each read
                         returned, in order, kept as STAYS: `_stays` keeps each item's run through its context's reads,
                         so a read that extends the one before adds rows only for what it adds; `_read_items` is a view
                         of them, a read's items in order. (A file from before kept `_read_items` a table, one row per
                         item of every read: it is moved to stays once, as it is opened -- `to_stays`)
    _preambles           what harnesses sent besides their messages (system prompts, tool definitions), each text once;
                         a read names its own
    _polls               a context source's marks, one per source and conversation (lighthouse/agents/context/sources/
                         marks.py, which adds its columns), named for the pollers that came before the sources
    _group_policies      each group's policy -- the one its first read was made by (reads.py's `record_read`) -- which
                         the group keeps (building.py's `locked_policy`); made once, filled in a file from before it
                         from each group's own latest read (`group_policies`)
    _migrated            which one-time copies were made in the file: none is made any more (an older file keeps its)

    create(conn)         every table that is absent made, and the read log's index, trigger and view as the file's
                         properties have them -- the events side's by the log service where this process writes through
                         one (log_writes.py)
    follow(conn)         the properties declared in the log since, followed in the context side's own tables
    writing(conn)        a transaction holding the write lock from its start
    add_properties(conn, names)   properties declared without a type (the identity's index and the read log's again)

A leading underscore marks a table internal to the manager, which the agent has no reason to know about; the others
(`event_types`, `events`) it may be pointed at. What is done with these tables is events.py's (the log's events, as the
context side reads and writes them), properties.py's (event types and properties), reads.py's (the read log, made
items, preambles, sizes). (The sessions' claims, `_open` until step 22.5b, are execution's, in agents.db: a file of
before keeps its table, read by nothing.)

A policy that keeps state of its own creates its own tables in its `init`, which the manager calls after `create`; none
of them are here.

Event types are not enumerated here or anywhere else in the package: they are the rows a caller puts in `event_types`,
at init or later, and every event points at one of them. Nor are their PROPERTIES: `events`, `_made_items` and `_reads`
get a column for each property a registered type declares (`p_<name>`, NULL = unset), and the unique index on events
covers the identifying ones (`identifying_names`: those a type declares `identifies`), so an event id is one event per
combination of them; the other properties only describe it, and keep the values it was first stored with.
"""

import json
import sqlite3
from contextlib import contextmanager
from typing import Any, Dict, List, Optional, Tuple, cast

from lighthouse.agents.context.interface import property_column
from lighthouse.agents.context.interface.event_types import GROUP
from lighthouse.core.log import schema as events_schema
from lighthouse.core.log import store as events_store
from lighthouse.core.log.schema import OutdatedDatabase  # noqa: F401 - the store's, raised here too

from . import log_writes

SCHEMA = """
-- Items the manager MADE rather than received: a condensation of earlier
-- history, sent to the model as a message. Stored exactly as sent, each once:
-- an item made again with the same name, source and text is the one stored
-- (`sha`), whatever read it is for. Never part of `events`, so never read back
-- as history.
CREATE TABLE IF NOT EXISTS _made_items (
    made_id     INTEGER PRIMARY KEY,
    created_at  TEXT    NOT NULL,   -- (and the properties of the read it was made for)
    name        TEXT,               -- what it is, in the manager's terms
    source      TEXT,               -- what made it, in the manager's terms (e.g. a build)
    item_json   TEXT    NOT NULL,   -- the item, exactly as returned by read
    tokens      INTEGER,            -- its size, by the manager's tokenizer (or, `counted`, the provider's)
    counted     INTEGER,            -- 1: `tokens` is the provider's count (`record_counts`)
    sha         TEXT                -- of its name, source and text (`made_sha`): what makes it the same item;
                                    -- NULL: made before items were kept once
);

-- One row per read: what the manager returned as the context, when, and in
-- response to which event.
CREATE TABLE IF NOT EXISTS _reads (
    read_id     INTEGER PRIMARY KEY,
    read_at     TEXT    NOT NULL,   -- (and the read's properties)
    row_id      INTEGER,            -- the event (an events row) the read responded to
    manager     TEXT,               -- which implementation read
    basis       TEXT,               -- what the context was built from, in the
                                    -- manager's terms (e.g. a build id); NULL = none
    est_tokens  INTEGER,            -- the context's size by the manager's own count; NULL = not given
    real_tokens INTEGER,            -- its size as the model's provider counted it (the
                                    -- call's input tokens, reported after it); NULL = not yet
    limit_tokens INTEGER,           -- the harness's own limit the call stated (where it compacts,
                                    -- or its window ends); NULL = none
    preamble_json TEXT,             -- the harness's preamble the call stated: the _preambles it
                                    -- sent besides its messages, as a JSON list of ids; NULL = none
    sent_tokens INTEGER,            -- all the call sent -- every item and the preamble -- as the
                                    -- manager counted it at the read (less what the harness then
                                    -- left out, as it reports); NULL = not known
    pid         INTEGER,            -- the harness's process that made the call, and when it started
    pid_started TEXT,               -- ("<boot id>:<start ticks>", so a reused pid is not it); NULL = not known
    run         TEXT,               -- the harness's run that made the call, as its launcher named it (the hook
                                    -- server's /r/<run>/: codex's, the id of the process ag started); NULL = none
    error_status INTEGER,           -- no longer set: a failed call is a `call_failed` event (an older
    error       TEXT,               -- file's copied there once, `_migrated`)
    answered_at TEXT,               -- no longer set: an answer is its `reply_end` event
    context_id  INTEGER             -- the reads it shares its context with: those with the same properties
                                    -- (set as it is logged, `_reads_context`)
);

-- The contexts reads share: one per combination of properties a read was made with.
CREATE TABLE IF NOT EXISTS _contexts (
    context_id  INTEGER PRIMARY KEY,
    key         TEXT    NOT NULL UNIQUE   -- the properties set, as JSON, by name (`context_key`)
);

-- What a harness sends besides its messages -- its system prompt, its tool definitions --
-- each distinct text once (a call names the ones it sent, `_reads.preamble_json`).
CREATE TABLE IF NOT EXISTS _preambles (
    preamble_id INTEGER PRIMARY KEY,
    name        TEXT    NOT NULL,   -- what it is, as the harness names it: "instructions", "tools", ...
    sha         TEXT    NOT NULL UNIQUE,   -- of the name and the text
    text        TEXT    NOT NULL,
    tokens      INTEGER,            -- its size, by the manager's tokenizer (or, `counted`, the provider's)
    counted     INTEGER             -- 1: `tokens` is the provider's count (`record_counts`)
);

-- What each read returned, in order -- a stored event (row_id) or a made item
-- (made_id), exactly one of the two -- as stays: an item's unbroken run at one
-- position through a context's reads, from the read it came in at to the last read
-- it was in (NULL: it is in the context's latest read). A read's items, in order,
-- are its context's stays that span it (the `_read_items` view, `read_log`); a read
-- that extends the one before adds a row only for what it adds (`record_read`).
CREATE TABLE IF NOT EXISTS _stays (
    context_id  INTEGER NOT NULL,
    position    INTEGER NOT NULL,
    row_id      INTEGER,
    made_id     INTEGER,
    from_read   INTEGER NOT NULL,
    to_read     INTEGER,
    CHECK ((row_id IS NULL) != (made_id IS NULL))
);
CREATE INDEX IF NOT EXISTS _stays_open ON _stays (context_id, position) WHERE to_read IS NULL;
CREATE INDEX IF NOT EXISTS _stays_from ON _stays (context_id, from_read);

-- When each poller was last asked for this gatherer's events: the moment the
-- next poll starts from. A poller that follows the conversation has one per
-- conversation, named after it too (manager.py's `own_mark`).
CREATE TABLE IF NOT EXISTS _polls (
    name        TEXT    PRIMARY KEY,    -- the poller's name (then, for one conversation's, its properties)
    polled_at   REAL    NOT NULL        -- seconds since the epoch
);

-- The one-time copies made in the file, by name, and when.
CREATE TABLE IF NOT EXISTS _migrated (
    name        TEXT    PRIMARY KEY,
    at          TEXT    NOT NULL
);
"""

#: Each group's policy, one row a group: made apart from SCHEMA, so that a file from before it is told by its absence
#: and filled as it is made (`group_policies`).
GROUP_POLICIES = """
CREATE TABLE _group_policies (
    group_name  TEXT    PRIMARY KEY,   -- the group, as its requests name it (the context service's `group`)
    policy      TEXT    NOT NULL,      -- the policy its reads are made by (`_reads.manager`)
    read_id     INTEGER                -- the read it was kept from: the group's first (in a file from before the
                                       -- table, its latest then)
)"""


#: The tables that carry the properties: events (the log's, lighthouse/core/log/), and the context side's.
PROPERTY_TABLES = ("events", "_made_items", "_reads")
CONTEXT_PROPERTY_TABLES = PROPERTY_TABLES[1:]


def create(conn: sqlite3.Connection) -> None:
    """Create every table that is absent. Idempotent. The events side's (event_types, events, event_type_properties,
    _withdrawn: lighthouse/core/log/schema.py) by the log service where this process writes through one (log_writes.py),
    else here; the context side's here.

    Raises:
        OutdatedDatabase: the file predates the current tables.
    """
    w = events_schema.where(conn)
    names = {n for (n,) in conn.execute(f"SELECT name FROM {w}.sqlite_master WHERE type = 'table'")}
    if log_writes.service() is None:
        events_schema.create(conn)
    elif not events_side_made(conn, names):                     # (asked once a file: no write lock taken for nothing)
        log_writes.call("open", db=log_writes.file_of(conn), create=True)
    conn.executescript(SCHEMA)
    for table in ("_made_items", "_preambles"):                      # a file from before counts were set
        if "counted" not in {c[1] for c in conn.execute(f"PRAGMA table_info({table})")}:
            add_column(conn, table, "counted INTEGER")
    read_columns = {c[1] for c in conn.execute("PRAGMA table_info(_reads)")}
    for column, kind in (("est_tokens", "INTEGER"), ("real_tokens", "INTEGER"), ("limit_tokens", "INTEGER"),
                         ("preamble_json", "TEXT"), ("sent_tokens", "INTEGER"), ("pid", "INTEGER"),
                         ("pid_started", "TEXT"), ("error_status", "INTEGER"),
                         ("error", "TEXT"), ("answered_at", "TEXT"), ("run", "TEXT")):                           # a file from before reads had them
        if column not in read_columns:
            add_column(conn, "_reads", f"{column} {kind}")
    if "context_id" not in read_columns:                              # a file from before stays
        add_column(conn, "_reads", "context_id INTEGER")
    if "sha" not in {c[1] for c in conn.execute("PRAGMA table_info(_made_items)")}:   # ... and made items kept once
        add_column(conn, "_made_items", "sha TEXT")
    names = property_names(conn)
    for table in CONTEXT_PROPERTY_TABLES:            # a property's column made before these tables were (the log's)
        have = {c[1] for c in conn.execute(f"PRAGMA table_info({table})")}
        for name in names:
            if property_column(name) not in have:
                add_column(conn, table, property_column(name))
    conn.execute("CREATE INDEX IF NOT EXISTS _reads_context ON _reads (context_id, read_id)")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS _made_items_sha ON _made_items (sha)")
    if not kept_as_stays(conn):                      # a file from before stays: moved once
        with writing(conn):
            to_stays(conn)
    if not reads_index_current(conn):
        with writing(conn):
            reads_index(conn, property_names(conn))
    if not read_log_current(conn):
        with writing(conn):
            read_log(conn)
    if not has_group_policies(conn):                 # a file from before groups kept their policies: made once
        with writing(conn):
            group_policies(conn)


def events_side_made(conn: sqlite3.Connection, tables: set) -> bool:
    """Whether the file has the events side as the log makes it (`tables`, its tables' names): its tables, upgraded, and
    the identity's index -- nothing to ask the log service to make."""
    if not {"events", "event_types", "event_type_properties", "_withdrawn"} <= tables:
        return False
    if not {"text", "counted"} <= {c[1] for c in conn.execute("PRAGMA table_info(events)")}:
        return False
    if "identifies" not in {c[1] for c in conn.execute("PRAGMA table_info(event_type_properties)")}:
        return False
    w = events_schema.where(conn)
    return conn.execute(f"SELECT 1 FROM {w}.sqlite_master WHERE type = 'index' AND name = 'events_id'").fetchone() is not None


def add_column(conn: sqlite3.Connection, table: str, column: str) -> None:
    """`ALTER TABLE table ADD COLUMN column`, unless another connection has just added it."""
    try:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column}")
    except sqlite3.OperationalError as exc:
        if "duplicate column name" not in str(exc):
            raise


@contextmanager
def writing(conn: sqlite3.Connection):
    """A transaction that holds the database's write lock from its start (BEGIN IMMEDIATE), committed
    at the end: what it reads of the schema no other connection changes before it writes. Within a
    transaction already begun, that one."""
    with conn:
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        yield conn


property_names = events_schema.property_names         # the properties the group has columns for, in order added
identifying_names = events_schema.identifying_names   # those some type declares `identifies`: an event's identity


def index(conn: sqlite3.Connection, names: List[str]) -> None:
    """(Re)make the unique index on events -- the identity (lighthouse/core/log/schema.py's `events_index`) -- and the
    read log's (`reads_index`) over all of `names`, and its triggers. Within a transaction holding the write lock.

    Raises:
        OutdatedDatabase: the events already stored hold one event twice by the new identity (a file from before
            properties were identifying).
    """
    events_schema.events_index(conn)
    reads_index(conn, names)


def _reads_index_sql(names: List[str]) -> str:
    every = "".join(f"ifnull({property_column(n)}, ''), " for n in names)
    return f"CREATE INDEX _reads_properties ON _reads ({every}read_id)"


def _made_index_sql(names: List[str]) -> str:
    every = "".join(f"ifnull({property_column(n)}, ''), " for n in names)
    return f"CREATE INDEX _made_items_properties ON _made_items (name, {every}made_id)"


def reads_index_current(conn: sqlite3.Connection) -> bool:
    """Whether the read log's index over the properties is as the file's properties have it -- and the made items'."""
    names = property_names(conn)
    found = dict(conn.execute("SELECT name, sql FROM sqlite_master WHERE type = 'index' AND name IN "
                              "('_reads_properties', '_made_items_properties')").fetchall())
    return (found.get("_reads_properties") == _reads_index_sql(names)
            and found.get("_made_items_properties") == _made_index_sql(names))


def reads_index(conn: sqlite3.Connection, names: List[str]) -> None:
    """(Re)make the read log's index over every property of `names`, where it differs, and its triggers (a read's
    context is over every property). The context side's: what follows a property's declaration."""
    for index, sql in (("_reads_properties", _reads_index_sql(names)),
                       # a conversation's newest made item of a name (the policy's guide, at every read): found by it,
                       # not by reading back through every item made since -- each read's of every agent (30k on the
                       # user's home: 4 s where the file is not in memory, as on a VM)
                       ("_made_items_properties", _made_index_sql(names))):
        found = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'index' AND name = ?", (index,)).fetchone()
        if found is None or found[0] != sql:
            conn.execute(f"DROP INDEX IF EXISTS {index}")
            conn.execute(sql)
    if kept_as_stays(conn):                          # (a file from before stays gets them as it is moved: `to_stays`)
        read_log(conn)


# ---------------------------------------------------------------- the read log, as stays

#: The view of a read's items, in order: its context's stays that span it.
READ_ITEMS_VIEW = ("CREATE VIEW _read_items (read_id, position, row_id, made_id) AS "
                   "SELECT r.read_id, s.position, s.row_id, s.made_id FROM _reads r JOIN _stays s "
                   "ON s.context_id = r.context_id AND s.from_read <= r.read_id "
                   "AND (s.to_read IS NULL OR s.to_read >= r.read_id)")


def kept_as_stays(conn: sqlite3.Connection) -> bool:
    """Whether the file keeps its read log as stays: `_read_items` is not the table a file from before stays kept, one
    row per item of every read (`to_stays` moves one)."""
    found = conn.execute("SELECT type FROM sqlite_master WHERE name = '_read_items'").fetchone()
    return not found or found[0] != "table"


def context_key(names: List[str], row: str = "") -> str:
    """SQL for a read's context key: its properties that are set, as a JSON object by name -- `row` the
    alias (or NEW) its columns are read from. Unset ones are left out (json_patch drops nulls), so a
    property added later leaves the key of every read made before it as it was."""
    at = f"{row}." if row else ""
    pairs = ", ".join(f"'{n.replace(chr(39), chr(39) * 2)}', {at}{property_column(n)}" for n in sorted(names))
    return f"json_patch('{{}}', json_object({pairs}))"


def _read_log_sql(conn: sqlite3.Connection) -> dict:
    """{name: CREATE statement} for the read log's trigger that gives each read its context, as this file's properties
    have it, and its view (READ_ITEMS_VIEW)."""
    key = context_key(property_names(conn), "NEW")
    return {"_reads_context": ("CREATE TRIGGER _reads_context AFTER INSERT ON _reads WHEN NEW.context_id IS NULL BEGIN "
                               f"INSERT OR IGNORE INTO _contexts (key) VALUES ({key}); "
                               f"UPDATE _reads SET context_id = (SELECT context_id FROM _contexts WHERE key = {key}) "
                               "WHERE read_id = NEW.read_id; END"),
            "_read_items": READ_ITEMS_VIEW}


def _read_log_have(conn: sqlite3.Connection) -> dict:
    return dict(conn.execute("SELECT name, sql FROM sqlite_master WHERE (name = '_reads_context' AND type = 'trigger') "
                             "OR (name = '_read_items' AND type = 'view')"))


def read_log_current(conn: sqlite3.Connection) -> bool:
    """Whether the read log's trigger and view are as this file needs them (`read_log` has nothing to do)."""
    return _read_log_have(conn) == _read_log_sql(conn)


def read_log(conn: sqlite3.Connection) -> None:
    """(Re)make the read log's trigger and view (`_read_log_sql`), where they differ. Within a transaction holding the
    write lock (`writing`), in a file kept as stays."""
    have, want = _read_log_have(conn), _read_log_sql(conn)
    for name, kind in (("_read_items", "VIEW"), ("_reads_context", "TRIGGER")):
        if have.get(name) != want[name]:
            conn.execute(f"DROP {kind} IF EXISTS {name}")
            conn.execute(want[name])


def to_stays(conn: sqlite3.Connection) -> None:
    """A file from before stays -- `_read_items` a table, one row per item of every read -- moved to them once: each
    read given its context (`_contexts`), its items kept as stays as `record_read` would have logged them, read after
    read in each context (a gap, which logs no item, leaving the stays as they were), the table dropped and the view
    made in its place (`read_log`). Each read's items are as they were. Within a transaction holding the write lock
    (`writing`): nothing, if another process moved it first."""
    if kept_as_stays(conn):
        return
    from .reads import GAP
    key = context_key(property_names(conn))
    conn.execute(f"INSERT OR IGNORE INTO _contexts (key) SELECT DISTINCT {key} FROM _reads WHERE context_id IS NULL")
    conn.execute(f"UPDATE _reads SET context_id = (SELECT c.context_id FROM _contexts c WHERE c.key = {key}) "
                 "WHERE context_id IS NULL")
    items: Dict[int, List[Tuple[Optional[int], Optional[int]]]] = {}
    for read_id, row_id, made_id in conn.execute("SELECT read_id, row_id, made_id FROM _read_items "
                                                 "ORDER BY read_id, position"):
        items.setdefault(read_id, []).append((row_id, made_id))
    stays: List[list] = []                    # [context_id, position, row_id, made_id, from_read, to_read]
    open_: Dict[int, List[int]] = {}          # a context -> its open stays (their places in `stays`), by position
    last: Dict[int, int] = {}                 # a context -> its latest read so far, a gap's too
    for read_id, context, manager in conn.execute("SELECT read_id, context_id, manager FROM _reads ORDER BY read_id"):
        before, last[context] = last.get(context), read_id
        if manager == GAP:
            continue
        mine, had = items.get(read_id, []), open_.get(context, [])
        same = 0
        while same < min(len(had), len(mine)) and tuple(stays[had[same]][2:4]) == mine[same]:
            same += 1
        for i in had[same:]:
            stays[i][5] = before
        open_[context] = had[:same] + list(range(len(stays), len(stays) + len(mine) - same))
        stays += [[context, position, row_id, made_id, read_id, None]
                  for position, (row_id, made_id) in enumerate(mine) if position >= same]
    conn.executemany("INSERT INTO _stays (context_id, position, row_id, made_id, from_read, to_read) "
                     "VALUES (?, ?, ?, ?, ?, ?)", stays)
    conn.execute("DROP TABLE _read_items")                    # and its index
    read_log(conn)


def has_group_policies(conn: sqlite3.Connection) -> bool:
    """Whether the file keeps each group's policy (`_group_policies`: `group_policies` made it)."""
    return conn.execute("SELECT 1 FROM main.sqlite_master WHERE type = 'table' AND name = '_group_policies'"
                        ).fetchone() is not None


def group_policies(conn: sqlite3.Connection) -> None:
    """The table of each group's policy (GROUP_POLICIES), made once, and in a file from before it filled from each
    group's own latest read: the latest of its conversations' -- a conversation (its values of the identifying
    properties) in the group its latest `group` record names, as a policy reads it (a read keeps no group; a gap, made
    by no policy, passed over; a conversation with no record, or whose record names none, is no group's). Within a
    transaction holding the write lock (`writing`): nothing, if another process made it first."""
    if has_group_policies(conn):
        return
    from .reads import GAP
    conn.execute(GROUP_POLICIES)
    columns = [property_column(n) for n in identifying_names(conn)]   # what a `group` record names its conversation by
    read_columns = {c[1] for c in conn.execute("PRAGMA main.table_info(_reads)")}
    if not columns or any(c not in read_columns for c in columns):
        return                                       # no conversation read yet: nothing to keep
    w = events_schema.where(conn)
    groups: Dict[Tuple[str, ...], str] = {}          # a conversation -> its group, by its latest `group` record
    for *values, raw in conn.execute(f"SELECT {', '.join(f'e.{c}' for c in columns)}, e.payload_json FROM {w}.events e "
                                     f"JOIN {w}.event_types t ON t.event_type_id = e.event_type_id WHERE t.name = ? "
                                     "ORDER BY e.row_id", (GROUP,)):
        try:
            payload: Any = json.loads(raw)
        except (TypeError, ValueError):
            continue
        if isinstance(payload, dict) and any(v is not None for v in values):    # (none: an app's, of no conversation)
            conversation = tuple("" if v is None else str(v) for v in values)
            groups[conversation] = str(cast(Dict[str, Any], payload).get("group") or "")
    keys = ", ".join(f"ifnull({c}, '')" for c in columns)
    latest: Dict[str, int] = {}                      # a group -> its latest read
    for *values, read_id in conn.execute(f"SELECT {keys}, max(read_id) FROM _reads WHERE manager IS NOT NULL AND "
                                         f"manager != ? GROUP BY {keys}", (GAP,)):
        group = groups.get(tuple(str(v) for v in values))    # (ifnull: unset is "", as for the records)
        if group and read_id > latest.get(group, 0):
            latest[group] = read_id
    conn.executemany("INSERT INTO _group_policies (group_name, policy, read_id) "
                     "SELECT ?, manager, read_id FROM _reads WHERE read_id = ?", sorted(latest.items()))


def add_properties(conn: sqlite3.Connection, names) -> None:
    """A column in each of PROPERTY_TABLES for every one of `names` the group has none for yet, and the indexes over
    them all: in one transaction, by the log service where this process writes through one (log_writes.py: then the read
    log's index and triggers here, after), else here -- its own, which looks at the columns again once it holds the
    write lock (`writing`): another connection may have just added them."""
    names, have = list(dict.fromkeys(names)), property_names(conn)
    if all(n in have for n in names):
        return
    if log_writes.service() is not None:
        log_writes.call("declare", db=log_writes.file_of(conn), types=[], add=names, also=list(CONTEXT_PROPERTY_TABLES))
        follow(conn)
        return
    with writing(conn):
        have = property_names(conn)
        new = events_store.add_properties(conn, names, CONTEXT_PROPERTY_TABLES)
        if new:
            index(conn, have + new)


def follow(conn: sqlite3.Connection) -> None:
    """The properties declared in the log since (by whoever: the log service, another process), followed here: a
    column for each in the context side's own tables that carry them (CONTEXT_PROPERTY_TABLES), and the read log's
    index and triggers over them all -- before a read or a made item with one is recorded (DESIGN.md, "Steps 16-21",
    3.4: the context server following new properties). Nothing to do, and nothing written, when they have them."""
    names = property_names(conn)
    missing = {t: [n for n in names if property_column(n) not in {c[1] for c in conn.execute(f"PRAGMA main.table_info({t})")}]
               for t in CONTEXT_PROPERTY_TABLES}
    if any(missing.values()):
        with writing(conn):
            for table in CONTEXT_PROPERTY_TABLES:
                have = {c[1] for c in conn.execute(f"PRAGMA main.table_info({table})")}
                for name in property_names(conn):
                    if property_column(name) not in have:
                        add_column(conn, table, property_column(name))
    if not reads_index_current(conn) or not read_log_current(conn):
        with writing(conn):
            reads_index(conn, property_names(conn))
            read_log(conn)
