"""The writable history of a context worker on a copy. Its files live outside
the replica, which the copy service can replace while this worker is offline.
"""
import fcntl
import json
import os
import sqlite3
import tempfile
import threading
import uuid
from contextlib import closing
from pathlib import Path
from typing import Any, Callable, Dict, List

from lighthouse.core import home as homes
from lighthouse.core.db import changes
from lighthouse.core.db.overlay import Writes
from lighthouse.core.log import schema as log_schema
from lighthouse.core.log import store as log_store
from lighthouse.core.log.sync import Outbox


def folder(home: str) -> Path:
    from lighthouse.core.db.copy import context_owner_folder
    return context_owner_folder(home)


def active_log(home: str) -> bool:
    return homes.copied(home) and (folder(home) / "current").is_dir()


def readonly(path: Path | str) -> sqlite3.Connection:
    return sqlite3.connect(Path(path).absolute().as_uri() + "?mode=ro", uri=True, timeout=8)


def seed(home: str, *, check: bool = True) -> Path:
    """Publish both local snapshots together. A crash cannot publish half an initialization."""
    from . import owner_scope
    root = folder(home)
    path = root / "current"
    if path.is_dir():
        if check:
            owner_scope.check(home)
        return path
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with open(root / "initialize.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not path.is_dir():
            _seed_pair(home, root, path)
    if check:
        owner_scope.check(home)
    return path


def _seed_pair(home: str, root: Path, path: Path) -> None:
    with tempfile.TemporaryDirectory(dir=root) as temp:
        pair = Path(temp, "pair")
        pair.mkdir()
        referenced = 0
        for name, source in (("context.db", homes.context_db(home)), ("log.db", homes.log_db(home))):
            with closing(readonly(source)) as replica, closing(sqlite3.connect(pair / name)) as dest:
                replica.execute("BEGIN")
                replica.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone()
                replica.backup(dest)
                pos = changes.held(dest)
                if not pos:
                    raise sqlite3.OperationalError(f"{name} has no local replica yet")
                if name == "log.db":
                    log_schema.create(dest)
                    high = dest.execute("SELECT coalesce(max(row_id),0) FROM events").fetchone()[0]
                    dest.execute("CREATE TABLE _owner_position (seed INTEGER, through INTEGER, instance TEXT)")
                    dest.execute("INSERT INTO _owner_position VALUES (?,?,?)", (max(high, referenced), high, uuid.uuid4().hex))
                    dest.execute("CREATE TABLE _owner_metadata (seq INTEGER, inode TEXT,wait_for INTEGER)")
                    from .owner_scope import identity
                    dest.execute("INSERT INTO _owner_metadata VALUES (?,?,0)", (pos["seq"], str(identity(source))))
                    dest.execute("CREATE TABLE _owner_events (local INTEGER PRIMARY KEY, seq INTEGER UNIQUE, server INTEGER UNIQUE)")
                    Outbox(dest, dest.execute("SELECT instance FROM _owner_position").fetchone()[0])
                    dest.commit()
                else:
                    for table, column in (("_reads","row_id"), ("_stays","row_id"), ("_boundaries","row_id"),
                                          ("cleaned_messages","row_id"), ("tasks","last_row"), ("_builds","through_row")):
                        if column in {r[1] for r in dest.execute(f"PRAGMA table_info({table})")}:
                            referenced = max(referenced, dest.execute(f"SELECT coalesce(max({column}),0) FROM {table}").fetchone()[0])
                    dest.execute("CREATE TABLE _owner_channels (channel TEXT PRIMARY KEY)")
                    dest.execute("CREATE TABLE _owner_foreign_builds (server INTEGER PRIMARY KEY, local INTEGER UNIQUE)")
                    dest.execute("CREATE TABLE _owner_policy_cursor (at TEXT)")
                    dest.execute("CREATE TABLE _owner_seed (kind TEXT PRIMARY KEY, high INTEGER)")
                    for kind, table, key in (("read", "_reads", "read_id"), ("build", "_builds", "build_id")):
                        exists = dest.execute("SELECT 1 FROM sqlite_master WHERE name=?", (table,)).fetchone()
                        high = dest.execute(f"SELECT coalesce(max({key}),0) FROM {table}").fetchone()[0] if exists else 0
                        dest.execute("INSERT INTO _owner_seed VALUES (?,?)", (kind, high))
                    dest.commit()
                    dest.execute("CREATE TABLE _owner_reads (local INTEGER PRIMARY KEY, grp TEXT, packet TEXT, server INTEGER)")
                dest.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        os.rename(pair, path)


class Connection(sqlite3.Connection):
    """A local policy connection. Events and their upload sequence commit to the same log file."""
    def insert_event(self, names, row, fixed_id=None):
        # Keep local ids stable across scope pruning. The mapping outlives a removed payload.
        from lighthouse.core.log.store import insert_sql
        if not self.in_transaction:
            self.execute("BEGIN IMMEDIATE")
        if fixed_id is None:
            fixed_id = self.execute("SELECT max(seed,coalesce((SELECT max(local) FROM log._owner_events),0)) + 1 "
                                    "FROM log._owner_position").fetchone()[0]
        sql = insert_sql(names, explicit_id=True)
        got = self.execute(sql, (fixed_id, *row)).fetchone()
        return got[0] if got else None

    def next_read(self):
        # Local read handles use the upper half of JavaScript's exact positive integer range.
        # The server assigns its own compact id. Receipts bind the two namespaces.
        return self.execute("SELECT max(4503599627370496,high,coalesce((SELECT max(local) FROM _owner_reads),0),"
                            "coalesce((SELECT max(read_id) FROM _reads),0),coalesce((SELECT max(local) FROM _owner_foreign_reads),0))+1 "
                            "FROM _owner_seed WHERE kind='read'").fetchone()[0]

    def enqueue_read(self, read_id, group, properties):
        """Keep the read and its ownership in the enclosing write transaction."""
        self.execute("INSERT INTO _owner_reads(local,grp) VALUES (?,?)", (read_id, group))
        self.execute("INSERT OR IGNORE INTO _owner_channels VALUES (?)", ((properties or {}).get("channel") or "",))

    def enqueue_event(self, row, event):
        seq = self.outbox.enqueue(portable(self, event))
        self.execute("INSERT INTO log._owner_events(local,seq) VALUES (?,?)", (row, seq))


#: The events whose payload names another event by its row ({..., "row": n}): `chat_stored`, a send linked to the
#: message it was stored as (lighthouse/agents/context/sends.py).
NAMES_A_ROW = frozenset({"chat_stored"})


def portable(conn: sqlite3.Connection, event: Dict[str, Any]) -> Dict[str, Any]:
    """`event` as it is uploaded: a row its payload names (NAMES_A_ROW) is this history's own, which the server numbers
    otherwise -- in the server's events it is the server's row of the event named, where that is known here (one
    from the server, or one of ours whose upload is acknowledged); else that event's upload sequence besides
    (`row_sequence`), which the server puts its own row for (lighthouse/core/log/sync.py's `receive`: the event named was
    uploaded before this one). A row of the history this one was seeded with is the server's already. What this
    history stores is as it was: its own readers read its own rows."""
    payload = event.get("payload")
    if event.get("type") not in NAMES_A_ROW or not isinstance(payload, dict) or type(payload.get("row")) is not int:
        return event
    named = conn.execute("SELECT seq, server FROM log._owner_events WHERE local=?", (payload["row"],)).fetchone()
    if named is None:
        return event
    seq, server = named
    if server is not None:
        return dict(event, payload=dict(payload, row=server))
    if seq is not None:
        return dict(event, payload=dict(payload, row_sequence=seq))
    return event


def expect(conn: sqlite3.Connection, want: Dict[str, Any], values: List[Any]) -> None:
    """What an insert expects of this copy's history (context.json's `insert_expected`), read on the connection that
    writes it -- inside its write transaction, what is checked is what is written to: a membership change is a write
    of the same file. The history itself (this copy's folder and the id it was made with: one made again has
    another); and the copy's membership as the history holds it: its scope, and -- where the caller found its
    conversation listed -- one of the conversation's `values` (its identifying properties') listed still.
    rpc.Refused, {"expectation": which}, for the first that does not hold. A precondition its caller asks for: it
    grants nothing."""
    from lighthouse.utils import rpc

    def no(which: str, words: str) -> None:
        raise rpc.Refused(f"what this insert expects no longer holds here: {words}", {"expectation": which})
    made = conn.execute("SELECT instance FROM log._owner_position").fetchone()
    root = getattr(conn, "owner_root", None)
    if not made or root is None or want.get("history") != f"{Path(root).name}:{made[0]}":
        no("history", "this is not the copy of the home's data, or not the history of it, that was checked")
    try:
        held = conn.execute("SELECT scope, channels FROM log." + changes.POSITION).fetchone()
        channels = json.loads(held[1]) if held and isinstance(held[1], str) else None
    except (sqlite3.OperationalError, ValueError):
        no("scope", "this copy's membership cannot be read")
        return
    if not held or not isinstance(held[0], str) or not held[0]:
        no("scope", "this copy's membership is missing")
        return
    scope = held[0]
    if scope != want.get("scope"):
        no("scope", "this copy's membership changed")
    if scope != "whole":
        if not isinstance(channels, list) or any(not isinstance(v, str) for v in channels):
            no("scope", "this copy's channels cannot be read")
            return
        if bool(set(values) & set(channels)) != want.get("listed"):
            no("listed", "this copy's listing of its conversation changed")


def discard_barrier(conn: Connection, channel: str) -> str | None:
    """The receipt id this history fenced the channel for, if a discard was prepared."""
    if conn.execute("SELECT 1 FROM log.sqlite_master WHERE name='_owner_discard_barriers'").fetchone() is None:
        return None
    row = conn.execute("SELECT receipt FROM log._owner_discard_barriers WHERE channel=?", (channel,)).fetchone()
    return str(row[0]) if row else None


def seal_discard(conn: Connection, channel: str, receipt: str) -> None:
    """The guarded insert has already taken the write lock and checked this channel."""
    conn.execute("CREATE TABLE IF NOT EXISTS log._owner_discard_barriers "
                 "(channel TEXT PRIMARY KEY, receipt TEXT NOT NULL)")
    conn.execute("INSERT OR IGNORE INTO log._owner_discard_barriers VALUES (?,?)", (channel, receipt))


def clear_discard(conn: Connection, channel: str, receipt: str) -> None:
    """Lift only the barrier for the operation whose rejection the server confirmed."""
    if discard_barrier(conn, channel) == receipt:
        conn.execute("DELETE FROM log._owner_discard_barriers WHERE channel=? AND receipt=?", (channel, receipt))


def connect(home: str, *, check: bool = True) -> Connection:
    path = seed(home, check=check)
    conn = sqlite3.connect(path / "context.db", factory=Connection, timeout=8)
    try:
        conn.owner_root = path.parent
        conn.execute("ATTACH DATABASE ? AS log", (str(path / "log.db"),))
        conn.execute("PRAGMA foreign_keys=ON")
        # The outbox tables must be in the log, beside the event they describe.
        instance = conn.execute("SELECT instance FROM log._owner_position").fetchone()[0]
        conn.outbox = Outbox(conn, instance, schema="log")
        conn.execute("CREATE INDEX IF NOT EXISTS _owner_reads_server ON _owner_reads(server)")
        conn.execute("CREATE TABLE IF NOT EXISTS _owner_foreign_reads (server INTEGER PRIMARY KEY, local INTEGER UNIQUE)")
        conn.execute("CREATE TABLE IF NOT EXISTS log._owner_origins "
                     "(local INTEGER PRIMARY KEY, instance TEXT NOT NULL, sequence INTEGER NOT NULL)")
        return conn
    except BaseException:
        conn.close()
        raise


def owns_read(home: str, read_id: int) -> bool:
    if not homes.copied(home):
        return False
    path = folder(home) / "current" / "context.db"
    if not path.exists():
        return False
    with closing(readonly(path)) as conn:
        return bool(conn.execute("SELECT 1 FROM _owner_reads WHERE local=?", (read_id,)).fetchone())


def apply_measurements(home: str, counts: list[tuple[int, int, str]]) -> None:
    """Copy acknowledged counts into the local working history before retiring their overlay."""
    if not counts or not active_log(home):
        return
    from . import owner_scope

    owner_scope.check(home)
    path = (folder(home) / "current" / "context.db").as_uri() + "?mode=rw"
    with closing(sqlite3.connect(path, uri=True, timeout=8)) as conn, conn:
        if conn.execute("SELECT 1 FROM sqlite_master WHERE name='_reads'").fetchone():
            conn.executemany("UPDATE _reads SET real_tokens=? WHERE read_id=? AND read_at=?", counts)


def declarations(conn):
    from .properties import _type, event_types
    return [_type(t) for t in event_types(conn)]


def receive_events(home, local):
    """Bring new rows of the scoped replica into local insertion order. Link our
    own uploads by receipt, including events without an application id."""
    with closing(readonly(homes.log_db(home))) as replica:
        replica.execute("BEGIN")
        seed_row, through, instance = local.execute("SELECT * FROM log._owner_position").fetchone()
        columns = log_schema.property_names(replica)
        fields = "".join(',e."' + log_schema.column(n) + '"' for n in columns)
        entries = replica.execute(
            "SELECT e.row_id,t.name,e.inserted_at,e.event_id,e.payload_json,e.tokens,e.text,e.counted" + fields +
            " FROM events e JOIN event_types t USING(event_type_id) WHERE e.row_id>? ORDER BY e.row_id LIMIT 256",
            (through,)).fetchall()
        if not entries:
            return 0
        receipts = {}
        if replica.execute("SELECT 1 FROM sqlite_master WHERE name='_event_sync'").fetchone():
            for remote, origin, seq in replica.execute("SELECT event_row,instance,sequence FROM _event_sync "
                                                       "WHERE event_row>? AND event_row<=?", (through, entries[-1][0])):
                if remote not in receipts or origin == instance:
                    receipts[remote] = (origin, seq)
        # Schema changes and a paged copy can deliver an event before its receipt.
        # Defer only an anonymous event that could actually be an echo of a local write.
        if any(e[3] is None and e[0] not in receipts for e in entries):
            waiting = set(local.execute("SELECT e.inserted_at,e.payload_json FROM log._owner_events m "
                                        "JOIN events e ON e.row_id=m.local WHERE m.seq IS NOT NULL AND m.server IS NULL "
                                        "AND e.event_id IS NULL"))
            for index, entry in enumerate(entries):
                if entry[3] is None and entry[0] not in receipts and (entry[2], entry[4]) in waiting:
                    entries = entries[:index]
                    break
            if not entries:
                return 0
        from . import owner_scope
        from .schema import CONTEXT_PROPERTY_TABLES
        with local:
            local.execute("BEGIN IMMEDIATE")
            owner_scope.check_import(local, replica)
            if local.execute("SELECT through FROM log._owner_position").fetchone()[0] != through:
                return 0
            log_store.declare(local, declarations(replica), CONTEXT_PROPERTY_TABLES)
            spec = log_store.spec(local)
            for server_id, name, at, eid, raw, tokens, text, counted, *values in entries:
                origin, seq = receipts.get(server_id, (None, None))
                known = local.execute("SELECT local FROM log._owner_events WHERE server=? OR seq=?",
                                      (server_id, seq if origin == instance else None)).fetchone()
                if server_id <= seed_row and local.execute("SELECT 1 FROM events WHERE row_id=?", (server_id,)).fetchone():
                    continue
                if known and local.execute("SELECT 1 FROM events WHERE row_id=?", (known[0],)).fetchone():
                    local_id = known[0]
                else:
                    props = dict(zip(columns, values))
                    vals = tuple(props.get(n) for n in spec.names)
                    fixed = server_id if server_id <= seed_row else known[0] if known else None
                    local_id = local.insert_event(spec.names, (at, eid, spec.by_name[name], raw, tokens, text, *vals), fixed)
                    if local_id is None:
                        keys = log_store.unset_is_empty([props.get(n) for n in spec.identifying])
                        local_id = local.execute(f"SELECT row_id FROM events WHERE {log_store.same(spec.identifying)}event_id=?",
                                                 (*keys, eid)).fetchone()[0]
                local.execute("INSERT INTO log._owner_events(local,server) VALUES (?,?) "
                              "ON CONFLICT(local) DO UPDATE SET server=excluded.server", (local_id, server_id))
                if origin is not None:
                    local.execute("INSERT OR IGNORE INTO log._owner_origins VALUES (?,?,?)", (local_id, origin, seq))
                if counted:
                    local.execute("UPDATE events SET tokens=?, counted=1 WHERE row_id=?", (tokens, local_id))
                withdrawn = replica.execute("SELECT withdrawn_at FROM _withdrawn WHERE row_id=?", (server_id,)).fetchone()
                if withdrawn:
                    local.execute("INSERT OR IGNORE INTO _withdrawn(row_id,withdrawn_at) VALUES (?,?)",
                                  (local_id, withdrawn[0]))
            local.execute("UPDATE log._owner_position SET through=?", (entries[-1][0],))
        return len(entries)


def receive_receipts(home, local):
    """Receipts can arrive on a different copy page than their events, including pre-upgrade events."""
    from . import owner_scope
    with closing(readonly(homes.log_db(home))) as replica:
        replica.execute("BEGIN")
        if not replica.execute("SELECT 1 FROM sqlite_master WHERE name='_event_sync'").fetchone():
            return 0
        local.execute("CREATE TABLE IF NOT EXISTS log._owner_receipt_cursor (position INTEGER NOT NULL)")
        after = local.execute("SELECT position FROM log._owner_receipt_cursor").fetchone()
        batch = replica.execute("SELECT position,event_row,instance,sequence FROM _event_sync "
                                "WHERE position>? ORDER BY position LIMIT 256", (after[0] if after else 0,)).fetchall()
        if not batch:
            return 0
        with local:
            local.execute("BEGIN IMMEDIATE")
            owner_scope.check_import(local, replica)
            seed, _, mine = local.execute("SELECT * FROM log._owner_position").fetchone()
            last = None
            for position, remote, origin, seq in batch:
                match = local.execute("SELECT local FROM log._owner_events WHERE server=? OR seq=?",
                                      (remote, seq if mine == origin else None)).fetchone()
                if match is None and remote > seed:
                    break  # The event importer has yet to allocate the local row.
                row = match[0] if match else remote
                if mine == origin:
                    local.execute("UPDATE log._owner_events SET server=? WHERE seq=? AND server IS NULL", (remote, seq))
                local.execute("INSERT OR IGNORE INTO log._owner_origins VALUES (?,?,?)", (row, origin, seq))
                last = position
            if last is None:
                return 0
            local.execute("DELETE FROM log._owner_receipt_cursor")
            local.execute("INSERT INTO log._owner_receipt_cursor VALUES (?)", (last,))
            return 1


def _row(conn, table, key, value):
    cur = conn.execute(f"SELECT * FROM {table} WHERE {key}=?", (value,))
    row = cur.fetchone()
    if row is None:
        raise LookupError(f"missing {table} record {value}")
    return dict(zip((c[0] for c in cur.description), row))


def _insert(conn, table, fields):
    columns = ", ".join('"' + c.replace('"', '""') + '"' for c in fields)
    marks = ", ".join("?" for _ in fields)
    return conn.execute(f"INSERT INTO {table} ({columns}) VALUES ({marks})", tuple(fields.values())).lastrowid


def read_packet(conn, read_id):
    from . import reads
    record = _row(conn, "_reads", "read_id", read_id)
    refs = reads.read_items(conn, read_id)
    parts = [_row(conn, "_preambles", "preamble_id", i) for i in set(json.loads(record["preamble_json"] or "[]"))]
    made = [_row(conn, "_made_items", "made_id", i) for i in {m for _, m in refs if m is not None}]
    return record, refs, parts, made


def write_read(dest, record, refs, parts, made, events, group, *, read_id=None):
    """Store exactly the source item's order. Event rows are translated individually."""
    from . import reads

    def shared(table, key, row):
        row = dict(row)
        row.pop(key)
        prior = dest.execute(f"SELECT {key} FROM {table} WHERE sha=?", (row["sha"],)).fetchone()
        return prior[0] if prior else _insert(dest, table, row)
    mids = {row["made_id"]: shared("_made_items", "made_id", row) for row in made}
    pids = {row["preamble_id"]: shared("_preambles", "preamble_id", row) for row in parts}
    record["read_id"] = read_id
    record.pop("context_id")
    record["row_id"] = events[record["row_id"]] if record["row_id"] is not None else None
    if record["preamble_json"]:
        record["preamble_json"] = json.dumps([pids[i] for i in json.loads(record["preamble_json"])])
    target = _insert(dest, "_reads", record)
    ctx = dest.execute("SELECT context_id FROM _reads WHERE read_id=?", (target,)).fetchone()[0]
    if record["manager"] != reads.GAP:
        reads.log_items(dest, ctx, target, [(events[i] if i is not None else None, mids[m] if m is not None else None) for i, m in refs])
        if group is not None:
            dest.execute("INSERT OR IGNORE INTO _group_policies VALUES (?,?,?)", (group, record["manager"], target))
    return target


def upload_read(local, server, instance, seed_row, queued):
    """Project the exact ordered items the owner sent. The receipt commits in the
    same transaction as the read, so losing the answer cannot duplicate it."""
    from . import owner_updates
    read_id, group = queued
    local.execute("BEGIN")
    try:
        frozen = local.execute("SELECT packet FROM _owner_reads WHERE local=?", (read_id,)).fetchone()[0]
        record, refs, parts, made = json.loads(frozen) if frozen is not None else read_packet(local, read_id)
    finally:
        local.rollback()
    event_ids = {i for i, _ in refs if i is not None}
    if record["row_id"] is not None:
        event_ids.add(record["row_id"])
    events = owner_updates.event_ids(local, server, event_ids, seed_row, instance)
    with server:
        server.execute("BEGIN IMMEDIATE")
        prior = server.execute("SELECT read_id FROM _context_owner_receipts WHERE instance=? AND local=?",
                               (instance, read_id)).fetchone()
        if prior:
            target = prior[0]
            server.execute("UPDATE _reads SET real_tokens=?,sent_tokens=? WHERE read_id=?",
                           (record["real_tokens"], record["sent_tokens"], target))
        else:
            if record["manager"] == "proactive_context_manager" and str(record.get("basis") or "").isdigit():
                from . import owner_policy
                mapped = owner_policy.build_id(local, server, instance, int(record["basis"]))
                if mapped is None:
                    raise sqlite3.OperationalError("read is waiting for its policy build")
                record["basis"] = str(mapped)
            target = write_read(server, record, refs, parts, made, events, group)
            server.execute("INSERT INTO _context_owner_receipts VALUES (?,?,?)", (instance, read_id, target))
    with local:
        local.execute("UPDATE _owner_reads SET server=?,packet=NULL WHERE local=?", (target, read_id))


SyncJob = tuple[str, Callable[[str, Connection], int]]


def _locked(home: str, name: str, work: Callable[[str, Connection], int]) -> int:
    root = folder(home)
    if not (root / "current").is_dir():
        return 0
    with open(root / name, "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 0
        with closing(connect(home, check=False)) as local:
            return work(home, local)


def send_events(home: str, local: Connection) -> int:
    from lighthouse.core.log import log_client
    from lighthouse.utils import rpc
    pending = local.execute("SELECT 1 FROM log._event_outbox LIMIT 1").fetchone()
    tracked = local.execute("SELECT 1 FROM log.sqlite_master WHERE name='_owner_updates_log'").fetchone()
    declared = local.execute("SELECT seq FROM log._owner_updates_log WHERE kind='types'").fetchall() if tracked else []
    if not pending and not declared:
        return 0
    path = homes.log_db(home)
    client = log_client.connect(homes.log_socket(home), lazy=True)
    try:
        if declared or not tracked:
            client.declare(db=path, types=declarations(local))
        try:
            sent = local.outbox.send_batch(client, path) if pending else 0
        except rpc.Refused as exc:
            # A server restore, or a type declared between the two local reads.
            if "no event type" not in exc.message and "declares no property" not in exc.message:
                raise
            client.declare(db=path, types=declarations(local))
            sent = local.outbox.send_batch(client, path)
    finally:
        client.rpc.close()
    if declared:
        with local:
            local.executemany("DELETE FROM log._owner_updates_log WHERE seq=?", declared)
    return sent + len(declared)


def pull_events(home: str, local: Connection) -> int:
    from . import owner_scope, owner_updates, schema
    from ..feed import changed
    if not owner_scope.check(home, draining=True):
        return 0
    if not local.execute("SELECT 1 FROM sqlite_master WHERE name='_owner_updates_main'").fetchone():
        schema.create(local)
        owner_updates.create(local)
    received = receive_events(home, local)
    if received:
        changed(None, "events", home=home)
    return received + receive_receipts(home, local)


def pull_records(home: str, local: Connection) -> int:
    from ..feed import changed
    from . import owner_incoming, owner_reads, owner_scope
    if not owner_scope.check(home, draining=True, refresh=True):
        return 0
    if not local.execute("SELECT 1 FROM sqlite_master WHERE name='_owner_updates_main'").fetchone():
        return 0
    seed_row = local.execute("SELECT seed FROM log._owner_position").fetchone()[0]
    before = local.total_changes
    owner_incoming.metadata(home, local, seed_row)
    owner_incoming.policy(home, local, seed_row)
    received = owner_reads.receive(home, local, seed_row)
    if before != local.total_changes:
        changed(None, "counts", home=home)
    return received


def send_records(home: str, local: Connection) -> int:
    from lighthouse.core.db import client as db
    from . import owner_policy, owner_updates, schema
    if not local.execute("SELECT 1 FROM sqlite_master WHERE name='_owner_updates_main'").fetchone():
        return 0
    seed_row, _, instance = local.execute("SELECT * FROM log._owner_position").fetchone()
    queued = local.execute("SELECT local,grp FROM _owner_reads WHERE server IS NULL ORDER BY local LIMIT 16").fetchall()
    updates = [u for u in owner_updates.pending(local) if u[2] != "types"]
    unmapped = [r[0] for r in local.execute("SELECT seq FROM log._owner_events WHERE seq IS NOT NULL AND server IS NULL "
                                           "AND NOT EXISTS (SELECT 1 FROM log._event_outbox WHERE sequence=seq) "
                                           "ORDER BY seq LIMIT 256")]
    if not (queued or updates or unmapped):
        return 0
    log_path = homes.log_db(home)
    with closing(db.connect(homes.context_db(home), socket=homes.db_socket(home),
                            attach=[{"db": log_path, "as": "log"}], name="owner read upload")) as server:
        if unmapped:
            got = server.execute("SELECT sequence,event_row FROM log._event_sync WHERE instance=? AND "
                                 "sequence IN (SELECT value FROM json_each(?))", (instance, json.dumps(unmapped))).fetchall()
            with local:
                local.executemany("UPDATE log._owner_events SET server=? WHERE seq=?", [(r, seq) for seq, r in got])
        schema.create(server)
        server.execute("CREATE TABLE IF NOT EXISTS _context_owner_receipts "
                       "(instance TEXT, local INTEGER, read_id INTEGER, PRIMARY KEY(instance,local))")
        policies = [u for u in updates if u[2] in owner_policy.KEYS]
        if policies:
            from ..interface import policy_schema
            policy_schema.create(server)
            server.execute("CREATE TABLE IF NOT EXISTS _context_owner_builds "
                           "(instance TEXT, local INTEGER, remote INTEGER, PRIMARY KEY(instance,local))")
            for entry in sorted(policies, key=lambda u: u[2] != "_builds"):
                owner_policy.upload(local, server, instance, seed_row, entry)
        for entry in queued:
            upload_read(local, server, instance, seed_row, entry)
        owner_updates.upload(local, server, [u for u in updates if u[0] == "main" and u[2] not in owner_policy.KEYS],
                             seed_row, instance)
    log_updates = [u for u in updates if u[0] == "log"]
    if log_updates:
        # Only corrections to log rows need a writable attachment. Long read and policy
        # projections can now hold a context transaction while another client appends to the log.
        with closing(db.connect(homes.context_db(home), socket=homes.db_socket(home),
                                attach=[{"db": log_path, "as": "log", "write": True}], name="owner log corrections")) as server:
            owner_updates.upload(local, server, log_updates, seed_row, instance)
    return len(queued) + len(updates) + (len(got) if unmapped else 0)


# Separate processes can briefly overlap on service restart. Each job has one sender.
JOBS: tuple[SyncJob, ...] = (("events.lock", send_events), ("incoming.lock", pull_events),
        ("incoming-records.lock", pull_records), ("send.lock", send_records))


def synchronize(home: str) -> int:
    """One pass over each queue, for callers that explicitly request synchronization."""
    return sum(_locked(home, name, work) for name, work in JOBS)


def run(home: str, stopping: threading.Event, warn: Callable[[str], None], job: SyncJob) -> None:
    previous = ""
    while not stopping.is_set():
        try:
            if homes.copied(home):
                seed(home, check=False)
                if _locked(home, *job):
                    continue
            previous = ""
        except Exception as exc:  # keep durable work queued and retry independently of the request lane
            if str(exc) != previous:
                warn(f"context sync pending: {exc}")
                previous = str(exc)
        stopping.wait(1)


class ReadOverlay:
    def __init__(self, path):
        self.conn = readonly(path / "context.db")
        try:
            self.conn.execute("ATTACH DATABASE ? AS log", ((path / "log.db").as_uri() + "?mode=ro",))
            self.writes = Writes(self.conn)
        except BaseException:
            self.conn.close()
            raise

    def execute(self, sql, parameters=()):
        return self.writes.again(self.conn.execute, sql, parameters)

    def executemany(self, sql, parameters):
        return self.writes.again(self.conn.executemany, sql, list(parameters))

    def __getattr__(self, name):
        return getattr(self.conn, name)

    def __enter__(self):
        self.conn.__enter__()
        return self

    def __exit__(self, *exc):
        return self.conn.__exit__(*exc)
