"""The query library (DESIGN.md, "Steps 16-21", 3.2): direct read-only reads of the log, against the declared read
schema (schema.py), for the heavy readers on this machine -- the agent layer's reading of conversations, the context
server's policies -- where a socket would carry too much. Reads are kept short: a read held open stops the WAL's
checkpoints. Standard library only; nothing here knows what an event means: the agent layer names its types and
properties.

    connect(path)                a connection to the file, read only (mode=ro): sqlite3.Row rows -- a home's log.db with
                                 the context side's database beside it (agents/context.db: its read log, made items,
                                 preambles, the policy's tables) attached, read only too, as CONTEXT_SCHEMA: a reader of both
                                 (the agent layer's model calls) names their tables as it did when they were one file
    attach_context(conn, path)   that, on a connection of the reader's own
    tables(conn)                 the names of the tables of every schema of the connection
    reading(path)                ... as a block, closed after; None where the file is not there
    has_table(conn, name), columns(conn, table)
    property_names(conn), column(name), kept(alias)    the schema's rules (schema.py)
    type_ids(conn, names)        {name: id} of those types the file has
    type_names(conn)             {id: name} of every type
    type_filter(conn, names, alias)   (SQL "AND alias.event_type_id IN (...)", params) for those type names
    high_water(conn)             the newest row's id (0: none)
    row(conn, row_id, fields)    one row of events, the fields asked ("type": its type's name), or None
    rows(conn, after, types, match, limit, withdrawn, desc)   events as dicts, oldest first (`query`'s raw paging)
    withdrawn(conn)              {row: (read_id, withdrawn_at)} of the withdrawn (few: calls hung up on)
    count(conn, types, match)    how many events
    conversation_select(conn, prop)   the SELECT a conversation's rows are read with: row, type id, time, text,
                                 payload, then every property's column but `prop`'s (`select_columns`, in that order)
    span(conn, select, prop, value, first, upper, types, skip, limit)
                                 one conversation's rows -- `prop` (its identifying property: the channel) `value` --
                                 from row `first` to `upper`, of those type ids, none of `skip`, oldest first: by
                                 whichever index reads least (few rows: their own order; a few types: theirs; else
                                 the identity's) -- what a page of an agent's events is read from
    fewer_by_type(conn, prop, value, types)   whether those types' rows are fewer than the conversation's (`span`'s)
    one_of(conn, select, prop, value, row)    one row of the conversation, whole (an event's body fetched)
"""

import contextlib
import os
import sqlite3
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple
from urllib.parse import quote

from . import schema

TIMEOUT = 8.0

column = schema.column
kept = schema.kept
property_names = schema.property_names


CONTEXT_SCHEMA = "context"              # the context side's database, attached to a home's log under this name
LOG_FILE, CONTEXT_FILE = "log.db", os.path.join("agents", "context.db")     # (lighthouse/core/home.py's layout)


def context_beside(path: str) -> Optional[str]:
    """The context side's database of the home whose log `path` is, where there is one."""
    if os.path.basename(path) != LOG_FILE:
        return None
    found = os.path.join(os.path.dirname(path), CONTEXT_FILE)
    return found if os.path.exists(found) else None


def attach_context(conn: sqlite3.Connection, path: str, *, context: Optional[str] = None) -> None:
    """The context side's database beside the log `path` attached to `conn` (read only), where there is one."""
    found = context or context_beside(path)
    if found is not None and not any(row[1] == CONTEXT_SCHEMA for row in conn.execute("PRAGMA database_list")):
        conn.execute(f"ATTACH DATABASE ? AS {CONTEXT_SCHEMA}", (f"file:{quote(found)}?mode=ro",))


def connect(path: str, timeout: float = TIMEOUT, *, memory_temp: bool = False,
            context: Optional[str] = None) -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{quote(path)}?mode=ro", uri=True, timeout=timeout, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    if memory_temp:
        conn.execute("PRAGMA temp_store = MEMORY")
    attach_context(conn, path, context=context)
    return conn


def tables(conn: sqlite3.Connection) -> Set[str]:
    """The tables of every schema of `conn` (main's, and any attached: the log's, the context side's)."""
    out: Set[str] = set()
    for row in conn.execute("PRAGMA database_list").fetchall():
        if row[1] == "temp":
            continue
        out |= {r[0] for r in conn.execute(f"SELECT name FROM {row[1]}.sqlite_master WHERE type = 'table'")}
    return out


@contextlib.contextmanager
def reading(path: str, timeout: float = TIMEOUT):
    if not os.path.exists(path):
        yield None
        return
    conn = connect(path, timeout)
    try:
        yield conn
    finally:
        conn.close()


