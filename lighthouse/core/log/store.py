"""The events side's writes (DESIGN.md, "Steps 16-21", 3.4: the store's events part -- events, types, properties,
_withdrawn, counts): what the log service runs, inside its group commits, and what a writer with no log service (ag
on its own) runs on its own connection. None of them begins or ends a transaction: the caller holds one, with the
write lock (BEGIN IMMEDIATE), for as long as it likes -- the service one for many requests, each in a savepoint.
Standard library only; nothing here knows what an event means.

    Spec, spec(conn)         the file's properties and types, as an insert checks events against them
    declare(conn, types, also)   types and their properties declared: event_types and event_type_properties, a column
                             p_<name> for each new property in events and in each of `also` (the other tables that carry
                             properties: the context side's, until step 21), the identity's index made again -> {name: id}
    values(spec, type_id, properties)   an event's property values in the spec's order, checked against its type
    stored(conn, spec, values, event_id)   whether that event is stored (the identity rule)
    revive(conn, spec, values, event_id)   its rows no longer withdrawn -> those rows
    insert_row(conn, names, row)   one row: (inserted_at, event_id, type_id, payload_json, tokens, text, *values)
    withdraw(conn, rows, read_id)  rows withdrawn -> how many were not already
    set_counts(conn, properties, counts)   the provider's counts of events by id (tokens, counted = 1) -> how many
    rough_tokens(text)       the count of an event its writer did not count (an app's record): its characters over 4
"""

import re
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from . import schema

PROPERTY_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
TABLE_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def rough_tokens(text: str) -> int:
    return (len(text or "") + 3) // 4


@dataclass
class Spec:
    """The file's properties, as an insert checks them: the columns there are, in order, and what each type declares.
    Loaded once (`spec`) and kept while no type is added."""
    names: List[str] = field(default_factory=list)
    types: Dict[int, Tuple[str, Dict[str, bool]]] = field(default_factory=dict)   # id -> (name, {property: required})
    identifying: List[str] = field(default_factory=list)   # those of `names` that are part of an event's identity
    by_name: Dict[str, int] = field(default_factory=dict)  # type name -> id


def declared(conn: sqlite3.Connection) -> Dict[int, List[Tuple[str, bool, bool]]]:
    """{type id: [(property, required, identifies)]}, in the order declared."""
    out: Dict[int, list] = {}
    for i, n, r, k in conn.execute("SELECT event_type_id, name, required, identifies FROM event_type_properties "
                                   "ORDER BY rowid"):
        out.setdefault(i, []).append((n, bool(r), bool(k)))
    return out


def spec(conn: sqlite3.Connection) -> Spec:
    props = declared(conn)
    types = {i: (n, {p: r for p, r, _ in props.get(i, ())}) for i, n in conn.execute(
        "SELECT event_type_id, name FROM event_types")}
    names = schema.property_names(conn)
    marked = {name for declared_props in props.values() for name, _, identifies in declared_props if identifies}
    return Spec(names, types, [name for name in names if name in marked],
                {name: i for i, (name, _) in types.items()})


def _checked(types: Sequence[dict]) -> List[Tuple[str, List[Tuple[str, bool, bool]]]]:
    """[(name, [(property, required, identifies)])] of types as declared: {"name", "properties": [{"name", "required"?,
    "identifies"?}]}. TypeError for one that is not."""
    out = []
    for t in types:
        if not isinstance(t, dict) or not isinstance(t.get("name"), str) or not t["name"]:
            raise TypeError(f"an event type must have a name, not {str(t)[:120]}")
        props = t.get("properties") or []
        if not isinstance(props, list):
            raise TypeError(f"event type {t['name']!r}: properties must be a list, not {str(props)[:120]}")
        got = []
        for p in props:
            name = p.get("name") if isinstance(p, dict) else None
            if not isinstance(name, str) or not PROPERTY_NAME.match(name):
                raise TypeError(f"event type {t['name']!r}: a property must be named with letters, digits and '_', "
                                f"not {str(p)[:120]}")
            got.append((name, bool(p.get("required")), bool(p.get("identifies"))))
        out.append((t["name"], got))
    return out


