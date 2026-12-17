"""What the events carry: their TYPES -- each defined once (`register_type`), listed (`event_types`) -- and their
PROPERTIES: the group's columns for them, an event's values checked against what its type declares (the log's
`values`), and the SQL that matches rows by them, which events.py and reads.py write their statements with.

    event types  register_type (define one; its id if defined), register_types, event_types, has_type
    properties   Spec, spec (what each type declares), property_values, row_values (a made item's or a read's)
    SQL          columns_sql, same_sql, unset_is_empty, matching_sql (`match`, `differ`: the interface's GroupStore.rows)

The events side's writes -- types declared -- are the log's (lighthouse/core/log/store.py): made by the log service where
this process writes through one (log_writes.py), else here, by the same code, on the caller's connection.

What a property means is not known here: an event carries the values its type declares, each in its column, NULL when
unset. Two filters read them back (`matching_sql`): `match`, what a read with those properties sees -- the value, or
unset -- and `differ`, set to anything else.
"""

import sqlite3
from typing import Any, Dict, List, Optional, Tuple

from lighthouse.agents.context.interface import Event, EventType, Property, property_column
from lighthouse.agents.context.interface.event import PROPERTY_NAME
from lighthouse.core.log import store as log_store
from lighthouse.core.log.store import Spec  # noqa: F401 - the log's, as an insert checks events against it

from . import log_writes
from .schema import CONTEXT_PROPERTY_TABLES, follow, property_names, reads_index, writing


# ---------------------------------------------------------------- event types

def _type(event_type: EventType) -> dict:
    return {"name": event_type.name, "properties": [{"name": p.name, "required": bool(p.required),
                                                     "identifies": bool(p.identifies)} for p in event_type.properties]}


def register_type(conn: sqlite3.Connection, event_type: EventType) -> int:
    """Define `event_type` for the group and return its id. A name already
    defined keeps its id, and gains any property it did not declare yet. Each property declared gets its columns
    in each of the tables that carry them, the identity's index made again -- in one transaction, the log service's
    where this process writes through one (then the read log's index here, after: `schema.reads_index`).

    Raises:
        TypeError: `event_type` is not an EventType with a non-empty name,
            or a property of it is not a `Property` with a valid name.
    """
    if not isinstance(event_type, EventType) or not isinstance(event_type.name, str) or not event_type.name:
        raise TypeError(f"an event type must be an EventType with a name, not {event_type!r}")
    for p in event_type.properties:
        if not isinstance(p, Property) or not isinstance(p.name, str) or not PROPERTY_NAME.match(p.name):
            raise TypeError(f"event type {event_type.name!r}: a property must be a Property named with letters, "
                            f"digits and '_', not {p!r}")
    return register_types(conn, [event_type])[event_type.name]


def register_types(conn: sqlite3.Connection, event_types: List[EventType]) -> Dict[str, int]:
    """`register_type` of each, at once: {name: id}."""
    if not event_types:
        return {}
    known = _declared_already(conn, event_types)
    if known is not None:                            # nothing to declare: no write at all
        return known
    if log_writes.service() is not None:
        ids = log_writes.call("declare", db=log_writes.file_of(conn), types=[_type(t) for t in event_types],
                              also=list(CONTEXT_PROPERTY_TABLES))["types"]
        follow(conn)                                 # the properties it declared: the context side's columns, its index
        return ids
    with writing(conn):
        ids = log_store.declare(conn, [_type(t) for t in event_types], CONTEXT_PROPERTY_TABLES)
        reads_index(conn, property_names(conn))      # the read log's, if a property was added
    return ids


def _declared_already(conn: sqlite3.Connection, requested: List[EventType]) -> Optional[Dict[str, int]]:
    """{name: id} where every one of `event_types` is declared as it says already -- each property on it, identifying
    where it says so, and a column for it -- else None (something to declare)."""
    known = {t.name: t for t in event_types(conn)}
    columns = set(property_names(conn))
    ids = {}
    for t in requested:
        registered = known.get(t.name)
        if registered is None or registered.id is None:
            return None
        props = {p.name: p for p in registered.properties}
        if any(p.name not in props or (p.identifies and not props[p.name].identifies) or p.name not in columns
               for p in t.properties):
            return None
        ids[t.name] = registered.id
    return ids


