"""Mutations to already accepted owner records. Keep the latest value per key.
Only foreground connections install the TEMP triggers, so imports cannot echo."""
import json
import sqlite3


def create(conn):
    for database in ("main", "log"):
        conn.execute(f"CREATE TABLE IF NOT EXISTS {database}._owner_updates_{database} "
                     "(seq INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, item, packet TEXT, UNIQUE(kind,item))")


def track(conn):
    create(conn)
    from . import owner_policy
    tables = {row[0] for row in conn.execute("SELECT name FROM main.sqlite_master WHERE type='table'")}
    if owner_policy.KEYS.keys() <= tables:
        owner_policy.track(conn)
    targets = (
        ("log", "event_types", "INSERT", "types", "0"),
        ("log", "event_type_properties", "INSERT", "types", "0"),
        ("log", "event_type_properties", "UPDATE", "types", "0"),
        ("log", "_withdrawn", "INSERT", "withdrawn", "NEW.row_id"),
        ("log", "_withdrawn", "DELETE", "withdrawn", "OLD.row_id"),
        ("log", "events", "UPDATE OF tokens,counted", "event_count", "NEW.row_id"),
        ("main", "_made_items", "UPDATE OF tokens,counted", "made", "NEW.made_id"),
        ("main", "_preambles", "UPDATE OF tokens,counted", "preamble", "NEW.preamble_id"),
        ("main", "_reads", "UPDATE OF real_tokens,sent_tokens", "read_count", "NEW.read_id"),
    )
    for database, table, action, kind, item in targets:
        name = f"owner_track_{table}_{kind}_{action.split()[0]}"
        conn.execute(f"CREATE TEMP TRIGGER IF NOT EXISTS {name} AFTER {action} ON {database}.{table} BEGIN "
                     f"DELETE FROM _owner_updates_{database} WHERE kind='{kind}' AND item={item}; "
                     f"INSERT INTO _owner_updates_{database}(kind,item) VALUES ('{kind}',{item}); END")


def pending(conn):
    return [(db, seq, kind, item) for db in ("main", "log") for seq, kind, item in conn.execute(
        f"SELECT seq,kind,item FROM {db}._owner_updates_{db} ORDER BY seq LIMIT 128")]


def event_ids(local, server, ids, seed, instance):
    """Translate exact members, including foreign-origin events, before writing the record.
    Older events and direct server writes are addressed in this destination log's row namespace.
    For new client writes the permanent address is the origin and its sequence.
    """
    mapped = {}
    origins = []
    rows = local.execute("SELECT id.value,m.server,m.seq,o.instance,o.sequence FROM json_each(?) id "
                         "LEFT JOIN log._owner_events m ON m.local=id.value "
                         "LEFT JOIN log._owner_origins o ON o.local=id.value", (json.dumps(list(ids)),))
    for key, remote, seq, other, foreign_seq in rows:
        if seq is not None:
            origins.append((key, instance, seq))
        elif other is not None:
            origins.append((key, other, foreign_seq))
        elif remote is not None:
            mapped[key] = remote
        elif key <= seed:
            mapped[key] = key
    if origins:
        mapped.update(server.execute(
            "SELECT json_extract(ref.value,'$[0]'),s.event_row FROM json_each(?) ref JOIN log._event_sync s "
            "ON s.instance=json_extract(ref.value,'$[1]') AND s.sequence=json_extract(ref.value,'$[2]')",
            (json.dumps(origins),)).fetchall())
    if len(mapped) != len(ids):
        raise sqlite3.OperationalError("context record waiting for an event upload")
    return mapped


def state(conn, kind, item):
    columns, table, key = {
        "event_count": ("tokens,counted", "events", "row_id"),
        "withdrawn": ("withdrawn_at,read_id", "_withdrawn", "row_id"),
        "read_count": ("read_at,real_tokens,sent_tokens", "_reads", "read_id"),
        "made": ("tokens,counted,sha", "_made_items", "made_id"),
        "preamble": ("tokens,counted,sha", "_preambles", "preamble_id"),
    }[kind]
    return conn.execute(f"SELECT {columns} FROM {table} WHERE {key}=?", (item,)).fetchone()


def upload(local, server, updates, seed, instance):
    # No local write lock spans a network call.
    for db, seq, kind, item in updates:
        local.execute("BEGIN")
        try:
            frozen = local.execute(f"SELECT packet FROM {db}._owner_updates_{db} WHERE seq=?", (seq,)).fetchone()
            if frozen is None:
                continue  # superseded
            row = json.loads(frozen[0]) if frozen[0] is not None else state(local, kind, item)
        finally:
            local.rollback()
        if kind in ("event_count", "withdrawn"):
            target = event_ids(local, server, {item}, seed, instance)[item]
            with server:
                if kind == "event_count":
                    n, counted = row
                    server.execute("UPDATE log.events SET tokens=?,counted=? WHERE row_id=?", (n, counted, target))
                else:
                    if row:
                        at, read = row
                        saved = local.execute("SELECT server FROM _owner_reads WHERE local=?", (read,)).fetchone()
                        if saved and saved[0] is None:
                            continue
                        server.execute("INSERT INTO log._withdrawn(row_id,withdrawn_at,read_id) VALUES (?,?,?) "
                                       "ON CONFLICT(row_id) DO UPDATE SET withdrawn_at=excluded.withdrawn_at,"
                                       "read_id=excluded.read_id", (target, at, saved[0] if saved else read))
                    else:
                        server.execute("DELETE FROM log._withdrawn WHERE row_id=?", (target,))
        elif kind == "read_count":
            saved = local.execute("SELECT server FROM _owner_reads WHERE local=?", (item,)).fetchone()
            if saved and saved[0] is None:
                continue
            at, real, sent = row
            with server:
                server.execute("UPDATE _reads SET real_tokens=?,sent_tokens=? WHERE read_id=? AND read_at=?",
                               (real, sent, saved[0] if saved else item, at))
        else:
            table, key = ("_made_items", "made_id") if kind == "made" else ("_preambles", "preamble_id")
            n, counted, sha = row
            with server:
                if sha is None:
                    server.execute(f"UPDATE {table} SET tokens=?,counted=? WHERE {key}=? AND sha IS NULL",
                                   (n, counted, item))
                else:
                    server.execute(f"UPDATE {table} SET tokens=?,counted=? WHERE sha=?", (n, counted, sha))
        through = (server.execute("SELECT max(coalesce((SELECT max(seq) FROM log._db_changes),0),"
                                  "coalesce((SELECT max(through) FROM log._db_changes_pruned),0))").fetchone()[0]
                   if db == "log" else None)
        with local:
            if through is not None:
                local.execute("UPDATE log._owner_metadata SET wait_for=max(wait_for,?)", (through,))
            local.execute(f"DELETE FROM {db}._owner_updates_{db} WHERE seq=?", (seq,))
