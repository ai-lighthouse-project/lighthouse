"""The log's events as the context side reads and writes them: each stored once (`insert`, `insert_events`,
`insert_many`: an event sent again is the one stored), taken back (`withdraw`) and sent again, found again by its id
(`locate`, `latest`), read back as Rows (`rows`, `rows_by_id`), and their sizes as the provider counted them
(`counted_rows`, `uncounted`).

    insert       check, row_of, insert, insert_events, insert_many, stored, sent_again, withdraw
    found        latest, latest_row, locate, high_water
    read back    EVENT_ROWS, Row, rows, rows_by_id
    counted      counted_rows, uncounted

The events side's writes -- events inserted, revived, withdrawn and counted -- are the log's
(lighthouse/core/log/store.py): made by the log service where this process writes through one (log_writes.py), else here,
by the same code, on the caller's connection. An event's type and properties are properties.py's.
"""

import json
import sqlite3
from typing import Any, Dict, Iterable, List, Optional, Tuple

from lighthouse.agents.context.interface import Event, EventType, Tokenizer
from lighthouse.agents.context.interface.store import Row
from lighthouse.core.log import store as log_store
from lighthouse.core.log.store import Spec

from . import clock, log_writes
from .owner import Connection as OwnerConnection
from .properties import columns_sql, has_type, matching_sql, property_values, same_sql, spec, unset_is_empty
from .schema import identifying_names, property_names


def check(event: Event) -> None:
    """Raises TypeError unless `event` is an Event with an int `type_id`."""
    if not isinstance(event, Event):
        raise TypeError(f"insert takes an Event, not {type(event).__name__}")
    if not isinstance(event.type_id, int) or isinstance(event.type_id, bool):
        raise TypeError(f"an event's type_id must be an int (an EventType's id), not {event.type_id!r}")


def row_of(event: Event, values: tuple, tokenizer: Tokenizer, at: Optional[str] = None) -> tuple:
    """The values for one INSERT, in `insert_sql`'s column order; `values`
    are its properties' (`property_values`).

    The payload is serialized with its keys in the order given: a model reads a tool call's arguments in the
    order they are sent, so the stored event, sent back on every later call, keeps the order its harness sent
    it in. Sorted, an input written out of alphabetical order (lighthouse_exec's description before its code,
    Edit's old_string before its new_string) changed once it was no longer the newest, and the model's prompt
    cache read no further than the call before it. An event is the same event by its id (and identifying
    properties), never by this text. An empty event id is stored as NULL. The event's tokens are its own
    `tokens` if given, else the tokenizer's count of its text -- of the JSON, if it has none -- taken
    here, once. Stored now, or `at` (UTC, ISO): when what it records happened, where that was before.

    Raises:
        TypeError: `event` is not an Event, its `type_id` is not an int, or
            its payload is not JSON-serializable.
    """
    check(event)
    raw = json.dumps(event.payload, ensure_ascii=False)
    text = event.text if isinstance(event.text, str) else None
    tokens = event.tokens if event.tokens is not None else tokenizer.count(raw if text is None else text)
    return (at or clock.now(), event.id or None, event.type_id, raw, tokens, text, *values)


def unknown_type(conn: sqlite3.Connection, exc: sqlite3.IntegrityError, event: Event) -> Exception:
    """The error to raise for a failed INSERT: a LookupError if the event's
    type is not one of the group's, else `exc` itself."""
    if "FOREIGN KEY" in str(exc) and not has_type(conn, event.type_id):
        return LookupError(f"no event type with id {event.type_id!r} in this gatherer; "
                           f"define it with init or add_event_type first")
    return exc


insert_sql = log_store.insert_sql


def stored(conn: sqlite3.Connection, sp: Spec, values: tuple, event_id: str) -> bool:
    """Whether an event with this id and these identifying properties (of `values`, in `sp.names`'
    order) is stored: the same event, whatever its other properties."""
    return log_store.stored(conn, sp, values, event_id)


#: Leaves out the events the harness took back (`withdraw`): a condition on `e`, an events row (the log's kept rule).
KEPT = log_store.schema.KEPT


