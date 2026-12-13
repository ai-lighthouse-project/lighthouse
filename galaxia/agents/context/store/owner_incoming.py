"""Apply event corrections already received by the scoped replica to the writable history."""
from itertools import chain, islice
from contextlib import closing

from galaxia.core import home as homes
from galaxia.core.db import changes

from . import owner, owner_scope


def metadata(home, local, seed):
    with closing(owner.readonly(homes.log_db(home))) as replica:
        replica.execute("BEGIN")
        pos = changes.held(replica)
        if not pos:
            return
        seq = pos["seq"]
        stamp = str(owner_scope.identity(homes.log_db(home)))
        last, inode, barrier = local.execute("SELECT seq,inode,wait_for FROM log._owner_metadata").fetchone()
        if seq < barrier or (seq == last and stamp == inode):
            return
        has = replica.execute("SELECT 1 FROM sqlite_master WHERE name='_db_copy_mutations'").fetchone()
        base = replica.execute("SELECT seq FROM _db_copy_mutations WHERE row_id=0").fetchone() if has else None
        if base and last >= base[0] and stamp == inode:
            ids = (r[0] for r in replica.execute("SELECT row_id FROM _db_copy_mutations WHERE row_id>0 AND seq>?", (last,)))
        else:
            # Only after a fresh snapshot or a long absence. Include local withdrawals
            # so a revival while disconnected is visible too.
            ids = (r[0] for r in replica.execute("SELECT row_id FROM events WHERE counted=1 UNION SELECT row_id FROM _withdrawn"))
            old = [r[0] for r in local.execute("SELECT coalesce(m.server,w.row_id) FROM _withdrawn w "
                                               "LEFT JOIN log._owner_events m ON m.local=w.row_id WHERE m.server IS NOT NULL OR w.row_id<=?", (seed,))]
            ids = chain(ids, old)
        while batch := list(islice(ids, 256)):
            with local:
                local.execute("BEGIN IMMEDIATE")
                owner_scope.check_import(local, replica)
                for remote in batch:
                    found = local.execute("SELECT local FROM log._owner_events WHERE server=?", (remote,)).fetchone()
                    key = found[0] if found else remote if remote <= seed else None
                    if key is None:
                        continue
                    row = replica.execute("SELECT e.tokens,e.counted,w.withdrawn_at FROM events e "
                                          "LEFT JOIN _withdrawn w USING(row_id) WHERE row_id=?", (remote,)).fetchone()
                    if row is None:
                        continue
                    dirty = {r[0] for r in local.execute("SELECT kind FROM log._owner_updates_log WHERE item=?", (key,))}
                    if row[1] and "event_count" not in dirty:
                        local.execute("UPDATE events SET tokens=?,counted=1 WHERE row_id=? AND (counted IS NOT 1 OR tokens IS NOT ?)",
                                      (row[0], key, row[0]))
                    if "withdrawn" not in dirty:
                        if row[2] is None:
                            local.execute("DELETE FROM _withdrawn WHERE row_id=?", (key,))
                        else:
                            local.execute("INSERT OR IGNORE INTO _withdrawn(row_id,withdrawn_at) VALUES (?,?)", (key, row[2]))
        with local:
            local.execute("UPDATE log._owner_metadata SET seq=?,inode=?", (seq, stamp))


def policy(home, local, seed):
    """Follow other channels' built-in policy state from the current replica.
    The owner's channels keep their own tasks and build progress while offline."""
    from .owner import _insert
    from .owner_policy import cut_after_end
    local_tables = {r[0] for r in local.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    path = homes.context_db(home)
    with closing(owner.readonly(path)) as replica:
        replica.execute("BEGIN")
        tables = {r[0] for r in replica.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"tasks", "_builds", "_boundaries", "cleaned_messages"} <= tables:
            return
        names = ("tasks", "_builds", "_boundaries", "cleaned_messages")
        if not set(names) <= local_tables:
            from ..interface import policy_schema
            policy_schema.create(local)
        version = replica.execute("SELECT max(seq) FROM _db_copy_table_positions WHERE tbl IN (?,?,?,?)", names
                                  ).fetchone()[0] if "_db_copy_table_positions" in tables else 0
        stamp = str((owner_scope.identity(path), version))
        if local.execute("SELECT 1 FROM _owner_policy_cursor WHERE at=?", (stamp,)).fetchone():
            return
        owned = {r[0] for r in local.execute("SELECT channel FROM _owner_channels")}
        def record_rows(table):
            cur = replica.execute(f"SELECT * FROM {table}")
            columns = [c[0] for c in cur.description]
            return (dict(zip(columns, r)) for r in cur)
        def event(row_id):
            if row_id is None or row_id <= seed:
                return row_id
            match = local.execute("SELECT local FROM log._owner_events WHERE server=?", (row_id,)).fetchone()
            if match is None:
                raise LookupError(row_id)
            return match[0]
        build_seed = local.execute("SELECT high FROM _owner_seed WHERE kind='build'").fetchone()[0]
        with local:
            local.execute("BEGIN IMMEDIATE")
            owner_scope.check_import(local, replica)
            # Capture ownership under the write lock so a concurrent first read wins.
            owned.update(r[0] for r in local.execute("SELECT channel FROM _owner_channels"))
            build_ids = {}
            complete = True
            for row in record_rows("_builds"):
                if row["channel_key"] in owned:
                    continue
                remote = row["build_id"]
                try:
                    exclusive = cut_after_end(row)
                    for c in ("through_row", "parallel_mark"):
                        row[c] = event(row[c])
                    cut = row["open_from_row"]
                    try:
                        row["open_from_row"] = row["through_row"] + 1 if exclusive else event(cut)
                    except LookupError:
                        row["open_from_row"] = event(cut - 1) + 1
                except LookupError:
                    complete = False
                    continue
                saved = local.execute("SELECT local FROM _owner_foreign_builds WHERE server=?", (remote,)).fetchone()
                target = saved[0] if saved else remote if remote <= build_seed else None
                if target is not None:
                    local.execute("DELETE FROM _builds WHERE build_id=?", (target,))
                row["build_id"] = target
                build_ids[remote] = _insert(local, "_builds", row)
                local.execute("INSERT OR REPLACE INTO _owner_foreign_builds VALUES (?,?)", (remote, build_ids[remote]))
            local.execute("DELETE FROM tasks WHERE channel_key NOT IN (SELECT channel FROM _owner_channels)")
            for table in ("tasks", "_boundaries", "cleaned_messages"):
                for row in record_rows(table):
                    if table == "cleaned_messages":
                        if row["build_id"] not in build_ids:
                            continue
                        row["build_id"] = build_ids[row["build_id"]]
                    elif row["channel_key"] in owned:
                        continue
                    try:
                        for c in ("row_id", "first_row", "last_row"):
                            if c in row:
                                row[c] = event(row[c])
                    except LookupError:
                        complete = False
                        continue
                    if table != "tasks":
                        local.execute(f"DELETE FROM {table} WHERE row_id=?", (row["row_id"],))
                    _insert(local, table, row)
            if complete:
                local.execute("DELETE FROM _owner_policy_cursor")
                local.execute("INSERT INTO _owner_policy_cursor VALUES (?)", (stamp,))
