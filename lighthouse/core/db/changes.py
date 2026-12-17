"""What changes in a server's databases, recorded for the copies other machines keep of them (DESIGN.md, step 45:
R2). Standard library and lighthouse.core alone.

WHEN. Only while the server has a copy: its folder's copies.json (COPIES_FILE, written as an instance on another
machine is added: `lighthouse server add --on`) lists one or more. A whole home, or a server with no copy, records
nothing: no table, no trigger (`disable` takes away what an earlier copy left).

WHAT IS RECORDED. In each database the service serves, a table of what changed, CHANGES -- (seq, tbl, key, at), seq
AUTOINCREMENT, so in commit order (writers take turns; a number is never reused) -- written by triggers made on each
table (`ensure`): its key, not its row, so a write costs one small row more. The key: the rowid of a rowid table (an
in-place VACUUM, which may renumber a table's rowids, is refused by the service while copies exist: nobody runs one);
a WITHOUT ROWID table's primary key, as a JSON array. A table whose triggers are made now -- the first time, or a table
made since -- is recorded once with no key: the whole table, as it is then (what was written before its triggers is
in it). log.db's events are only added to, row_id in commit order: their new rows are found by row_id, with no
trigger, and only their counts (tokens, counted) change in place -- recorded as any update is. The triggers are the
database's own: a write of any process that opens the file -- an older one during an update, the log service's own
connection -- is recorded as the service's sessions' are.

WHAT A COPY ASKS (`changes`). In one read transaction, everything after its position (`since`: {seq, events,
schema}): the schema, where it moved (each object's SQL, the copies' own triggers left out); log.db's new events; for
each table, each key changed -- its row as it is now, or gone -- many changes to one row as one; events' counts
changed. At most LIMIT_CHANGES changes and LIMIT_EVENTS events or LIMIT_BYTES of them an answer, `more` saying there
is more. A position from before what was pruned: `fresh` (the copy starts again from a snapshot).

A COPY'S FIRST (`snapshot`): a file made of the database as it is now, in one read transaction -- each table's rows
with their rowids, its indexes and views; no trigger (a copy is written by its follower alone, the rows a trigger
writes coming as any row does) -- with its positions; sent in pieces, then let go of (server.py).

KEPT. CHANGES rows are kept KEEP_SECONDS, and past that only as long as a copy is still behind them (`prune`: the
service gives the least position of the copies listed once it has seen each); PRUNED keeps the last seq pruned.

    COPIES_FILE, copies(folder)   the copies the server keeps changes for: {id: {name, machine, scope}}
    enabled(folder)               whether changes are recorded
    ensure(conn, log=False)       the recording made where it is missing (a transaction of its own) -> tables new to it
    disable(conn)                 the recording taken away -> whether there was one
    recorded(conn)                whether the database has it
    changes(conn, since, log)     what changed after `since` (above) -> the answer (JSON-able)
    snapshot(conn, to, log)       `to` made as a copy of the database (above) -> its positions
    prune(conn, behind, now)      what no copy needs deleted -> how many
    apply(conn, answer, log)      (the copy's) a `changes` answer applied -> the tables to ask for whole
    held(conn), hold(conn, pos)   (the copy's) the position it holds, in POSITION
"""

import json
import os
import sqlite3
import time
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple, cast

from lighthouse.core.db.copy_config import COPIES_FILE as COPIES_FILE, copies as copies
from lighthouse.core.db.sql import value_out

FILES = ("log.db", "lighthouse.db", os.path.join("agents", "agents.db"), os.path.join("agents", "context.db"))
CHANGES = "_db_changes"
PRUNED = "_db_changes_pruned"
TRIGGER = "_db_changes_"                # each table's triggers: <TRIGGER><table>_i, _u, _d
COMMITS = "_db_service_commits"         # (server.py's): the service's own, never copied
EVENTS = "events"                       # log.db's
EVENTS_MUTABLE = ("tokens", "counted")  # what of an event changes in place (core/log/schema.py's MUTABLE)
NOT_COPIED = frozenset((CHANGES, PRUNED, COMMITS, "_db_copy", "_db_copy_mutations", "_db_copy_read_mutations", "_db_copy_table_positions", "sqlite_sequence", "sqlite_stat1", "sqlite_stat4"))
LIMIT_CHANGES = 20000
LIMIT_EVENTS = 5000
LIMIT_BYTES = 8 * 1024 * 1024
KEEP_SECONDS = 7 * 86400.0
CHUNK = 500


def enabled(folder: str) -> bool:
    try:
        return bool(copies(folder))
    except ValueError:
        return True                     # (unreadable: recording is kept, never lost by a bad file)


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _lit(name: str) -> str:
    return "'" + name.replace("'", "''") + "'"