def shared_tables(conn: sqlite3.Connection, also: Sequence[str] = ()) -> List[str]:
    """The tables besides events a property's column goes in: those of `also` and of schema.SHARED_PROPERTY_TABLES the
    file has."""
    for table in also:
        if not TABLE_NAME.match(table):
            raise ValueError(f"not a table's name: {table!r}")
    tables = {n for (n,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    return [t for t in dict.fromkeys((*schema.SHARED_PROPERTY_TABLES, *also)) if t in tables and t != "events"]


def add_properties(conn: sqlite3.Connection, names: Iterable[str], also: Sequence[str] = ()) -> List[str]:
    """A column p_<name> in events, and in each of the other tables that carry them (`shared_tables`), for every one of
    `names` the file has none for yet -- those added, in order. The caller then makes the identity's index again
    (`declare` does)."""
    have = schema.property_names(conn)
    new = [n for n in dict.fromkeys(names) if n not in have]
    also = shared_tables(conn, also)
    for name in new:
        if not PROPERTY_NAME.match(name):
            raise TypeError(f"a property must be named with letters, digits and '_', not {name!r}")
        for table in ("events", *also):
            if schema.column(name) not in {c[1] for c in conn.execute(f"PRAGMA table_info({table})")}:
                schema.add_column(conn, table, schema.column(name))
    return new


def declare(conn: sqlite3.Connection, types: Sequence[dict], also: Sequence[str] = ()) -> Dict[str, int]:
    """Each type declared: a name defined already keeps its id and gains the properties it did not declare yet (one
    declared identifying since is from then on); each property gets its columns (`add_properties`), and the identity's
    index is made again where the types changed it. -> {name: its id}. Within the caller's transaction.

    Raises:
        TypeError: a type or a property that is not one.
        schema.OutdatedDatabase: the events stored break the identity the types now declare.
    """
    checked = _checked(types)
    add_properties(conn, [p for _, props in checked for p, _, _ in props], also)
    ids = {}
    for name, props in checked:
        conn.execute("INSERT INTO event_types (name, created_at) VALUES (?, ?) ON CONFLICT (name) DO NOTHING",
                     (name, now()))
        type_id = conn.execute("SELECT event_type_id FROM event_types WHERE name = ?", (name,)).fetchone()[0]
        conn.executemany("INSERT INTO event_type_properties (event_type_id, name, required, identifies) "
                         "VALUES (?, ?, ?, ?) ON CONFLICT DO UPDATE SET identifies = "
                         "max(identifies, excluded.identifies)",        # declared identifying since: it is
                         [(type_id, p, int(r), int(k)) for p, r, k in props])
        ids[name] = type_id
    schema.events_index(conn)                       # the identity, if these types changed it
    return ids


def _value(name: str, value: Any) -> Any:
    if value is not None and (isinstance(value, bool) or not isinstance(value, (str, int, float))):
        raise TypeError(f"property {name!r} must be a string or a number, not {value!r}")
    return value


def values(sp: Spec, type_id: Any, properties: Optional[Dict[str, Any]]) -> tuple:
    """The event's properties in `sp.names`' order (None: unset), checked against what its type declares.

    Raises:
        LookupError: its type is not in `sp`.
        ValueError: it lacks a property its type requires, or carries one its type does not declare.
        TypeError: its properties are not a dict of strings and numbers.
    """
    given = properties or {}
    if not isinstance(given, dict):
        raise TypeError(f"an event's properties must be a dict, not {given!r}")
    if type_id not in sp.types:
        raise LookupError(f"no event type with id {type_id!r} in this gatherer; define it with init or add_event_type "
                          f"first")
    type_name, declared_ = sp.types[type_id]
    for name, value in given.items():
        if _value(name, value) is not None and name not in declared_:
            raise ValueError(f"event type {type_name!r} declares no property {name!r}"
                             f" (it declares {', '.join(declared_) or 'none'})")
    for name, required in declared_.items():
        if required and given.get(name) is None:
            raise ValueError(f"event type {type_name!r} requires the property {name!r}")
    return tuple(given.get(n) for n in sp.names)


def same(names: List[str], alias: str = "") -> str:
    """The SQL for "these properties are exactly these values (unset: '')", in the unique index's own terms, so it uses
    it; one ? per name."""
    return "".join(f"ifnull({alias}{schema.column(n)}, '') = ? AND " for n in names)


def unset_is_empty(vals) -> list:
    return ["" if v is None else v for v in vals]


def _keyed(sp: Spec, vals: tuple) -> list:
    return unset_is_empty([v for n, v in zip(sp.names, vals) if n in sp.identifying])


def stored(conn: sqlite3.Connection, sp: Spec, vals: tuple, event_id: str) -> bool:
    """Whether an event with this id and these identifying properties (of `vals`, in `sp.names`' order) is stored: the
    same event, whatever its other properties."""
    return conn.execute(f"SELECT 1 FROM events WHERE {same(sp.identifying)}event_id = ?",
                        (*_keyed(sp, vals), event_id)).fetchone() is not None


def stored_indexes(conn: sqlite3.Connection, sp: Spec, events: Iterable[Tuple[tuple, Optional[str]]]) -> set[int]:
    """Positions of previously stored events in a submitted history, using the identity index in batches."""
    groups: Dict[tuple, Dict[str, List[int]]] = {}
    for index, (values_, event_id) in enumerate(events):
        if event_id:
            ids = groups.setdefault(tuple(_keyed(sp, values_)), {})
            ids.setdefault(event_id, []).append(index)
    found: set[int] = set()
    for key, positions in groups.items():
        ids_to_check = list(positions)
        for start in range(0, len(ids_to_check), 500):
            chunk = ids_to_check[start:start + 500]
            sql = f"SELECT event_id FROM events WHERE {same(sp.identifying)}event_id IN ({','.join('?' * len(chunk))})"
            for (event_id,) in conn.execute(sql, (*key, *chunk)):
                found.update(positions[event_id])
    return found


def withdrawn_rows(conn: sqlite3.Connection, sp: Spec, vals: tuple, event_id: str) -> List[int]:
    """The rows of that event that are withdrawn."""
    return [r for (r,) in conn.execute(
        f"SELECT w.row_id FROM _withdrawn w JOIN events e ON e.row_id = w.row_id WHERE {same(sp.identifying, 'e.')}"
        "e.event_id = ?", (*_keyed(sp, vals), event_id))]


def revive(conn: sqlite3.Connection, sp: Spec, vals: tuple, event_id: str) -> List[int]:
    """An event the harness sends again, already stored: its rows no longer withdrawn, if they were. Those rows."""
    back = withdrawn_rows(conn, sp, vals, event_id)
    if back:
        conn.executemany("DELETE FROM _withdrawn WHERE row_id = ?", [(r,) for r in back])
    return back


def insert_sql(names: List[str], *, explicit_id: bool = False) -> str:
    cols = "".join(f", {schema.column(n)}" for n in names)
    key, value = ("row_id, ", "?, ") if explicit_id else ("", "")
    return (f"INSERT INTO events ({key}inserted_at, event_id, event_type_id, payload_json, tokens, text{cols}) "
            f"VALUES ({value}?, ?, ?, ?, ?, ?{', ?' * len(names)}) ON CONFLICT DO NOTHING RETURNING row_id")


def has_type(conn: sqlite3.Connection, type_id: int) -> bool:
    return conn.execute("SELECT 1 FROM event_types WHERE event_type_id = ?", (type_id,)).fetchone() is not None


def insert_row(conn: sqlite3.Connection, names: List[str], row: tuple) -> Optional[int]:
    """One row (`insert_sql`'s values: inserted_at, event_id, type id, payload JSON, tokens, text, then the properties in
    `names`' order) -> its row id, or None where it was stored already (the identity rule).

    Raises:
        LookupError: no event type with that id.
    """
    try:
        found = conn.execute(insert_sql(names), row).fetchone()
    except sqlite3.IntegrityError as exc:
        if "FOREIGN KEY" in str(exc) and not has_type(conn, row[2]):
            raise LookupError(f"no event type with id {row[2]!r} in this gatherer; define it with init or "
                              f"add_event_type first") from exc
        raise
    return found[0] if found else None


def withdraw(conn: sqlite3.Connection, row_ids: Iterable[int], read_id: Optional[int] = None) -> int:
    """Withdraw these events (the `_withdrawn` table): the harness took them back. How many were not already."""
    ids = sorted({r for r in row_ids if isinstance(r, int) and not isinstance(r, bool)})
    # (the rows it inserted, by its own count: total_changes would count a trigger's rows too -- the changes
    # recorded for copies, step 45)
    cur = conn.executemany("INSERT INTO _withdrawn (row_id, withdrawn_at, read_id) SELECT ?, ?, ? "
                           "WHERE EXISTS (SELECT 1 FROM events WHERE row_id = ?) ON CONFLICT DO NOTHING",
                           [(r, now(), read_id, r) for r in ids])
    return max(cur.rowcount, 0) if ids else 0


def identified(conn: sqlite3.Connection, properties: Optional[Dict[str, Any]]) -> Tuple[str, list]:
    """(SQL conditions, each ending in AND, params) for the events with these identifying `properties` (those given),
    in the unique index's own terms -- `ifnull(<column>, '') = ?`, then the column itself, so a NULL is not taken for
    '' -- so that an event looked for by its id is found through `events_id`, not by reading every row: a statement that
    reads them all inside a write holds the database's write lock for as long as that takes."""
    names = [n for n in schema.identifying_names(conn) if properties and n in properties]
    parts = "".join(f"ifnull({schema.column(n)}, '') = ? AND {schema.column(n)} = ? AND " for n in names)
    return parts, [v for n in names for v in (properties[n], properties[n])]


def set_counts(conn: sqlite3.Connection, properties: Optional[Dict[str, Any]], counts: Dict[str, int]) -> int:
    """The provider's counts of the events with these ids (and `properties`, as `identified` finds them): their tokens,
    marked counted. How many rows were found."""
    where, vals = identified(conn, properties)
    found = 0
    for event_id, tokens in counts.items():
        found += conn.execute(f"UPDATE events SET tokens = ?, counted = 1 WHERE {where}event_id = ?",
                              (tokens, *vals, event_id)).rowcount
    return found