def withdraw(conn: sqlite3.Connection, row_ids: Iterable[int], read_id: Optional[int] = None,
             properties: Optional[Dict[str, Any]] = None, tag: Optional[dict] = None) -> int:
    """Withdraw these events (the `_withdrawn` table): the harness took them back. How many were not already."""
    if log_writes.service() is not None:
        rows = sorted({r for r in row_ids if isinstance(r, int) and not isinstance(r, bool)})
        return log_writes.call("withdraw", db=log_writes.file_of(conn), rows=rows, read_id=read_id,
                               properties=dict(properties or {}), tag=tag or {})["withdrawn"]
    with conn:
        return log_store.withdraw(conn, row_ids, read_id)


def sent_again(conn: sqlite3.Connection, sp: Spec, values: tuple, event_id: str) -> List[int]:
    """An event the harness sends again, already stored: its rows no longer withdrawn, if they were. Those rows."""
    if not log_store.withdrawn_rows(conn, sp, values, event_id):
        return []
    with conn:
        return log_store.revive(conn, sp, values, event_id)


def latest(conn: sqlite3.Connection, properties: Optional[Dict[str, Any]], n: int,
           types: Optional[List[str]] = None, counted: Optional[List[str]] = None) -> List[Tuple[str, Any]]:
    """(event id, payload) of the `n` events last stored with exactly these identifying properties (one
    not given: unset) and an id -- of these `types` alone, when given (a harness's conversation, not what it
    records besides) -- oldest first: where a harness that re-sends its history picks it up -- not one it took
    back (`withdraw`). With `counted`, `n` counts the events of those types alone: the `n` last of them, and
    every event of `types` stored since the oldest of them (all of them, with fewer) -- however many of the
    others there are (a harness's notes, stored in a run ahead of the message they followed)."""
    if counted is None:
        return [(event_id, json.loads(payload)) for _, event_id, payload in reversed(_newest(conn, properties, n, types))]
    if n <= 0:
        return []
    found = _newest(conn, properties, n, counted if types is None else [t for t in counted if t in types])
    since = found[-1][0] if len(found) == n else 0
    return [(event_id, json.loads(payload)) for _, event_id, payload in reversed(_newest(conn, properties, None, types, since))]


def latest_row(conn: sqlite3.Connection, properties: Optional[Dict[str, Any]],
               types: Optional[List[str]] = None) -> Optional[int]:
    """The row of the event `latest` would name last (n = 1): the newest of the conversation, None if it has
    none -- what a call that brings no event of its own responds to."""
    found = _newest(conn, properties, 1, types)
    return found[0][0] if found else None


def _newest(conn: sqlite3.Connection, properties: Optional[Dict[str, Any]], n: Optional[int],
            types: Optional[List[str]], since: Optional[int] = None) -> List[Tuple[int, str, str]]:
    """(row id, event id, payload JSON) of `latest`'s events, newest first: `n` of them (None: all), from row `since` on.
    Read by the log's conversations' index (lighthouse/core/log/schema.py's `conversation_index_sql`), newest first,
    those and no more: `event_id IS NOT NULL` is that index's own condition -- without it SQLite cannot use it."""
    names = identifying_names(conn)
    given = properties or {}
    typed, named = "", []
    if types is not None:
        named = [t for t in types if isinstance(t, str)]
        typed = (f"e.event_type_id IN (SELECT event_type_id FROM event_types WHERE name IN "
                 f"({', '.join('?' * len(named))})) AND " if named else "0 AND ")
    after, limit = (" AND e.row_id >= ?", [since]) if since is not None else ("", [])
    if n is not None:
        limit += [max(0, n)]
    return conn.execute(f"SELECT row_id, event_id, payload_json FROM events e WHERE {same_sql(names, 'e.')}{typed}"
                        f"event_id IS NOT NULL{KEPT}{after} ORDER BY row_id DESC{' LIMIT ?' if n is not None else ''}",
                        (*unset_is_empty([given.get(name) for name in names]), *named, *limit)).fetchall()


def locate(conn: sqlite3.Connection, properties: Optional[Dict[str, Any]], event_id: str) -> Optional[int]:
    """The row id of the event with this id as a read with `properties` sees
    it -- with each identifying property its value or unset (one not given:
    unset); the others are not the event's identity -- whichever was stored
    first (the one `rows` returns), or None."""
    if not event_id:
        return None
    names = identifying_names(conn)
    given = properties or {}
    where, params = matching_sql(names, "", {n: given.get(n) for n in names}, None, True)
    row = conn.execute(f"SELECT min(row_id) FROM events WHERE {where}event_id = ?", (*params, event_id)).fetchone()
    return row[0] if row and row[0] is not None else None