def tables(conn: sqlite3.Connection) -> List[Tuple[str, Optional[List[str]]]]:
    """Each table recorded: (name, None) for a rowid table, keyed by its rowid; (name, its primary key's columns) for
    a WITHOUT ROWID one."""
    out: List[Tuple[str, Optional[List[str]]]] = []
    for name, sql in conn.execute("SELECT name, sql FROM sqlite_master WHERE type = 'table' ORDER BY name"):
        if name in NOT_COPIED or name.startswith("sqlite_") or not sql or sql.upper().startswith("CREATE VIRTUAL"):
            continue
        if "WITHOUT ROWID" in " ".join(sql.upper().split()):
            pk = [r[1] for r in sorted(conn.execute(f"PRAGMA table_info({_q(name)})"), key=lambda r: r[5]) if r[5]]
            out.append((name, pk))
        else:
            out.append((name, None))
    return out


def _key(row: str, pk: Optional[List[str]]) -> str:
    if pk is None:
        return f"{row}.rowid"
    return "json_array(" + ", ".join(f"{row}.{_q(c)}" for c in pk) + ")"


def trigger_sql(table: str, pk: Optional[List[str]], log: bool = False) -> List[str]:
    """The three triggers that record `table`'s changes (log.db's events: its counts' changes alone)."""
    t, name = _q(table), _lit(table)
    ins = f"INSERT INTO {CHANGES}(tbl, key) VALUES ({name}, {{k}});"
    if log and table == EVENTS:
        cols = ", ".join(EVENTS_MUTABLE)
        return [f"CREATE TRIGGER IF NOT EXISTS {_q(TRIGGER + table + '_u')} AFTER UPDATE OF {cols} ON {t} "
                f"BEGIN {ins.format(k=_key('NEW', pk))} END"]
    old, new = _key("OLD", pk), _key("NEW", pk)
    return [
        f"CREATE TRIGGER IF NOT EXISTS {_q(TRIGGER + table + '_i')} AFTER INSERT ON {t} BEGIN {ins.format(k=new)} END",
        f"CREATE TRIGGER IF NOT EXISTS {_q(TRIGGER + table + '_u')} AFTER UPDATE ON {t} BEGIN "
        f"INSERT INTO {CHANGES}(tbl, key) SELECT {name}, {old} WHERE {old} IS NOT {new}; {ins.format(k=new)} END",
        f"CREATE TRIGGER IF NOT EXISTS {_q(TRIGGER + table + '_d')} AFTER DELETE ON {t} BEGIN {ins.format(k=old)} END",
    ]


def recorded(conn: sqlite3.Connection) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (CHANGES,)).fetchone() \
        is not None


def _triggered(conn: sqlite3.Connection) -> Set[str]:
    return {r[0] for r in conn.execute("SELECT tbl_name FROM sqlite_master WHERE type = 'trigger' AND "
                                       "substr(name, 1, ?) = ?", (len(TRIGGER), TRIGGER))}


def missing(conn: sqlite3.Connection) -> List[Tuple[str, Optional[List[str]]]]:
    """The tables whose changes are not recorded yet (all of them where the recording is not there)."""
    if not recorded(conn):
        return tables(conn)
    have = _triggered(conn)
    return [(n, pk) for n, pk in tables(conn) if n not in have]


def ensure(conn: sqlite3.Connection, log: bool = False) -> List[str]:
    """The recording made where it is missing, in a transaction of its own (BEGIN IMMEDIATE: the caller's connection
    in autocommit) -> the tables new to it, each recorded once as a whole."""
    if conn.in_transaction:
        raise sqlite3.ProgrammingError("ensure runs a transaction of its own")
    if recorded(conn) and not missing(conn):
        return []
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute(f"CREATE TABLE IF NOT EXISTS {CHANGES} (seq INTEGER PRIMARY KEY AUTOINCREMENT, tbl TEXT NOT NULL, "
                     "key, at INTEGER NOT NULL DEFAULT (CAST(strftime('%s', 'now') AS INTEGER)))")
        conn.execute(f"CREATE TABLE IF NOT EXISTS {PRUNED} (through INTEGER NOT NULL)")
        new = missing(conn)
        for name, pk in new:
            for sql in trigger_sql(name, pk, log):
                conn.execute(sql)
            if not (log and name == EVENTS):
                conn.execute(f"INSERT INTO {CHANGES}(tbl, key) VALUES (?, NULL)", (name,))
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    return [n for n, _ in new]


def disable(conn: sqlite3.Connection) -> bool:
    """The recording taken away (its triggers and tables), in a transaction of its own -> whether there was one."""
    names = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'trigger' AND substr(name, 1, ?)"
                                        " = ?", (len(TRIGGER), TRIGGER))]
    if not names and not recorded(conn):
        return False
    conn.execute("BEGIN IMMEDIATE")
    try:
        for n in names:
            conn.execute(f"DROP TRIGGER IF EXISTS {_q(n)}")
        conn.execute(f"DROP TABLE IF EXISTS {CHANGES}")
        conn.execute(f"DROP TABLE IF EXISTS {PRUNED}")
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    return True


