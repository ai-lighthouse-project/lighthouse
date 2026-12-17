"""Owner event uploads. The owner's outbox belongs in its durable local database, outside
the replaceable replica. Use one outbox per destination log. Enqueue in the transaction
that records the local change. A sender drains committed entries on its own connection.
The destination assigns positions in the same transaction that inserts the events.
"""
import hashlib
import json
import sqlite3
import threading
from typing import TYPE_CHECKING, Any, Dict, List

from lighthouse.utils import rpc

from . import read, store

if TYPE_CHECKING:
    from .log_client import Client
    from .service import Database

BATCH = read.BATCH
MAX_SEQUENCE = read.MAX_SEQUENCE


def serialized(event: Dict[str, Any]) -> str:
    """A complete, portable event. Keep payload key order (it is part of a model prompt)."""
    if not isinstance(event, dict) or not isinstance(event.get("type"), str) or not event["type"]:
        raise ValueError("a synced event needs its declared type name")
    if "payload" not in event or set(event) - {"type", "payload", "properties", "text", "tokens", "at", "id"}:
        raise ValueError("a synced event needs a complete payload and named event fields")
    if not isinstance(event.get("at"), str) or not event["at"]:
        raise ValueError("a synced event needs its creation time")
    if "id" in event and event["id"] is not None and not isinstance(event["id"], str):
        raise ValueError("an event id must be a string")
    if "properties" in event and not isinstance(event["properties"], dict):
        raise ValueError("event properties must be an object")
    body = dict(event, payload_json=json.dumps(event["payload"], ensure_ascii=False, allow_nan=False))
    del body["payload"]
    return json.dumps(body, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))


def check_instance(instance: str) -> None:
    if not isinstance(instance, str) or not instance or len(instance) > 128:
        raise ValueError("invalid origin instance")


class Outbox:
    def __init__(self, conn: sqlite3.Connection, instance: str, *, schema: str = "main"):
        check_instance(instance)
        if schema not in ("main", "log"):
            raise ValueError("expected the main or attached log database")
        self.table = schema + "._event_outbox"
        self.owner = schema + "._event_outbox_owner"
        self.conn, self.instance = conn, instance
        conn.execute(f"CREATE TABLE IF NOT EXISTS {self.table} (sequence INTEGER PRIMARY KEY AUTOINCREMENT, "
                     "event TEXT NOT NULL)")
        conn.execute(f"CREATE TABLE IF NOT EXISTS {self.owner} (singleton INTEGER PRIMARY KEY CHECK(singleton=1), "
                     "instance TEXT NOT NULL)")

    def enqueue(self, event: Dict[str, Any]) -> int:
        """Allocate an owner sequence. The caller commits or rolls back its local transaction."""
        if not self.conn.in_transaction:
            raise ValueError("enqueue needs an active local write transaction")
        event = dict(event)
        event.setdefault("at", store.now())
        serialized(event)
        self.conn.execute(f"INSERT OR IGNORE INTO {self.owner} VALUES (1, ?)", (self.instance,))
        self._check_owner()
        cur = self.conn.execute(f"INSERT INTO {self.table}(event) VALUES (?)",
                                (json.dumps(event, ensure_ascii=False, allow_nan=False),))
        assert cur.lastrowid is not None
        return cur.lastrowid

    def _check_owner(self) -> None:
        row = self.conn.execute(f"SELECT instance FROM {self.owner} WHERE singleton=1").fetchone()
        if row is not None and row[0] != self.instance:
            raise ValueError("outbox belongs to another instance")

    def send_batch(self, client: "Client", db: str) -> int:
        """Send the oldest committed batch. After an uncertain result, retry from the same outbox."""
        if self.conn.in_transaction:
            raise ValueError("send_batch needs a connection outside a transaction")
        batch = self.conn.execute(f"SELECT sequence, event FROM {self.table} ORDER BY sequence LIMIT ?",
                                  (BATCH,)).fetchall()
        if not batch:
            return 0
        self._check_owner()
        first, last = batch[0][0], batch[-1][0]
        if last - first + 1 != len(batch):
            raise ValueError("gap in local outbox")
        result = client.sync_events(db=db, instance=self.instance, first=first,
                                    events=[json.loads(raw) for _, raw in batch])
        if type(result["through"]) is not int or result["through"] != last:
            raise ValueError("server acknowledged a different sequence")
        with self.conn:
            self.conn.execute(f"DELETE FROM {self.table} WHERE sequence BETWEEN ? AND ?", (first, last))
        return len(batch)