def insert(conn: sqlite3.Connection, event: Event, tokenizer: Tokenizer, spec_: Optional[Spec] = None, *,
           kept: Optional[List[int]] = None) -> Optional[int]:
    """Store one event in its own transaction. Returns its row id, or None if
    it was already stored (same id, same identifying properties). An event without an
    id is always stored. `spec_`: the group's (`spec`), if the caller keeps it.
    `kept`, if given, gets the rows of an event the harness took back (`withdraw`)
    and now sends again: in reads again, and for the caller to withdraw again
    should the harness take it back once more.

    A re-sent event is recognised by its id BEFORE it is serialized and
    counted: a caller inserts the whole conversation on every model call, and
    tokenizing thousands of events already stored took seconds per call. The
    unique index still catches a race between two processes.

    Raises:
        TypeError: `event` is not an Event with an int `type_id`, or its
            payload is not JSON-serializable. Nothing is stored.
        LookupError: the group has no event type with that id. Nothing is
            stored.
        ValueError: its properties are not what its type declares. Nothing
            is stored.
    """
    rows, back = insert_events(conn, [event], tokenizer, spec_)
    if kept is not None:
        kept.extend(back)
    return rows[0]


def insert_events(conn: sqlite3.Connection, evs: List[Event], tokenizer: Tokenizer,
                  spec_: Optional[Spec] = None, tag: Optional[Dict[str, Any]] = None) -> Tuple[List[Optional[int]], List[int]]:
    """`insert` of each event, in order -> (each one's row id, None where it was stored already; the rows of those
    the harness took back and sends again, `kept`). Through the log service, where this process writes through one,
    in ONE request -- each checked first, those not stored yet serialized and counted here, as `insert` does, and
    those stored sent by their identity alone -- and all or none stored (its own transaction there; the service's
    LogDown, raised, where it is down; `tag`, the writer's words on it, told back by its `follow`). Else here, each in
    its own transaction, as `insert`."""
    sp = spec_ or spec(conn)
    checked = []
    for event in evs:
        check(event)
        checked.append((event, property_values(event, sp)))
    if log_writes.service() is None:
        rows: List[Optional[int]] = []
        kept: List[int] = []
        for event, values in checked:
            if event.id and stored(conn, sp, values, event.id):
                kept += sent_again(conn, sp, values, event.id)   # one the harness took back, sent again: kept again
                rows.append(None)
                continue
            row_values = row_of(event, values, tokenizer)
            try:
                with conn:   # committed on return
                    rows.append(_insert_local(conn, sp, event, row_values))
            except sqlite3.IntegrityError as exc:
                raise unknown_type(conn, exc, event) from exc
        return rows, kept
    known = log_store.stored_indexes(conn, sp, ((values, event.id) for event, values in checked))
    items = []
    for index, (event, values) in enumerate(checked):
        props = {k: v for k, v in (event.properties or {}).items() if v is not None}
        if index in known:
            items.append({"type_id": event.type_id, "id": event.id, "properties": props, "stored": True})
            continue
        at, event_id, type_id, raw, tokens, text, *_ = row_of(event, values, tokenizer)
        items.append({"type_id": type_id, "id": event_id, "payload_json": raw, "tokens": tokens, "text": text,
                      "properties": props, "at": at})
    if not items:
        return [], []
    got = log_writes.call("insert", db=log_writes.file_of(conn), events=items, tag=tag or {})
    return got["rows"], got["kept"]


def _insert_local(conn, sp, event, values):
    if not isinstance(conn, OwnerConnection):
        return log_store.insert_row(conn, sp.names, values)
    row = conn.insert_event(sp.names, values)
    if row is not None:
        conn.enqueue_event(row, {"type": sp.types[event.type_id][0], "id": values[1], "at": values[0],
                                 "payload": event.payload, "tokens": values[4], "text": values[5],
                                 "properties": dict(event.properties or {})})
    return row