# -------------------------------------------------------------------------------------------- what a copy asks


def schema(conn: sqlite3.Connection) -> List[List[Any]]:
    """The database's objects as a copy makes them: [type, name, tbl_name, sql] -- tables first, then the rest in the
    order made -- the recording's own, SQLite's and the service's left out."""
    rows = conn.execute("SELECT type, name, tbl_name, sql FROM sqlite_master WHERE sql IS NOT NULL "
                        "ORDER BY CASE type WHEN 'table' THEN 0 WHEN 'index' THEN 1 WHEN 'view' THEN 2 ELSE 3 END, "
                        "rowid").fetchall()
    return [list(r) for r in rows if not (r[1] in NOT_COPIED or r[2] in NOT_COPIED or r[1].startswith("sqlite_")
                                          or (r[0] == "trigger" and r[1].startswith(TRIGGER)))]


def usable(conn: sqlite3.Connection, keep: Optional[Dict[str, Optional[str]]]
           ) -> Tuple[Optional[Dict[str, Optional[str]]], List[str]]:
    """`keep` less the tables whose rule does not read on this database -- those sent empty, never whole -> (what is
    kept, the tables left out so). A column a rule names that the table has not got yet (the log's p_channel, made as
    the first event carrying it is declared) is NULL in each of its rows: the rule read so (no channel: only what its
    rule keeps of rows with none)."""
    if keep is None:
        return None, []
    from lighthouse.core.db import scope as scopes
    out: Dict[str, Optional[str]] = {}
    left: List[str] = []
    have = {n for n, _ in tables(conn)}
    for t, rule in keep.items():
        if t not in have:
            out[t] = rule
            continue
        for _ in range(4):                          # (a column a rule names, not made yet: NULL in every row)
            cond = scopes.condition(rule)
            try:
                conn.execute(f"SELECT 1 FROM {_q(t)}" + (f" WHERE {cond}" if cond else "") + " LIMIT 0").fetchall()
                out[t] = rule
                break
            except sqlite3.OperationalError as exc:
                gone = re.match(r"no such column: (?:\w+\.)?(\w+)$", str(exc))
                if gone is None or rule is None or not re.search(rf"\b{gone.group(1)}\b", rule):
                    left.append(t)
                    break
                rule = re.sub(rf"(?<![.\w]){gone.group(1)}\b", "NULL", rule)
        else:
            left.append(t)
    return out, left


def _columns(conn: sqlite3.Connection, table: str) -> List[str]:
    return [r[1] for r in conn.execute(f"PRAGMA table_info({_q(table)})")]


def _rows(conn: sqlite3.Connection, table: str, pk: Optional[List[str]], keys: Sequence[Any],
          cond: Optional[str] = None) -> Tuple[List[List[Any]], List[Any]]:
    """`keys`' rows as they are now ([rowid, *columns] for a rowid table, [*columns] for one WITHOUT ROWID), and the
    keys no longer there -- or, `cond` given, no longer meeting it (out of the copy's scope: scope.py)."""
    put: List[List[Any]] = []
    found: Set[Any] = set()
    also = f" AND ({cond})" if cond else ""
    if pk is None:
        for i in range(0, len(keys), CHUNK):
            part = [k for k in keys[i:i + CHUNK] if isinstance(k, int)]
            if not part:
                continue
            marks = ",".join("?" * len(part))
            for r in conn.execute(f"SELECT rowid, * FROM {_q(table)} WHERE rowid IN ({marks}){also}", part):
                found.add(r[0])
                put.append([value_out(v) for v in r])
        return put, [k for k in keys if k not in found]
    where = " AND ".join(f"{_q(c)} IS ?" for c in pk)
    gone: List[Any] = []
    for k in keys:
        try:
            values: Any = json.loads(k) if isinstance(k, str) else None
        except ValueError:
            values = None
        if not isinstance(values, list) or len(cast(List[Any], values)) != len(pk):
            continue
        r = conn.execute(f"SELECT * FROM {_q(table)} WHERE {where}{also}", cast(List[Any], values)).fetchone()
        if r is None:
            gone.append(k)
        else:
            put.append([value_out(v) for v in r])
    return put, gone


def _whole(conn: sqlite3.Connection, table: str, pk: Optional[List[str]], cond: Optional[str] = None
           ) -> List[List[Any]]:
    sql = f"SELECT rowid, * FROM {_q(table)}" if pk is None else f"SELECT * FROM {_q(table)}"
    return [[value_out(v) for v in r] for r in conn.execute(sql + (f" WHERE {cond}" if cond else ""))]


