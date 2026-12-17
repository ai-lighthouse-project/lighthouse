"""Membership changes on the replaceable copy also constrain the owner's working history."""
import fcntl
import json
import os
import sqlite3
import threading
from contextlib import closing
from pathlib import Path

from lighthouse.core import home as homes
from lighthouse.core.db import changes, scope

from . import owner

class MembershipChanging(sqlite3.OperationalError):
    """The local replicas have not finished applying the same membership."""


_checked = {}
_lock = threading.Lock()


def identity(path):
    stat = os.stat(path)
    return stat.st_dev, stat.st_ino


def check(home: str, *, draining: bool = False, refresh: bool = False) -> bool:
    # The copy service replaces a file on every revocation. Ordinary replication
    # keeps its inode. The fast path never opens a database or an upstream socket.
    base = owner.folder(home) / "current"
    pair = [(homes.log_db(home), base / "log.db"), (homes.context_db(home), base / "context.db")]
    key = tuple((identity(src), identity(dst)) for src, dst in pair)
    with _lock:
        if not refresh and _checked.get(home) == key:
            return True
        with open(base.parent / "initialize.lock", "a") as guard:
            fcntl.flock(guard, fcntl.LOCK_EX)
            states = []
            for src, dst in pair:
                with closing(owner.readonly(src)) as new, closing(owner.readonly(dst)) as old:
                    now, was = changes.held(new), changes.held(old)
                if not now or not was:
                    raise MembershipChanging("waiting for local replica membership")
                states.append((now, was))
            log, ctx = (s[0] for s in states)
            if log["scope"] != ctx["scope"] or set(log.get("channels", ())) != set(ctx.get("channels", ())):
                if draining:
                    return False
                raise MembershipChanging("local replicas are applying a membership change")
            revoked = any(now["scope"] != was["scope"] or set(was.get("channels", ())) - set(now.get("channels", ()))
                          for now, was in states)
            if revoked and log["scope"] != "whole":
                for (source, path), (now, _) in zip(pair, states):
                    _restrict(path, source, now)
            for (_, path), (now, was) in zip(pair, states):
                if now["scope"] == was["scope"] and set(now.get("channels", ())) == set(was.get("channels", ())):
                    continue
                with closing(sqlite3.connect(path, timeout=8)) as conn, conn:
                    if path.name == "log.db" and (revoked or set(now.get("channels", ())) != set(was.get("channels", ()))):
                        conn.execute("UPDATE _owner_position SET through=0")
                        if conn.execute("SELECT 1 FROM sqlite_master WHERE name='_owner_receipt_cursor'").fetchone():
                            conn.execute("DELETE FROM _owner_receipt_cursor")
                    changes.hold(conn, now)
            _checked[home] = key
            return True


def check_import(local, replica):
    """Check the scoped snapshot under the local write lock. A reader may have pruned a grant mid-import."""
    source = changes.held(replica) or {}
    for db in ("main", "log"):
        row = local.execute(f"SELECT scope,channels FROM {db}.{changes.POSITION}").fetchone()
        if not row or row[0] != source.get("scope") or set(json.loads(row[1] or "[]")) != set(source.get("channels") or ()):
            raise sqlite3.OperationalError("membership changed while importing history")


def _freeze(conn, log):
    """Retain the owner's accepted outgoing records when their source rows leave the scope."""
    from . import owner_policy, owner_updates
    if not log:
        for (read_id,) in conn.execute("SELECT local FROM _owner_reads WHERE server IS NULL AND packet IS NULL").fetchall():
            packet = json.dumps(owner.read_packet(conn, read_id), ensure_ascii=False)
            conn.execute("UPDATE _owner_reads SET packet=? WHERE local=?", (packet, read_id))
    table = "_owner_updates_log" if log else "_owner_updates_main"
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name=?", (table,)).fetchone():
        for seq, kind, item in conn.execute(f"SELECT seq,kind,item FROM {table} WHERE packet IS NULL AND kind!='types'").fetchall():
            state = owner_policy.state if kind in owner_policy.KEYS else owner_updates.state
            packet = json.dumps(state(conn, kind, item), ensure_ascii=False)
            conn.execute(f"UPDATE {table} SET packet=? WHERE seq=?", (packet, seq))


def _restrict(path, source, pos):
    with closing(sqlite3.connect(path, uri=True, timeout=8)) as conn, conn:
        conn.execute("PRAGMA secure_delete=ON")
        conn.execute("ATTACH DATABASE ? AS replica", (Path(source).as_uri() + "?mode=ro",))
        conn.execute("BEGIN IMMEDIATE")
        _freeze(conn, path.name == "log.db")
        channels = pos.get("channels") or []
        groups = []
        if path.name == "context.db" and conn.execute(
                "SELECT 1 FROM replica.sqlite_master WHERE name='_group_policies'").fetchone():
            groups = [r[0] for r in conn.execute("SELECT group_name FROM replica._group_policies")]
        scope.prepare(conn, channels, groups, ())
        rules, _ = changes.usable(conn, scope.keep(path.name))
        names = [name for name, _ in changes.tables(conn)
                 if not name.startswith(("_owner_", "_event_outbox"))]
        if path.name == "log.db":
            # Shared, channelless rows are visible exactly when the scoped replica carries them.
            column = "p_channel" if "p_channel" in {r[1] for r in conn.execute("PRAGMA table_info(events)")} else "NULL"
            rules["events"] = (f"{column} IN (SELECT c FROM {{channels}}) OR EXISTS (SELECT 1 FROM replica.events r "
                               "WHERE r.row_id=coalesce((SELECT server FROM _owner_events WHERE local=main.events.row_id),"
                               "CASE WHEN main.events.row_id<=(SELECT seed FROM _owner_position) THEN main.events.row_id END))")
        # Decide membership before deleting anything that another table's rule reads.
        for name in names:
            cond = scope.condition(rules.get(name, scope.NOTHING))
            if cond is None:
                continue
            quoted = '"' + name.replace('"', '""') + '"'
            # A plugin table with no scope rule is discarded in full, including WITHOUT ROWID tables.
            if cond == scope.NOTHING:
                continue
            keep = '"keep_' + name.replace('"', '""') + '"'
            conn.execute(f"CREATE TEMP TABLE {keep} AS SELECT rowid AS id FROM {quoted} WHERE {cond}")
        for name in names:
            cond = scope.condition(rules.get(name, scope.NOTHING))
            quoted = '"' + name.replace('"', '""') + '"'
            if cond == scope.NOTHING:
                conn.execute(f"DELETE FROM {quoted}")
            elif cond is not None:
                keep = '"keep_' + name.replace('"', '""') + '"'
                conn.execute(f"DELETE FROM {quoted} WHERE rowid NOT IN (SELECT id FROM {keep})")
        changes.hold(conn, pos)