def insert_many(conn: sqlite3.Connection, evs, tokenizer: Tokenizer, times: Optional[List[Optional[str]]] = None,
                tag: Optional[dict] = None) -> None:
    """Store a whole history in ONE transaction (a bulk load). Events already
    stored (same id, same identifying properties) are skipped, as `insert` skips them. `times`: each one's
    `inserted_at` (`row_of`'s `at`), where it is not now. Through the log service where this process writes through
    one (one request, all or none), else here.

    Raises:
        TypeError, LookupError, ValueError: as `insert`. Nothing is stored.
    """
    sp = spec(conn)
    rows = []
    for i, event in enumerate(evs):
        check(event)
        rows.append((event, row_of(event, property_values(event, sp), tokenizer, times[i] if times else None)))
    if log_writes.service() is not None:
        items = [{"type_id": r[2], "id": r[1], "payload_json": r[3], "tokens": r[4], "text": r[5], "at": r[0],
                  "properties": {k: v for k, v in (e.properties or {}).items() if v is not None}} for e, r in rows]
        if items:
            log_writes.call("insert", db=log_writes.file_of(conn), events=items, bulk=True, tag=tag or {})
        return
    event = None
    try:
        with conn:
            for event, row in rows:
                _insert_local(conn, sp, event, row)
    except sqlite3.IntegrityError as exc:
        raise unknown_type(conn, exc, event) from exc


EVENT_ROWS = "events e JOIN event_types t ON t.event_type_id = e.event_type_id"


def _select(names: List[str]) -> str:
    return f"e.row_id, e.event_id, t.event_type_id, t.name, e.payload_json, e.tokens, e.text{columns_sql(names, 'e.')}"


def _row(r, names: List[str]) -> Row:
    return Row(r[0], r[1], EventType(r[3], id=r[2]), json.loads(r[4]), r[5],
               {n: v for n, v in zip(names, r[7:]) if v is not None}, r[6])


def rows_by_id(conn: sqlite3.Connection, row_ids: Iterable[int]) -> dict:
    """{row_id: Row} for the given row ids."""
    ids = sorted(set(row_ids))
    if not ids:
        return {}
    names = property_names(conn)
    marks = ",".join("?" * len(ids))
    return {r[0]: _row(r, names) for r in conn.execute(
        f"SELECT {_select(names)} FROM {EVENT_ROWS} WHERE e.row_id IN ({marks})", ids)}


def _types_clause(type_ids: Optional[Iterable[int]], alias: str = "e.", indexed: bool = True) -> tuple:
    """(SQL fragment, params) restricting rows to `type_ids`; ("", ()) for
    None = every type. An empty set matches nothing. Not `indexed`: written so that SQLite does not search by
    `events_type` for it (`+`), where a better index serves the statement."""
    if type_ids is None:
        return "", ()
    ids = sorted(set(type_ids))
    if not ids:
        return " AND 0", ()
    return f" AND {'' if indexed else '+'}{alias}event_type_id IN ({','.join('?' * len(ids))})", tuple(ids)


def _by_identity(conn: sqlite3.Connection, match: Optional[Dict[str, Any]], unset_matches: bool,
                 names: List[str], identifying: Optional[set[str]]) -> bool:
    """Whether `rows` with this `match` finds its events through the unique index (`events_id`): the index's
    first property -- the first identifying one -- is matched, with a value, in the index's own terms
    (`_filter`). Then a conversation's rows are read, and no more; by `events_type` instead, SQLite reads every
    event of those types the group has, every other conversation's tool outputs with this one's."""
    if not match or not unset_matches:
        return False
    first = (next((n for n in names if n in identifying), None) if identifying is not None
             else next(iter(identifying_names(conn)), None))
    return first is not None and match.get(first) is not None