def position(conn: sqlite3.Connection, log: bool) -> Dict[str, Any]:
    """The database's position now: {seq, events, schema}."""
    seq = 0
    if recorded(conn):
        latest = conn.execute(f"SELECT max(seq) FROM {CHANGES}").fetchone()[0]
        pruned = conn.execute(f"SELECT max(through) FROM {PRUNED}").fetchone()[0]
        seq = max(latest or 0, pruned or 0)
    events = None
    if log and conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (EVENTS,)).fetchone():
        events = conn.execute(f"SELECT max(row_id) FROM {EVENTS}").fetchone()[0]
    return {"seq": seq, "events": events or 0, "schema": conn.execute("PRAGMA schema_version").fetchone()[0]}


def changes(conn: sqlite3.Connection, since: Dict[str, Any], log: bool = False,
            limits: Tuple[int, int, int] = (LIMIT_CHANGES, LIMIT_EVENTS, LIMIT_BYTES),
            keep: Optional[Dict[str, Optional[str]]] = None, joined: bool = False) -> Dict[str, Any]:
    """What changed after `since` (module doc; `since["whole"]`: tables the copy asks for whole -- one it had to make
    again), read in one transaction of `conn`'s (a connection in autocommit) -> {schema, objects?, shapes?, seq,
    events, rows: {table: {columns, rowid, put, gone, whole}}, new_events?: {columns, rows}, counts?: [[row_id,
    tokens, counted]], more, fresh}: `objects` and `shapes` (each table's PRAGMA table_info: name, type, notnull,
    default, pk) where the schema moved since `since["schema"]`. `keep` (a copy by group: scope.py, its temp tables
    filled by the caller): {table: the condition its rows are sent by (None: every row)}, a table absent never sent,
    a row no longer meeting it sent as gone; `joined`: the rows of the channels joining the copy (scope.JOINED) sent
    whole too, and their earlier events -- `fresh` where those are more than scope.JOIN_EVENTS."""
    limit_changes, limit_events, limit_bytes = limits
    conn.execute("BEGIN")
    try:
        if not recorded(conn):
            return {"fresh": True, "why": "this database's changes are not recorded (no copy is listed)"}
        seq0 = int(since.get("seq") or 0)
        ev0 = int(since.get("events") or 0)
        pruned = conn.execute(f"SELECT max(through) FROM {PRUNED}").fetchone()[0] or 0
        if seq0 < pruned:
            return {"fresh": True, "why": f"its position ({seq0}) is before what was pruned ({pruned})"}
        out: Dict[str, Any] = {"fresh": False, "more": False}
        version = conn.execute("PRAGMA schema_version").fetchone()[0]
        out["schema"] = version
        if since.get("schema") != version:
            out["objects"] = schema(conn)
            out["shapes"] = {n: [list(r)[1:6] for r in conn.execute(f"PRAGMA table_info({_q(n)})")]
                             for n, _ in tables(conn)}
        top = conn.execute(f"SELECT max(seq) FROM {CHANGES}").fetchone()[0] or 0
        cut = conn.execute(f"SELECT seq FROM {CHANGES} WHERE seq > ? ORDER BY seq LIMIT 1 OFFSET ?",
                           (seq0, max(0, limit_changes - 1))).fetchone()
        through = cut[0] if cut else top
        if cut and through < top:
            out["more"] = True
        out["seq"] = max(through, seq0)
        keyed: Dict[str, Dict[Any, bool]] = {}
        wholes: Set[str] = set()
        for tbl, key in conn.execute(f"SELECT tbl, key FROM {CHANGES} WHERE seq > ? AND seq <= ? GROUP BY tbl, key",
                                     (seq0, through)):
            if key is None:
                wholes.add(tbl)
            else:
                keyed.setdefault(tbl, {})[key] = True
        wholes |= {str(t) for t in since.get("whole") or ()}     # (a copy's: a table it made again)
        shapes = dict(tables(conn))
        from lighthouse.core.db import scope as scopes     # (core's own: the rules' words)
        keep, unkept = usable(conn, keep)
        if unkept:
            out["unkept"] = unkept
        kept = keep

        def cond_of(t: str) -> Optional[str]:
            return None if kept is None else scopes.condition(kept.get(t))

        def sent(t: str) -> bool:
            return kept is None or t in kept
        rows: Dict[str, Any] = {}
        counts: List[List[Any]] = []
        if joined and keep is not None and log and EVENTS in shapes and keep.get(EVENTS):
            older = conn.execute(f"SELECT count(*) FROM {EVENTS} WHERE row_id <= ? AND "
                                 f"({scopes.condition(keep[EVENTS], joined=True)})", (ev0,)).fetchone()[0]
            if older > scopes.JOIN_EVENTS:
                return {"fresh": True, "why": f"channels joined the copy's groups with {older} earlier events"}
        outside = sorted(t for t in set(keyed) | wholes if t in shapes and not sent(t))
        if outside:
            out["outside"] = outside                     # (changed, but no rule keeps them in a copy by group)
        for tbl in sorted(set(keyed) | wholes | (set(keep or ()) if joined else set())):
            if tbl not in shapes or not sent(tbl):       # (dropped since: the schema says so; out of its scope)
                continue
            pk = shapes[tbl]
            cond = cond_of(tbl)
            entry: Dict[str, Any] = {"columns": _columns(conn, tbl), "rowid": pk is None, "put": [], "gone": []}
            if tbl in wholes:
                entry["whole"] = True
                entry["put"] = _whole(conn, tbl, pk, cond)
            elif log and tbl == EVENTS:
                keys = [k for k in keyed.get(tbl, ()) if isinstance(k, int) and k <= ev0]   # (newer: whole, below)
                also = f" AND ({cond})" if cond else ""
                for i in range(0, len(keys), CHUNK):
                    part = keys[i:i + CHUNK]
                    marks = ",".join("?" * len(part))
                    counts += [list(r) for r in conn.execute(
                        f"SELECT row_id, {', '.join(EVENTS_MUTABLE)} FROM {EVENTS} WHERE row_id IN ({marks}){also}",
                        part)]
                if joined and keep is not None and keep.get(EVENTS):     # (the joining channels' earlier events)
                    j = scopes.condition(keep[EVENTS], joined=True)
                    entry["put"] = _whole(conn, tbl, pk, f"row_id <= {int(ev0)} AND ({j})")
                    if entry["put"]:
                        rows[tbl] = entry
                continue
            elif tbl in keyed:
                entry["put"], entry["gone"] = _rows(conn, tbl, pk, list(keyed[tbl]), cond)
            rule = keep.get(tbl) if keep is not None else None
            if joined and rule and not entry.get("whole") and "{channels}" in rule:
                have = {r[0] for r in entry["put"]} if pk is None else None
                more = _whole(conn, tbl, pk, scopes.condition(rule, joined=True))
                entry["put"] += [r for r in more if have is None or r[0] not in have]
            if entry["put"] or entry["gone"] or entry.get("whole"):
                rows[tbl] = entry
        for (_db, src), dst in scopes.DEPENDS.items():  # (a row kept because a kept one refers to it)
            if keep is None or src not in rows or dst not in shapes or dst not in keep:
                continue
            ids = scopes.referred(conn, src, rows[src]["columns"], rows[src]["put"])
            if ids:
                put, _ = _rows(conn, dst, shapes[dst], sorted(set(ids)), cond_of(dst))
                entry = rows.setdefault(dst, {"columns": _columns(conn, dst), "rowid": shapes[dst] is None,
                                              "put": [], "gone": []})
                have = {r[0] for r in entry["put"]}
                entry["put"] += [r for r in put if r[0] not in have]
        out["rows"] = rows
        if counts:
            out["counts"] = counts
        out["events"] = ev0
        if log and EVENTS in shapes and sent(EVENTS):
            cols = _columns(conn, EVENTS)
            got: List[List[Any]] = []
            size = 0
            last = ev0
            ecut = conn.execute(f"SELECT max(row_id) FROM {EVENTS}").fetchone()[0] or ev0
            cond = cond_of(EVENTS)
            also = f" AND ({cond})" if cond else ""
            cur = conn.execute(f"SELECT * FROM {EVENTS} WHERE row_id > ? AND row_id <= ?{also} ORDER BY row_id LIMIT ?",
                               (ev0, ecut, limit_events + 1))
            for r in cur:
                if len(got) >= limit_events or (got and size >= limit_bytes):
                    out["more"] = True
                    break
                row = [value_out(v) for v in r]
                size += sum(len(v) if isinstance(v, str) else 8 for v in r if v is not None)
                got.append(row)
                last = r[0]
            cur.close()
            out["events"] = last if out["more"] else max(ecut, ev0)     # (past those left out, once all are sent)
            if got:
                out["new_events"] = {"columns": cols, "rows": got}
        return out
    finally:
        conn.execute("COMMIT")


