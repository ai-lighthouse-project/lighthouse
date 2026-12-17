"""Log RPC reads shared by the server and a copy of its log."""
import sqlite3
from typing import Any, Callable

from . import query, schema

BATCH = 256
MAX_SEQUENCE = (1 << 63) - 1


class Refused(Exception):
    """A request that is not one, or names what is not there: answered {"error"}."""


def _body(conn: sqlite3.Connection, req: dict[str, Any]) -> dict[str, Any]:
    row = req.get("row")
    if not isinstance(row, int):
        raise Refused("no row")
    names = schema.property_names(conn)
    r = conn.execute("SELECT e.row_id, t.name, e.event_id, e.payload_json, e.text, e.tokens, e.inserted_at"
                     + "".join(f", e.{schema.column(n)}" for n in names)
                     + " FROM events e JOIN event_types t ON t.event_type_id = e.event_type_id WHERE e.row_id = ?",
                     (row,)).fetchone()
    if r is None:
        raise Refused(f"no row {row}")
    return {"row": r[0], "type": r[1], "event_id": r[2], "payload_json": r[3], "text": r[4], "tokens": r[5],
            "inserted_at": r[6], "properties": {n: v for n, v in zip(names, r[7:]) if v is not None}}


def _query(conn: sqlite3.Connection, req: dict[str, Any]) -> dict[str, Any]:
    after = req.get("after")
    limit = req.get("limit")
    types = req.get("types") if isinstance(req.get("types"), list) else None
    match = req.get("match") if isinstance(req.get("match"), dict) else None
    rows = query.rows(conn, after=after if isinstance(after, int) else 0, types=types, match=match,
                      limit=min(limit, 5000) if isinstance(limit, int) and limit > 0 else 500,
                      withdrawn=bool(req.get("withdrawn")))
    return {"rows": rows}


def page(conn: sqlite3.Connection, after: int, limit: int, *,
         max_sequence: int = MAX_SEQUENCE, batch: int = BATCH) -> dict[str, Any]:
    if type(after) is not int or not 0 <= after <= max_sequence or type(limit) is not int or not 1 <= limit <= batch:
        raise ValueError("invalid sync cursor or page size")
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='_event_sync'").fetchone():
        return {"entries": []}
    rows = conn.execute("SELECT position, instance, sequence, event_row FROM _event_sync "
                        "WHERE position > ? ORDER BY position LIMIT ?", (after, limit))
    return {"entries": [dict(position=p, instance=i, sequence=s, row=r) for p, i, s, r in rows]}


def answer(conn: sqlite3.Connection, op: str, req: dict[str, Any], *,
           read_page: Callable[[sqlite3.Connection, int, int], dict[str, Any]] = page) -> dict[str, Any]:
    """Answer a log read against the supplied SQLite connection."""
    if op == "synced_events":
        return read_page(conn, req["after"], req["limit"])
    return _body(conn, req) if op == "body" else _query(conn, req)
