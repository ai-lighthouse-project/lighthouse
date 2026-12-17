"""Replicate the built-in policy's mutable records using the owner's event and build mappings."""
import json
import sqlite3

from . import owner_updates

KEYS = {"tasks": "channel_key", "_boundaries": "row_id", "cleaned_messages": "row_id", "_builds": "build_id"}


def track(conn):
    for table, key in KEYS.items():
        for action, row in (("INSERT", "NEW"), ("UPDATE", "NEW"), ("DELETE", "OLD")):
            conn.execute(f"CREATE TEMP TRIGGER IF NOT EXISTS owner_{table}_{action} AFTER {action} ON main.{table} BEGIN "
                         f"DELETE FROM _owner_updates_main WHERE kind='{table}' AND item={row}.{key}; "
                         f"INSERT INTO _owner_updates_main(kind,item) VALUES ('{table}',{row}.{key}); END")


def build_id(local, server, instance, value):
    if value is None or value <= local.execute("SELECT high FROM _owner_seed WHERE kind='build'").fetchone()[0]:
        return value
    foreign = local.execute("SELECT server FROM _owner_foreign_builds WHERE local=?", (value,)).fetchone()
    if foreign:
        return foreign[0]
    row = server.execute("SELECT remote FROM _context_owner_builds WHERE instance=? AND local=?",
                         (instance, value)).fetchone()
    if row is None:
        return None
    return row[0]


def state(conn, table, item):
    cur = conn.execute(f"SELECT * FROM {table} WHERE {KEYS[table]}=?", (item,))
    fields = [c[0] for c in cur.description]
    return [dict(zip(fields, r)) for r in cur]


def cut_after_end(row):
    """An exclusive end is anchored to the preceding event, even if a later write took the next integer."""
    return row.get("through_row") is not None and row.get("open_from_row") == row["through_row"] + 1


def upload(local, server, instance, seed, entry):
    from .owner import _insert
    _, seq, table, item = entry
    key = KEYS[table]
    local.execute("BEGIN")
    try:
        frozen = local.execute("SELECT packet FROM _owner_updates_main WHERE seq=?", (seq,)).fetchone()
        if frozen is None:
            return
        rows = json.loads(frozen[0]) if frozen[0] is not None else state(local, table, item)
    finally:
        local.rollback()
    points = {r[col] for r in rows for col in ("first_row", "last_row", "row_id", "through_row", "open_from_row", "parallel_mark")
              if r.get(col) is not None and r[col] > 0 and not (col == "open_from_row" and cut_after_end(r))}
    if key == "row_id":
        points.add(item)
    # open_from_row can be the insertion point just beyond the end of a build.
    past = {p for p in points if p > seed and not local.execute("SELECT 1 FROM log._owner_events WHERE local=?", (p,)).fetchone()}
    ids = owner_updates.event_ids(local, server, (points - past) | {p - 1 for p in past}, seed, instance)
    ids.update({p: ids[p-1] + 1 for p in past})
    with server:
        server.execute("BEGIN IMMEDIATE")
        target = build_id(local, server, instance, item) if table == "_builds" else ids[item] if key == "row_id" else item
        if target is not None:
            server.execute(f"DELETE FROM {table} WHERE {key}=?", (target,))
        for r in rows:
            exclusive = cut_after_end(r)
            for col in ("first_row", "last_row", "row_id", "through_row", "open_from_row", "parallel_mark"):
                if col in r and r[col] in ids:
                    r[col] = ids[r[col]]
            if table == "_builds":
                if exclusive:
                    r["open_from_row"] = r["through_row"] + 1
                r["build_id"] = target
            elif r.get("build_id") is not None:
                mapped = build_id(local, server, instance, r["build_id"])
                if mapped is None:
                    raise sqlite3.OperationalError("waiting for policy build upload")
                r["build_id"] = mapped
            remote = _insert(server, table, r)
            if table == "_builds" and target is None:
                server.execute("INSERT INTO _context_owner_builds VALUES (?,?,?)", (instance, item, remote))
    with local:
        local.execute("DELETE FROM _owner_updates_main WHERE seq=?", (seq,))
