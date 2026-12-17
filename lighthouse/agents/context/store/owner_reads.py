"""Import exact context reads from the scoped copy into local event and read coordinates."""
import json
import time
from contextlib import closing

from lighthouse.core import home as homes
from lighthouse.core.db import changes

from . import owner, owner_scope, schema


def read_counts(local, replica, stamp, seq, high):
    """Follow corrections to seeded and peer reads. Locally owned reads keep their local counts."""
    local.execute("CREATE TABLE IF NOT EXISTS _owner_read_counts (stamp TEXT PRIMARY KEY, seq INTEGER)")
    last = local.execute("SELECT seq FROM _owner_read_counts WHERE stamp=?", (stamp,)).fetchone()
    if last == (seq,):
        return
    tracked = replica.execute("SELECT 1 FROM sqlite_master WHERE name='_db_copy_read_mutations'").fetchone()
    base = replica.execute("SELECT seq FROM _db_copy_read_mutations WHERE row_id=0").fetchone() if tracked else None
    sql = "SELECT read_id,real_tokens,sent_tokens FROM _reads"
    if last and base and last[0] >= base[0]:
        rows = replica.execute(sql + " WHERE read_id IN (SELECT row_id FROM _db_copy_read_mutations WHERE seq>?)", last)
    else:
        rows = replica.execute(sql)
    while batch := rows.fetchmany(256):
        with local:
            local.executemany("UPDATE _reads SET real_tokens=:real,sent_tokens=:sent WHERE read_id=coalesce("
                              "(SELECT local FROM _owner_foreign_reads WHERE server=:id), CASE WHEN :id<=:seed THEN :id END) "
                              "AND (real_tokens IS NOT :real OR sent_tokens IS NOT :sent) AND NOT EXISTS "
                              "(SELECT 1 FROM _owner_updates_main WHERE kind='read_count' AND item=_reads.read_id)",
                              ({"id": i, "real": r, "sent": s, "seed": high} for i, r, s in batch))
    with local:
        local.execute("DELETE FROM _owner_read_counts")
        local.execute("INSERT INTO _owner_read_counts VALUES (?,?)", (stamp, seq))


def _import(local, replica, remote, seed, high):
    found = local.execute("SELECT local FROM _owner_reads WHERE server=? UNION ALL "
                          "SELECT local FROM _owner_foreign_reads WHERE server=?", (remote, remote)).fetchone()
    present = found[0] if found else remote if remote <= high else None
    if present is not None and local.execute("SELECT 1 FROM _reads WHERE read_id=?", (present,)).fetchone():
        return True
    if not replica.execute("SELECT 1 FROM _reads WHERE read_id=?", (remote,)).fetchone():
        return True  # outside this copy's current membership
    try:
        record, refs, parts, made = owner.read_packet(replica, remote)
    except LookupError:
        return False  # a referenced item is still outside the received snapshot
    # The upload may have committed before its sender saved the acknowledgment.
    if local.execute("SELECT 1 FROM _owner_reads q JOIN _reads r ON r.read_id=q.local "
                     "WHERE q.server IS NULL AND r.read_at=? LIMIT 1", (record["read_at"],)).fetchone():
        return False
    needed = {i for i, _ in refs if i is not None}
    if record["row_id"] is not None:
        needed.add(record["row_id"])
    ids = {i: i for i in needed if i <= seed}
    ids.update(local.execute("SELECT server,local FROM log._owner_events WHERE server IN "
                             "(SELECT value FROM json_each(?))", (json.dumps(list(needed - ids.keys())),)))
    if len(ids) != len(needed):
        return False
    if record["manager"] == "proactive_context_manager" and str(record["basis"] or "").isdigit():
        build = int(record["basis"])
        build_seed = local.execute("SELECT high FROM _owner_seed WHERE kind='build'").fetchone()[0]
        if build > build_seed:
            mapped = local.execute("SELECT local FROM _owner_foreign_builds WHERE server=?", (build,)).fetchone()
            if not mapped:
                return False
            record["basis"] = str(mapped[0])
    with local:
        local.execute("BEGIN IMMEDIATE")
        owner_scope.check_import(local, replica)
        # The sender uses another connection. Check its receipt again under the write lock.
        own = local.execute("SELECT local FROM _owner_reads WHERE server=?", (remote,)).fetchone()
        if own:
            present = own[0]
            if local.execute("SELECT 1 FROM _reads WHERE read_id=?", (present,)).fetchone():
                return True
        schema.read_log(local)
        target = owner.write_read(local, record, refs, parts, made, ids, None, read_id=present or local.next_read())
        local.execute("INSERT OR REPLACE INTO _owner_foreign_reads VALUES (?,?)", (remote, target))
    return True


def receive(home, local, seed):
    path = homes.context_db(home)
    with closing(owner.readonly(path)) as replica:
        replica.execute("BEGIN")
        if not replica.execute("SELECT 1 FROM sqlite_master WHERE name='_reads'").fetchone():
            return 0
        membership = changes.held(replica) or {}
        stamp = json.dumps([owner_scope.identity(path), membership.get("scope"), membership.get("channels")])
        high = local.execute("SELECT high FROM _owner_seed WHERE kind='read'").fetchone()[0]
        read_counts(local, replica, stamp, membership.get("seq", 0), high)
        local.execute("CREATE TABLE IF NOT EXISTS _owner_read_cursor (stamp TEXT PRIMARY KEY, through INTEGER)")
        local.execute("CREATE TABLE IF NOT EXISTS _owner_incoming_reads (remote INTEGER PRIMARY KEY, ctx INTEGER, retry REAL)")
        cursor = local.execute("SELECT through FROM _owner_read_cursor WHERE stamp=?", (stamp,)).fetchone()
        if not cursor:
            with local:
                # A new scope can grant reads older than our seed. Scan again and reuse the existing mappings.
                local.execute("DELETE FROM _owner_incoming_reads")
                local.execute("DELETE FROM _owner_read_cursor")
                local.execute("INSERT INTO _owner_read_cursor VALUES (?,0)", (stamp,))
        batch = replica.execute("SELECT read_id,coalesce(context_id,0) FROM _reads WHERE read_id>? "
                                "ORDER BY read_id LIMIT 256", (cursor[0] if cursor else 0,)).fetchall()
        if batch:
            with local:
                local.executemany("INSERT OR IGNORE INTO _owner_incoming_reads(remote,ctx) VALUES (?,?)", batch)
                local.execute("UPDATE _owner_read_cursor SET through=?", (batch[-1][0],))
        now = time.time()
        queue = local.execute("SELECT remote,ctx FROM _owner_incoming_reads WHERE ctx NOT IN "
                              "(SELECT ctx FROM _owner_incoming_reads WHERE retry>?) ORDER BY remote LIMIT 256", (now,)).fetchall()
        # Preserve the order of each context when its event and context copies arrive at different times.
        blocked = set()
        done = []
        for remote, ctx in queue:
            if ctx in blocked:
                continue
            if _import(local, replica, remote, seed, high):
                done.append((remote,))
            else:
                blocked.add(ctx)
                with local:
                    local.execute("UPDATE _owner_incoming_reads SET retry=? WHERE remote=?", (now + 1, remote))
        if done:
            with local:
                local.executemany("DELETE FROM _owner_incoming_reads WHERE remote=?", done)
        return len(batch) + len(done)