def event_types(conn: sqlite3.Connection) -> List[EventType]:
    """Every declared type, including those with no properties, in declaration order."""
    types: Dict[int, str] = {}
    props: Dict[int, list] = {}
    for tid, name, prop, required, identifies in conn.execute(
            "SELECT t.event_type_id, t.name, p.name, p.required, p.identifies FROM event_types t "
            "LEFT JOIN event_type_properties p USING (event_type_id) ORDER BY t.event_type_id, p.rowid"):
        types[tid] = name
        if prop is not None:
            props.setdefault(tid, []).append(Property(prop, bool(required), bool(identifies)))
    return [EventType(name, tuple(props.get(tid, ())), id=tid) for tid, name in types.items()]


def has_type(conn: sqlite3.Connection, type_id: int) -> bool:
    return conn.execute("SELECT 1 FROM event_types WHERE event_type_id = ?", (type_id,)).fetchone() is not None


# ---------------------------------------------------------------- properties

def spec(conn: sqlite3.Connection) -> Spec:
    return log_store.spec(conn)


def property_values(event: Event, spec: Spec) -> tuple:
    """The event's properties in `spec.names`' order (None: unset), checked
    against what its type declares (the log's `values`).

    Raises:
        LookupError: its type is not in `spec`.
        ValueError: it lacks a property its type requires, or carries one
            its type does not declare.
        TypeError: its properties are not a dict of strings and numbers.
    """
    return log_store.values(spec, event.type_id, event.properties)


def row_values(conn: sqlite3.Connection, properties: Optional[Dict[str, Any]], what: str) -> tuple:
    """(the group's property names, `properties`' values in their order), for
    a made item or a read. A property the group has no column for may only be
    None."""
    names, said = property_names(conn), properties or {}
    wanted = {property_column(n) for n in names}
    if wanted and not all(wanted <= own_columns(conn, t) for t in CONTEXT_PROPERTY_TABLES):
        follow(conn)                                 # a property the log was given since: followed here first
    for name, value in said.items():
        if log_store._value(name, value) is not None and name not in names:
            raise ValueError(f"{what}: this gatherer has no property {name!r} (it has {', '.join(names) or 'none'})")
    return names, tuple(said.get(n) for n in names)


def own_columns(conn: sqlite3.Connection, table: str) -> set:
    """The columns of the context side's own `table` (main's): asked once a table at each made item or read recorded
    (`row_values`), never once for each property -- a context's build records many."""
    return {c[1] for c in conn.execute(f"PRAGMA main.table_info({table})")}


# ---------------------------------------------------------------- SQL by the properties

def columns_sql(names: List[str], alias: str = "") -> str:
    return "".join(f", {alias}{property_column(n)}" for n in names)


def same_sql(names: List[str], alias: str = "") -> str:
    """The SQL for "these properties are exactly these values (unset: '')",
    in the unique index's own terms, so it uses it; one ? per name."""
    return "".join(f"ifnull({alias}{property_column(n)}, '') = ? AND " for n in names)


def unset_is_empty(values) -> list:
    return ["" if v is None else v for v in values]


def matching_sql(names: List[str], alias: str, match: Optional[Dict[str, Any]], differ: Optional[Dict[str, Any]],
             unset_matches: bool) -> tuple:
    """(SQL conditions, each ending in AND, params) for `match` and `differ`
    (the interface's GroupStore.rows). A property the group has no column for
    is unset on every event."""
    parts, params = [], []
    for name, value in (match or {}).items():
        col = alias + property_column(name)
        if name not in names:
            parts.append("1" if value is None or unset_matches else "0")
        elif value is None:
            parts.append(f"{col} IS NULL")
        elif unset_matches:                        # the value, or unset: in the unique index's terms (`same_sql`), so
            parts.append(f"ifnull({col}, '') IN (?, '')")    # a channel's rows are found by it, not by reading them all
            params.append(value)
        else:                                      # the value: in the index's terms too, then the column itself (store.py's
            parts.append(f"ifnull({col}, '') = ? AND {col} = ?")   # `identified`), so a conversation's rows are
            params += [value, value]                               # found by its index, not by reading every row
            #                                                        of their types (sends.py's links: 26k of 8 GB)
    for name, value in (differ or {}).items():
        col = alias + property_column(name)
        if name not in names:
            parts.append("0")
        else:
            parts.append(f"({col} IS NOT NULL AND {col} IS NOT ?)")
            params.append(value)
    return "".join(f"{p} AND " for p in parts), params