# -------------------------------------------------------------------------------------------- a copy's first


def snapshot(conn: sqlite3.Connection, to: str, log: bool = False,
             keep: Optional[Dict[str, Optional[str]]] = None) -> Dict[str, Any]:
    """`to` (a new file) made a copy of `conn`'s database as it is now, in one read transaction: each table's rows (a
    rowid table's with their rowids), then its indexes and views; `keep` (a copy by group: scope.py, its temp tables
    filled by the caller): {table: the condition its rows are kept by (None: all)}, a table absent made empty (none:
    every row of every table) -> the database's position the copy holds."""
    from lighthouse.core.db import scope as scopes
    if os.path.exists(to):
        raise FileExistsError(to)
    conn.execute("ATTACH DATABASE ? AS copy", (to,))
    conn.execute("PRAGMA copy.secure_delete = ON")     # (a row it deletes later, zeroed: never left in a free page)
    try:
        conn.execute("BEGIN")
        try:
            objects = schema(conn)
            shapes = dict(tables(conn))
            keep, unkept = usable(conn, keep)
            for kind, name, _tbl, sql in objects:
                if kind == "table":
                    conn.execute(_in_copy(sql, name))
            for kind, name, _tbl, sql in objects:
                if kind != "table" or name not in shapes:
                    continue
                cols = ", ".join(_q(c) for c in _columns(conn, name))
                if keep is not None and name not in keep:
                    continue                            # (out of its scope: made, empty)
                cond = scopes.condition(keep.get(name)) if keep is not None else None
                where = f" WHERE {cond}" if cond else ""
                if shapes[name] is None:
                    conn.execute(f"INSERT INTO copy.{_q(name)}(rowid, {cols}) SELECT rowid, {cols} FROM main.{_q(name)}"
                                 f"{where}")
                else:
                    conn.execute(f"INSERT INTO copy.{_q(name)}({cols}) SELECT {cols} FROM main.{_q(name)}{where}")
            for kind, name, _tbl, sql in objects:
                if kind in ("index", "view") or instead_of(kind, sql):     # (no trigger on a table: a copy is
                    conn.execute(_in_copy(sql, name))                        # written by its follower alone)
            pos = position(conn, log)
            if unkept:
                pos["unkept"] = unkept
        finally:
            conn.execute("COMMIT")
    finally:
        conn.execute("DETACH DATABASE copy")
    return pos