def send_pending(outbox: Outbox, client: "Client", db: str, stopping: threading.Event, interval: float = 1.0) -> None:
    """Run on the sender thread with its own connection; permanent refusals surface with the batch still queued."""
    while not stopping.is_set():
        try:
            if outbox.send_batch(client, db):
                continue
        except (rpc.Lost, rpc.Unavailable, rpc.TimedOut):
            pass
        except rpc.Refused as exc:
            if not (exc.details.get("server_move") or exc.details.get("unavailable")):
                raise
        stopping.wait(interval)


def receive(writer: "Database", conn: sqlite3.Connection, req: dict):
    """Called inside a log writer savepoint. A retry neither inserts nor revives an event."""
    instance, first, events = req["instance"], req["first"], req["events"]
    check_instance(instance)
    if type(first) is not int or first < 1 or not isinstance(events, list) or not 1 <= len(events) <= BATCH:
        raise ValueError("expected a positive first sequence and 1 to 256 events")
    if first + len(events) - 1 > MAX_SEQUENCE:
        raise ValueError("origin sequence overflow")
    conn.execute("CREATE TABLE IF NOT EXISTS _event_sync (position INTEGER PRIMARY KEY AUTOINCREMENT, "
                 "instance TEXT NOT NULL, sequence INTEGER NOT NULL, digest TEXT NOT NULL, event_row INTEGER NOT NULL, "
                 "UNIQUE(instance, sequence))")
    conn.execute("CREATE INDEX IF NOT EXISTS _event_sync_row ON _event_sync(event_row)")
    through = conn.execute("SELECT max(sequence) FROM _event_sync WHERE instance=?", (instance,)).fetchone()[0] or 0
    if first > through + 1:
        raise ValueError(f"missing origin sequence {through + 1}")
    changes: List[dict] = []
    for seq, event in enumerate(events, first):
        digest = hashlib.sha256(serialized(event).encode()).hexdigest()
        if seq <= through:
            prior = conn.execute("SELECT digest FROM _event_sync WHERE instance=? AND sequence=?",
                                 (instance, seq)).fetchone()
            if not prior or prior[0] != digest:
                raise ValueError(f"origin sequence {seq} already identifies a different event")
            continue
        inserted, more = writer._insert(conn, {"events": [rows_named(conn, instance, event)]}, {})
        row = inserted["rows"][0]
        if row is None:  # The event's existing application-level id matched.
            spec = writer.spec
            assert spec is not None
            props = event.get("properties") or {}
            keys = store.unset_is_empty([props.get(n) for n in spec.identifying])
            row = conn.execute(f"SELECT row_id FROM events WHERE {store.same(spec.identifying)}event_id=?",
                               (*keys, event["id"])).fetchone()[0]
        conn.execute("INSERT INTO _event_sync(instance,sequence,digest,event_row) VALUES (?,?,?,?)",
                     (instance, seq, digest, row))
        changes.extend(more)
    return {"through": first + len(events) - 1}, changes


def rows_named(conn: sqlite3.Connection, instance: str, event: Dict[str, Any]) -> Dict[str, Any]:
    """`event` as it is stored here: a row its payload names by the origin's upload sequence of the event named
    (`row_sequence`, lighthouse/agents/context/store/owner.py's `portable`) is this log's row of that event -- uploaded
    before it, so received before it -- in its `row`, in its place among the payload's keys; the sequence dropped.
    The digest that tells an upload sent again is of the event as it was sent."""
    payload = event.get("payload")
    if not isinstance(payload, dict) or "row_sequence" not in payload:
        return event
    seq = payload["row_sequence"]
    got = conn.execute("SELECT event_row FROM _event_sync WHERE instance=? AND sequence=?",
                       (instance, seq)).fetchone() if type(seq) is int else None
    named = {k: v for k, v in payload.items() if k != "row_sequence"}
    if got is not None:
        named["row"] = got[0]
    return dict(event, payload=named)


def page(conn: sqlite3.Connection, after: int, limit: int) -> dict:
    return read.page(conn, after, limit, max_sequence=MAX_SEQUENCE, batch=BATCH)