def has_table(conn: sqlite3.Connection, name: str) -> bool:
    return name in tables(conn)


def columns(conn: sqlite3.Connection, table: str = "events") -> Set[str]:
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}


def type_ids(conn: sqlite3.Connection, names: Iterable[str]) -> Dict[str, int]:
    names = [n for n in dict.fromkeys(names) if isinstance(n, str)]
    if not names:
        return {}
    return {n: i for i, n in conn.execute(f"SELECT event_type_id, name FROM event_types WHERE name IN "
                                          f"({', '.join('?' * len(names))})", names)}


def type_names(conn: sqlite3.Connection) -> Dict[int, str]:
    return {i: n for i, n in conn.execute("SELECT event_type_id, name FROM event_types")}


def type_filter(conn: sqlite3.Connection, names: Optional[Sequence[str]], alias: str = "e") -> Tuple[str, list]:
    """(" AND <alias>.event_type_id IN (...)", ids) for these type names; ("", []) for None (every type), " AND 0" for
    names the file has none of."""
    if names is None:
        return "", []
    ids = list(type_ids(conn, names).values())
    if not ids:
        return " AND 0", []
    return f" AND {alias}.event_type_id IN ({', '.join('?' * len(ids))})", ids


def high_water(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT max(row_id) FROM events").fetchone()[0] or 0


FIELDS = ("row_id", "inserted_at", "event_id", "event_type_id", "payload_json", "tokens", "text", "counted")


def row(conn: sqlite3.Connection, row_id: int, fields: Sequence[str] = FIELDS) -> Optional[dict]:
    """One row of events: the `fields` asked -- columns of events, "type" (its type's name), or a property's name as
    p_<name> (None where the file has no column for it) -- or None for no such row."""
    have = columns(conn)
    picked = []
    for f in fields:
        if f == "type":
            picked.append("t.name AS type")
        elif f in have:
            picked.append(f"e.{f}")
        else:
            picked.append(f"NULL AS {f}")
    r = conn.execute(f"SELECT {', '.join(picked)} FROM events e LEFT JOIN event_types t ON "
                     f"t.event_type_id = e.event_type_id WHERE e.row_id = ?", (row_id,)).fetchone()
    return dict(zip(fields, tuple(r))) if r is not None else None


def _match(names: List[str], match: Optional[Dict[str, Any]], alias: str = "e") -> Tuple[str, list]:
    parts, params = [], []
    for name, value in (match or {}).items():
        if name not in names:
            parts.append(" AND 0" if value is not None else "")
        elif value is None:
            parts.append(f" AND {alias}.{column(name)} IS NULL")
        else:
            parts.append(f" AND {alias}.{column(name)} = ?")
            params.append(value)
    return "".join(parts), params


def rows(conn: sqlite3.Connection, after: int = 0, types: Optional[Sequence[str]] = None,
         match: Optional[Dict[str, Any]] = None, limit: Optional[int] = 500, withdrawn: bool = False,
         desc: bool = False, payloads: bool = False) -> List[Dict[str, Any]]:
    """Events after row `after` -- of those types (names; None: every type), with exactly those property values (None:
    unset) -- oldest first (newest first with `desc`, then before `after` where it is not 0), `limit` of them at most:
    each {row, type, event_id, inserted_at, text, tokens, counted, properties} (and payload_json with `payloads`). The
    withdrawn left out (the kept rule) unless `withdrawn`."""
    names = property_names(conn)
    typed, tparams = type_filter(conn, types)
    matched, mparams = _match(names, match)
    since = (" AND e.row_id < ?" if after else "") if desc else " AND e.row_id > ?"
    sparams = ([after] if after else []) if desc else [after]
    cols = "".join(f", e.{column(n)}" for n in names)
    sql = (f"SELECT e.row_id, t.name, e.event_id, e.inserted_at, e.text, e.tokens, e.counted"
           f"{', e.payload_json' if payloads else ''}{cols} FROM events e JOIN event_types t ON "
           f"t.event_type_id = e.event_type_id WHERE 1{since}{typed}{matched}{'' if withdrawn else kept('e')} "
           f"ORDER BY e.row_id {'DESC' if desc else ''}{' LIMIT ?' if limit else ''}")
    out = []
    lead = 8 if payloads else 7
    for r in conn.execute(sql, (*sparams, *tparams, *mparams, *([limit] if limit else []))):
        d = {"row": r[0], "type": r[1], "event_id": r[2], "inserted_at": r[3], "text": r[4], "tokens": r[5],
             "counted": bool(r[6]), "properties": {n: v for n, v in zip(names, tuple(r)[lead:]) if v is not None}}
        if payloads:
            d["payload_json"] = r[7]
        out.append(d)
    return out


def withdrawn(conn: sqlite3.Connection) -> Dict[int, Tuple[Optional[int], str]]:
    if not has_table(conn, "_withdrawn"):
        return {}
    return {r: (read_id, at) for r, read_id, at in conn.execute("SELECT row_id, read_id, withdrawn_at FROM _withdrawn")}


def count(conn: sqlite3.Connection, types: Optional[Sequence[str]] = None,
          match: Optional[Dict[str, Any]] = None) -> int:
    typed, tparams = type_filter(conn, types)
    matched, mparams = _match(property_names(conn), match)
    return conn.execute(f"SELECT count(*) FROM events e WHERE 1{typed}{matched}", (*tparams, *mparams)).fetchone()[0]


#: A span of fewer rows than this, of every conversation, is read by the rows' own order (`span`).
NEAR = 5000


def select_columns(conn: sqlite3.Connection, prop: str, have: Optional[Set[str]] = None) -> List[str]:
    """The property columns a conversation's rows are read with (`conversation_select`): every one but `prop`'s,
    sorted (of `have`, the events' columns, where the caller read them)."""
    return [c for c in sorted(have if have is not None else columns(conn))
            if c.startswith(schema.PREFIX) and c != column(prop)]


def conversation_select(conn: sqlite3.Connection, prop: str, props: Optional[List[str]] = None) -> str:
    """(`props`: `select_columns`' answer, where the caller has it.)"""
    return ("SELECT e.row_id, e.event_type_id, e.inserted_at, e.text, e.payload_json"
            + "".join(f", e.{c}" for c in (props if props is not None else select_columns(conn, prop)))
            + " FROM events e")


def fewer_by_type(conn: sqlite3.Connection, prop: str, value: str, types: Sequence[int]) -> bool:
    """Whether the conversation's events of the type ids `types` are fewer to read by the types' index -- every
    conversation's of them -- than by the conversation's (every one of its rows, each looked at for its type): those of
    the types fewer than half the conversation's rows. Each count by an index alone."""
    if not types:
        return False
    mine = conn.execute(f"SELECT count(*) FROM events WHERE ifnull({column(prop)}, '') = ?", (value,)).fetchone()[0]
    theirs = conn.execute(f"SELECT count(*) FROM events WHERE event_type_id IN ({', '.join('?' * len(types))})",
                          list(types)).fetchone()[0]
    return theirs * 2 < mine


def span(conn: sqlite3.Connection, select: str, prop: str, value: str, first: int, upper: int,
         types: Optional[Sequence[int]], skip: Sequence[int], limit: int, near: int = NEAR) -> List[Any]:
    """The conversation's rows from `first` to `upper` (module doc), as `select` (`conversation_select`) reads them."""
    if upper < first or (types is not None and not types):
        return []
    marks = lambda xs: ", ".join("?" * len(xs))                          # noqa: E731
    kinds, args = "", []
    if types is not None:
        kinds, args = f" AND +e.event_type_id IN ({marks(types)})", list(types)
    if skip:
        kinds += f" AND +e.event_type_id NOT IN ({marks(skip)})"
        args += list(skip)
    col = column(prop)
    if upper - first < near:                         # few rows of every conversation: by their own order
        where = f"e.row_id >= ? AND e.row_id <= ? AND ifnull(+e.{col}, '') = ?"
        head = [first, upper, value]
    elif types is not None and fewer_by_type(conn, prop, value, types):   # a few types: by the types' index
        where = (f"e.event_type_id IN ({marks(types)}) AND e.row_id >= ? AND e.row_id <= ? "
                 f"AND ifnull(+e.{col}, '') = ?")
        head = [*types, first, upper, value]
    else:                                            # by the identity's index (its first column the property's)
        where = f"ifnull(e.{col}, '') = ? AND e.row_id >= ? AND e.row_id <= ?"
        head = [value, first, upper]
    return conn.execute(f"{select} WHERE {where}{kinds} ORDER BY e.row_id LIMIT ?", [*head, *args, limit]).fetchall()


def one_of(conn: sqlite3.Connection, select: str, prop: str, value: str, row_id: int):
    """The conversation's row `row_id`, as `select` reads it, or None."""
    return conn.execute(f"{select} WHERE e.row_id = ? AND ifnull(+e.{column(prop)}, '') = ?",
                        (int(row_id), value)).fetchone()