_CREATE = re.compile(r"\s*CREATE\s+(?:UNIQUE\s+)?(?:TABLE|INDEX|VIEW|TRIGGER)\s+(?:IF\s+NOT\s+EXISTS\s+)?", re.I)


def instead_of(kind: str, sql: str) -> bool:
    """Whether an object is a view's INSTEAD OF trigger: kept in a copy -- a row a copy is sent never fires it (it
    fires on a write to the view alone), and a read-only session's writes kept apart (overlay.py) may go through it."""
    return kind == "trigger" and " INSTEAD OF " in " ".join(sql.upper().split())


def _in_copy(sql: str, name: str) -> str:
    """An object's CREATE statement (a table's, an index's, a view's), made in the attached copy: its name given the
    schema `copy.`."""
    m = _CREATE.match(sql)
    if m is None:
        raise ValueError(f"can't make {name} in the copy: {sql[:80]}")
    return sql[:m.end()] + "copy." + sql[m.end():]


# -------------------------------------------------------------------------------------------- kept


def prune(conn: sqlite3.Connection, behind: Optional[int], now: Optional[float] = None,
          keep: float = KEEP_SECONDS) -> int:
    """CHANGES rows no copy needs deleted, in a transaction of its own: those older than `keep` seconds, and those at
    or before `behind` (the least position of the copies seen; None: no copy seen, the age alone) -> how many."""
    if not recorded(conn):
        return 0
    now = time.time() if now is None else now
    conn.execute("BEGIN IMMEDIATE")
    try:
        old = conn.execute(f"SELECT max(seq) FROM {CHANGES} WHERE at < ?", (int(now - keep),)).fetchone()[0] or 0
        through = max(old, behind or 0)
        top = conn.execute(f"SELECT max(seq) FROM {CHANGES}").fetchone()[0] or 0
        through = min(through, top)
        if through <= 0:
            conn.execute("COMMIT")
            return 0
        n = conn.execute(f"DELETE FROM {CHANGES} WHERE seq <= ?", (through,)).rowcount
        conn.execute(f"DELETE FROM {PRUNED}")
        conn.execute(f"INSERT INTO {PRUNED}(through) VALUES (?)", (through,))
        conn.execute("COMMIT")
        return n
    except BaseException:
        conn.execute("ROLLBACK")
        raise


# -------------------------------------------------------------------------------------------- a copy kept


POSITION = "_db_copy"                   # a copy's own: its position, one row


def held(conn: sqlite3.Connection) -> Optional[Dict[str, Any]]:
    """The position a copy holds: {seq, events, schema, scope, channels} (None: not a copy yet) -- `scope` and
    `channels` a copy by group's (scope.py)."""
    try:
        r = conn.execute(f"SELECT seq, events, schema, scope, channels FROM {POSITION}").fetchone()
    except sqlite3.OperationalError:
        return None
    if not r:
        return None
    out = {"seq": r[0], "events": r[1], "schema": r[2], "scope": r[3]}
    if r[4] is not None:
        out["channels"] = json.loads(r[4])
    return out


