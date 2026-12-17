"""Apply event corrections already received by the scoped replica to the writable history."""
from itertools import chain, islice
from contextlib import closing

from lighthouse.core import home as homes
from lighthouse.core.db import changes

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


#: (policy) What each replica row was last written as here: its table, its key there, the digest of its content
#: there, and its key here -- a row whose digest is unchanged, and whose row here is still there, is not written again.
SEEN = "_owner_policy_seen"


def _digest(row) -> str:
    import hashlib
    import json
    return hashlib.sha256(json.dumps(row, sort_keys=True, default=str).encode()).hexdigest()


def policy(home, local, seed):
    """Follow other channels' built-in policy state from the current replica.
    The owner's channels keep their own tasks and build progress while offline.
    Only what changed there is written here (SEEN): every pass used to delete and write again each of the other
    channels' tasks, builds, boundaries and cleaned messages -- tens of thousands of rows, under the store's write lock,
    each time any one of them changed (52 s a pass, measured on a full client over a copy)."""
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
        local.execute(f"CREATE TABLE IF NOT EXISTS {SEEN} (tbl TEXT NOT NULL, key TEXT NOT NULL, digest TEXT NOT NULL, "
                      "here TEXT NOT NULL, PRIMARY KEY (tbl, key))")

        def unchanged(table, key, digest, exists):
            got = local.execute(f"SELECT digest, here FROM {SEEN} WHERE tbl=? AND key=?", (table, key)).fetchone()
            return got is not None and got[0] == digest and exists(got[1])

        def seen(table, key, digest, here):
            local.execute(f"INSERT OR REPLACE INTO {SEEN} VALUES (?,?,?,?)", (table, key, digest, str(here)))

        def there_row(table, column):
            return lambda here: local.execute(f"SELECT 1 FROM {table} WHERE {column}=?",
                                              (int(here),)).fetchone() is not None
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
            there_now = {"_builds": set(), "_boundaries": set(), "cleaned_messages": set()}   # (keys seen this pass)
            for row in record_rows("_builds"):
                if row["channel_key"] in owned:
                    continue
                remote = row["build_id"]
                there_now["_builds"].add(str(remote))
                digest = _digest(row)
                if unchanged("_builds", str(remote), digest, there_row("_builds", "build_id")):
                    saved = local.execute("SELECT local FROM _owner_foreign_builds WHERE server=?",
                                          (remote,)).fetchone()
                    if saved is not None:
                        build_ids[remote] = saved[0]
                        continue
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
                seen("_builds", str(remote), digest, build_ids[remote])
            tasks_there = set()
            for table in ("tasks", "_boundaries", "cleaned_messages"):
                for row in record_rows(table):
                    if table == "cleaned_messages":
                        if row["build_id"] not in build_ids:
                            continue
                    elif row["channel_key"] in owned:
                        continue
                    if table == "tasks":
                        key = f'{row["channel_key"]}\x00{row["task_index"]}'
                        tasks_there.add((row["channel_key"], row["task_index"]))
                        exists = (lambda here, r=row: local.execute(
                            "SELECT 1 FROM tasks WHERE channel_key=? AND task_index=?",
                            (r["channel_key"], r["task_index"])).fetchone() is not None)
                    else:
                        key = str(row["row_id"])
                        there_now[table].add(key)
                        exists = there_row(table, "row_id")
                    digest = _digest(row)
                    if unchanged(table, key, digest, exists):
                        continue
                    if table == "cleaned_messages":
                        row["build_id"] = build_ids[row["build_id"]]
                    try:
                        for c in ("row_id", "first_row", "last_row"):
                            if c in row:
                                row[c] = event(row[c])
                    except LookupError:
                        complete = False
                        continue
                    if table == "tasks":
                        local.execute("DELETE FROM tasks WHERE channel_key=? AND task_index=?",
                                      (row["channel_key"], row["task_index"]))
                    else:
                        local.execute(f"DELETE FROM {table} WHERE row_id=?", (row["row_id"],))
                    _insert(local, table, row)
                    seen(table, key, digest, row.get("row_id", key))
            gone = [(c, i) for c, i in local.execute(
                "SELECT channel_key, task_index FROM tasks "
                "WHERE channel_key NOT IN (SELECT channel FROM _owner_channels)")
                if (c, i) not in tasks_there]                # (another channel's task no longer there)
            for c, i in gone:
                local.execute("DELETE FROM tasks WHERE channel_key=? AND task_index=?", (c, i))
                local.execute(f"DELETE FROM {SEEN} WHERE tbl='tasks' AND key=?", (f"{c}\x00{i}",))
            # (a build, boundary or cleaned message this copy wrote, gone there -- pruned, a build or channel discarded:
            # taken out here too; only rows it wrote, by their SEEN key, never this client's own; not in a pass left
            # incomplete, which may have skipped rows still there)
            if complete:
                for table, column in (("cleaned_messages", "row_id"), ("_boundaries", "row_id"),
                                      ("_builds", "build_id")):
                    for key, here in local.execute(f"SELECT key, here FROM {SEEN} WHERE tbl=?", (table,)).fetchall():
                        if key in there_now[table]:
                            continue
                        local.execute(f"DELETE FROM {table} WHERE {column}=?", (int(here),))
                        local.execute(f"DELETE FROM {SEEN} WHERE tbl=? AND key=?", (table, key))
                        if table == "_builds":
                            local.execute("DELETE FROM _owner_foreign_builds WHERE server=?", (int(key),))
            if complete:
                local.execute("DELETE FROM _owner_policy_cursor")
                local.execute("INSERT INTO _owner_policy_cursor VALUES (?)", (stamp,))