def rows(conn: sqlite3.Connection, after_row: int = 0, type_ids: Optional[Iterable[int]] = None, *,
         match: Optional[Dict[str, Any]] = None, differ: Optional[Dict[str, Any]] = None,
         unset_matches: bool = True, identifying: Optional[set[str]] = None, before_row: Optional[int] = None,
         limit: Optional[int] = None, newest_first: bool = False) -> list:
    """Every event whose properties pass `match` and `differ`
    (lighthouse.agents.context.interface.store), as Rows, in order; only rows after `after_row`,
    and -- with `type_ids` -- only events of those types.

    Without `differ`, an event id is returned once, at the position it was
    first stored among the events of its type that pass: the same event can have a row
    with a property unset and one with it set (bulk-loaded without it, then
    re-sent with it). With `after_row`, an id first stored at or before it is
    not repeated: it is a re-send of something already seen. An event the
    harness took back (`withdraw`) is not one.

    What it reads is what it returns, near enough, never the whole group: with a conversation's property
    matched, the conversation's rows by the unique index (`_by_identity`), each event's earlier rows looked
    up there by its id; without one, the rows of `type_ids` by their index, an event's earlier rows among
    those -- an id is one event of one type.

    A page of them (GroupStore.rows_page): only rows below `before_row` too, at most `limit`, the newest first
    where `newest_first` -- read along the same index, from its end, and no further than the page.
    """
    type_ids = None if type_ids is None else sorted(set(type_ids))
    if type_ids == []:
        return []                                    # of no type (one the group does not have): none
    names = property_names(conn)
    by_identity = _by_identity(conn, match, unset_matches, names, identifying)
    clause, params = _types_clause(type_ids, "e.", indexed=not by_identity)
    where, where_params = matching_sql(names, "e.", match, differ, unset_matches)
    once, once_params = "", []
    if not differ:
        inner, once_params = matching_sql(names, "x.", match, None, unset_matches)
        if by_identity:                              # the event's other rows, at most one per identity: by the index
            once = (f" AND (e.event_id IS NULL OR NOT EXISTS (SELECT 1 FROM events x WHERE {inner}"
                    f"x.event_id = e.event_id AND +x.event_type_id = e.event_type_id AND x.row_id < e.row_id))")
        else:                                        # each event's first row, among the rows of these types
            typed, typed_params = _types_clause(type_ids, "x.")
            once = (f" AND (e.event_id IS NULL OR e.row_id IN (SELECT min(x.row_id) FROM events x "
                    f"WHERE {inner}x.event_id IS NOT NULL{typed} GROUP BY x.event_type_id, x.event_id))")
            once_params = [*once_params, *typed_params]
    below, below_params = (" AND e.row_id < ?", [before_row]) if before_row is not None else ("", [])
    order = " ORDER BY e.row_id DESC" if newest_first else " ORDER BY e.row_id"
    page, page_params = (" LIMIT ?", [int(limit)]) if limit is not None else ("", [])
    sql = (f"SELECT {_select(names)} FROM {EVENT_ROWS} WHERE {where}e.row_id > ?{below}{clause}{once}{KEPT}"
           f"{order}{page}")
    return [_row(r, names) for r in conn.execute(sql, (*where_params, after_row, *below_params, *params,
                                                       *once_params, *page_params))]


def counted_rows(conn: sqlite3.Connection, row_ids) -> set:
    """Those of the rows `row_ids` whose size is the provider's count (`record_counts`)."""
    ids = sorted(set(row_ids))
    if not ids:
        return set()
    return {r for (r,) in conn.execute(f"SELECT row_id FROM events WHERE counted = 1 AND row_id IN "
                                       f"({','.join('?' * len(ids))})", ids)}


_identified = log_store.identified          # the events with these identifying properties, by the unique index


def uncounted(conn: sqlite3.Connection, properties: Optional[Dict[str, Any]], event_ids) -> List[str]:
    """Those of the events with these ids (and `properties`, as `record_counts` finds them) the provider
    has not counted yet."""
    ids = sorted({i for i in event_ids if isinstance(i, str)})
    where, values = _identified(conn, properties)
    out = []
    for start in range(0, len(ids), 500):                    # within SQLite's limit on parameters
        chunk = ids[start:start + 500]
        out += [i for (i,) in conn.execute(f"SELECT event_id FROM events WHERE {where}event_id IN "
                                           f"({','.join('?' * len(chunk))}) AND counted IS NULL",
                                           (*values, *chunk))]
    return out


def held(conn: sqlite3.Connection, type_ids: Iterable[int], upto: int) -> tuple:
    """(how many rows of `type_ids` are stored at or below `upto`, the sum of their row ids), by the type index alone --
    the interface's GroupStore.held."""
    ids = sorted(set(type_ids))
    if not ids:
        return 0, 0
    marks = ",".join("?" * len(ids))
    row = conn.execute(f"SELECT count(*), total(row_id) FROM events WHERE event_type_id IN ({marks}) AND row_id <= ?",
                       (*ids, upto)).fetchone()
    return int(row[0]), int(row[1])


def withdrawals(conn: sqlite3.Connection) -> tuple:
    """(how many events are withdrawn, the newest withdrawal's rowid): changed by every withdrawal and every one taken
    back again (a row deleted from `_withdrawn`) -- the interface's GroupStore.withdrawals."""
    row = conn.execute("SELECT count(*), coalesce(max(rowid), 0) FROM _withdrawn").fetchone()
    return int(row[0]), int(row[1])


def high_water(conn: sqlite3.Connection) -> int:
    """The highest row id stored in the group (whatever its properties); 0 when empty."""
    row = conn.execute("SELECT max(row_id) FROM events").fetchone()
    return row[0] or 0