def hold(conn: sqlite3.Connection, pos: Dict[str, Any]) -> None:
    """The position a copy holds set (in the caller's transaction): what `held` reads; a key absent, kept as it was."""
    was = held(conn) or {}
    conn.execute(f"CREATE TABLE IF NOT EXISTS {POSITION} (seq INTEGER, events INTEGER, schema INTEGER, at REAL, "
                 "scope TEXT, channels TEXT)")
    conn.execute(f"DELETE FROM {POSITION}")
    chans = pos["channels"] if "channels" in pos else was.get("channels")
    conn.execute(f"INSERT INTO {POSITION} VALUES (?, ?, ?, ?, ?, ?)",
                 (int(pos.get("seq") or 0), int(pos.get("events") or 0), pos.get("schema"), time.time(),
                  pos.get("scope") or was.get("scope"), None if chans is None else json.dumps(sorted(chans))))


def _value(v: Any) -> Any:
    from lighthouse.core.db.sql import value_in
    return value_in(v)


def _shape(conn: sqlite3.Connection, table: str) -> List[List[Any]]:
    return [list(r)[1:6] for r in conn.execute(f"PRAGMA table_info({_q(table)})")]


def _objects(conn: sqlite3.Connection) -> Dict[str, Tuple[str, str]]:
    return {r[1]: (r[0], r[3]) for r in conn.execute("SELECT type, name, tbl_name, sql FROM sqlite_master WHERE sql "
                                                      "IS NOT NULL AND name NOT LIKE 'sqlite\\_%' ESCAPE '\\'")}


def _schema_applied(conn: sqlite3.Connection, objects: List[List[Any]], shapes: Dict[str, List[List[Any]]]
                    ) -> List[str]:
    """The copy's schema made the server's (`objects`, `shapes`: a `changes` answer's): a table added, a column added
    at its end (ALTER TABLE ADD COLUMN, as the server did), an index or view made, changed or dropped, a table dropped;
    a table changed otherwise made again, empty -> the tables made again, to be asked for whole."""
    have = _objects(conn)
    want = {o[1]: o for o in objects}
    again: List[str] = []
    for kind, name, _tbl, sql in objects:
        if kind != "table" or name in NOT_COPIED or name == POSITION:
            continue
        if name not in have:
            conn.execute(sql)
            again.append(name)
            continue
        if have[name][1] == sql:
            continue
        mine, theirs = _shape(conn, name), shapes.get(name) or []
        if len(theirs) > len(mine) and theirs[:len(mine)] == mine:
            for col, typ, notnull, default, _pk in theirs[len(mine):]:
                d = f"{_q(col)} {typ or ''}".rstrip()
                if default is not None:
                    d += f" DEFAULT {default}"
                if notnull:
                    d += " NOT NULL"
                conn.execute(f"ALTER TABLE {_q(name)} ADD COLUMN {d}")
        elif theirs != mine:
            for iname, (ikind, _isql) in list(have.items()):
                if ikind in ("index", "trigger") and conn.execute(
                        "SELECT tbl_name FROM sqlite_master WHERE name = ?", (iname,)).fetchone() == (name,):
                    conn.execute(f"DROP {ikind.upper()} IF EXISTS {_q(iname)}")
            conn.execute(f"DROP TABLE {_q(name)}")
            conn.execute(sql)
            again.append(name)
    have = _objects(conn)
    for name, (kind, sql) in have.items():          # gone from the server, or changed, dropped -- and every trigger
        if name == POSITION:
            continue
        if kind == "table":
            if name not in want:
                conn.execute(f"DROP TABLE IF EXISTS {_q(name)}")
        elif kind == "trigger" and not instead_of(kind, sql) or name not in want or want[name][0] != kind \
                or want[name][3] != sql:
            conn.execute(f"DROP {kind.upper()} IF EXISTS {_q(name)}")
    have = _objects(conn)
    for kind, name, _tbl, sql in objects:
        if (kind in ("index", "view") or instead_of(kind, sql)) and name not in have:
            conn.execute(sql)
    return again


def _event_mutations(conn: sqlite3.Connection, answer: Dict[str, Any], rows: Dict[str, Dict[str, Any]]) -> None:
    """Keys of changed event metadata for local readers with their own row numbers.
    Keep a bounded window. A reader behind its base reconciles the full snapshot."""
    seq = int(answer.get("seq") or 0)
    previous = held(conn)
    before = int(previous["seq"]) if previous else 0
    if seq <= before and not rows and not answer.get("counts"):
        return
    withdrawn = rows.get("_withdrawn") or {}
    ids = {int(r[0]) for r in answer.get("counts") or ()}
    ids.update(int(r[0]) for r in withdrawn.get("put") or ())
    ids.update(int(k) for k in withdrawn.get("gone") or ())
    changed_rows(conn, "_db_copy_mutations", ids, seq, before,
                 bool(withdrawn.get("whole") or (rows.get(EVENTS) or {}).get("whole")))


def changed_rows(conn: sqlite3.Connection, table: str, ids: Iterable[int], seq: int, before: int,
                 whole: bool) -> None:
    """Bounded keys for a local reader whose rows use a different namespace. Row zero is the oldest valid cursor."""
    conn.execute(f"CREATE TABLE IF NOT EXISTS {table} (row_id INTEGER PRIMARY KEY, seq INTEGER NOT NULL)")
    conn.execute(f"INSERT OR IGNORE INTO {table} VALUES (0,?)", (before,))
    if whole:
        conn.execute(f"UPDATE {table} SET seq=? WHERE row_id=0", (seq,))
    if ids:
        conn.executemany(f"INSERT OR REPLACE INTO {table} VALUES (?,?)", [(i, seq) for i in ids])
    if seq - before >= LIMIT_CHANGES or seq // LIMIT_CHANGES != before // LIMIT_CHANGES:
        floor = max(0, seq - 2 * LIMIT_CHANGES)
        conn.execute(f"DELETE FROM {table} WHERE row_id>0 AND seq<=?", (floor,))
        conn.execute(f"UPDATE {table} SET seq=max(seq,?) WHERE row_id=0", (floor,))


def apply(conn: sqlite3.Connection, answer: Dict[str, Any], log: bool = False) -> List[str]:
    """A `changes` answer applied to a copy, in the caller's transaction: its schema, then each table's rows -- gone
    ones deleted, the rest put as they are (a whole table's emptied first) -- the new events, the counts, and the
    position it reached -> the tables it had to make again, to ask for whole (since["whole"]) next."""
    again: List[str] = []
    if answer.get("objects") is not None:
        again = _schema_applied(conn, answer["objects"], answer.get("shapes") or {})
    rows_of: Dict[str, Dict[str, Any]] = answer.get("rows") or {}
    for tbl, entry in rows_of.items():
        cols: List[str] = entry["columns"]
        t = _q(tbl)
        names = ", ".join(_q(c) for c in cols)
        if entry.get("whole"):
            conn.execute(f"DELETE FROM {t}")
        gone_of: List[Any] = entry.get("gone") or []
        put_of: List[List[Any]] = entry.get("put") or []
        if entry.get("rowid"):
            gone = [k for k in gone_of if isinstance(k, int)]
            for i in range(0, len(gone), CHUNK):
                part = gone[i:i + CHUNK]
                conn.execute(f"DELETE FROM {t} WHERE rowid IN ({','.join('?' * len(part))})", part)
            marks = ",".join("?" * (len(cols) + 1))
            conn.executemany(f"INSERT OR REPLACE INTO {t}(rowid, {names}) VALUES ({marks})",
                             ([_value(v) for v in r] for r in put_of))
        else:
            pk = [r[1] for r in sorted(conn.execute(f"PRAGMA table_info({t})"), key=lambda r: r[5]) if r[5]]
            where = " AND ".join(f"{_q(c)} IS ?" for c in pk)
            for k in gone_of:
                values: Any = json.loads(k) if isinstance(k, str) else None
                if isinstance(values, list) and len(cast(List[Any], values)) == len(pk):
                    conn.execute(f"DELETE FROM {t} WHERE {where}", cast(List[Any], values))
            marks = ",".join("?" * len(cols))
            conn.executemany(f"INSERT OR REPLACE INTO {t}({names}) VALUES ({marks})",
                             ([_value(v) for v in r] for r in put_of))
    new: Optional[Dict[str, Any]] = answer.get("new_events")
    if new and new.get("rows"):
        names = ", ".join(_q(c) for c in new["columns"])
        marks = ",".join("?" * len(new["columns"]))
        conn.executemany(f"INSERT OR REPLACE INTO {EVENTS}({names}) VALUES ({marks})",
                         ([_value(v) for v in r] for r in new["rows"]))
    if answer.get("counts"):
        conn.executemany(f"UPDATE {EVENTS} SET {EVENTS_MUTABLE[0]} = ?, {EVENTS_MUTABLE[1]} = ? WHERE row_id = ?",
                         ((r[1], r[2], r[0]) for r in answer["counts"]))
    if rows_of:
        conn.execute("CREATE TABLE IF NOT EXISTS _db_copy_table_positions (tbl TEXT PRIMARY KEY, seq INTEGER)")
        conn.executemany("INSERT OR REPLACE INTO _db_copy_table_positions VALUES (?,?)",
                         [(t, answer.get("seq")) for t in rows_of])
    if "_reads" in rows_of:
        entry = rows_of["_reads"]
        changed_rows(conn, "_db_copy_read_mutations", [r[0] for r in entry.get("put", ())],
                     int(answer["seq"]), (held(conn) or {}).get("seq", 0), bool(entry.get("whole")))
    if log:
        _event_mutations(conn, answer, rows_of)
    pos = {k: answer.get(k) for k in ("seq", "events", "schema", "scope")}
    if "channels" in answer:
        pos["channels"] = answer["channels"]
    hold(conn, pos)
    return again
