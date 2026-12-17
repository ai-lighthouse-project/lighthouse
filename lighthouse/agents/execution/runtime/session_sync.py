"""Durable session rows of this instance awaiting the data server's acknowledgement.

The runtime reads a pending row over its replica. Revisions are allocated in the
same transaction as the row and survive its retirement. The server compares
revisions even when an earlier upload's reply never reached this copy.

A row the server refuses for good (an IntegrityError of its write: the session
deleted there, its group changed there, another creation under its id) is kept
as refused, with why (`not_kept`), and never sent again: it is left out of the
rows read here and of the uploads, so this copy shows the server's session as
it is, Chat says what was not kept, and the other rows go on at their pace. A
refusal that is not for good (the server not reached, the session outside the
copy's scope for now) is tried again.

A session the platform opened while the server was not reached was launched
without its claim (launching.py's `claim`: which process has it open is the
server's to keep); the claim is owed here (`owe_claim`) and made as soon as
the server answers (`pay_claim`: each round, and at the process's next
`claims.hold`).
"""
import fcntl
import json
import sqlite3
import threading
import time
from contextlib import closing
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Set

from lighthouse.agents import db
from lighthouse.core import home
from lighthouse.core.db import changes
from lighthouse.core.db.client import DbDown

Row = Dict[str, Any]

# How often `run` looks again at a home whose data is no copy: it can become one while the agent service runs (a
# standby's data made a copy of a moved server's), and its pending rows are then uploaded without a restart.
UNCOPIED_WAIT = 2.0


def path(root: str) -> Optional[Path]:
    if not home.copied(root):
        return None
    from lighthouse.core.db.copy import identity_key
    return Path(root, "agents", "session-sync", identity_key(root), "pending.db")


def _open(file: Path) -> sqlite3.Connection:
    file.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(file)
    try:
        conn.execute("PRAGMA synchronous=FULL")
        conn.execute("CREATE TABLE IF NOT EXISTS pending (id TEXT PRIMARY KEY, revision INTEGER NOT NULL, "
                     "row TEXT NOT NULL, through INTEGER)")
        conn.execute("CREATE TABLE IF NOT EXISTS revisions (id TEXT PRIMARY KEY, revision INTEGER NOT NULL)")
        _refused_table(conn)
    except BaseException:
        conn.close()
        raise
    return conn


def _owed_table(conn: sqlite3.Connection) -> None:
    conn.execute("CREATE TABLE IF NOT EXISTS owed_claims (session TEXT PRIMARY KEY, grp TEXT, pid INTEGER NOT NULL, "
                 "started TEXT NOT NULL)")


def owe_claim(root: str, group: Optional[str], session: str, process: Dict[str, Any]) -> None:
    """The platform's process `process` ({pid, started}) opened `session` while the server was not reached: its claim
    owed (module doc). None kept where the data is no copy (its claims are never the server's)."""
    file = path(root)
    if file is None:
        return
    with closing(_open(file)) as conn, conn:
        _owed_table(conn)
        conn.execute("INSERT OR REPLACE INTO owed_claims VALUES (?,?,?,?)",
                     (session, group, process["pid"], process["started"]))


def pay_claim(root: str, session: str, process: Optional[Dict[str, Any]] = None) -> Optional[bool]:
    """The claim owed for `session` (by `process`, where given) made now: True, claimed; False, refused -- another
    process that runs has it (a terminal opened it as the server came back): the platform's process finds it taken
    over at its next hold, as when a terminal takes over an idle agent; None, none owed, its process ended (no longer
    owed), or the server still not reached (owed still)."""
    file = path(root)
    if file is None or not file.exists():
        return None
    with closing(sqlite3.connect(file)) as conn:
        found = conn.execute("SELECT grp,pid,started FROM owed_claims WHERE session=?", (session,)).fetchone() \
            if db.has(conn, "owed_claims") else None
    if found is None or (process is not None and (found[1], found[2]) != (process["pid"], process["started"])):
        return None
    from lighthouse.agents.execution.runtime import claims
    owed = {"pid": found[1], "started": found[2]}
    got: Optional[Dict[str, Any]] = None
    if claims.alive(found[1], found[2]) is not False:
        try:
            got = claims.claim(session, owed, "launcher", home=root)
        except DbDown:
            return None
    with closing(sqlite3.connect(file)) as conn, conn:
        conn.execute("DELETE FROM owed_claims WHERE session=? AND pid=? AND started=?", (session, *found[1:]))
    if got is None:
        return None
    if got.get("claimed"):
        claims.told(found[0], root)
        return True
    return False


def _pay_claims(root: str, file: Path, warn: Callable[[str], None]) -> None:
    """Each claim owed (module doc) made, the server answering: one refused said."""
    with closing(sqlite3.connect(file)) as conn:
        owed = [r[0] for r in conn.execute("SELECT session FROM owed_claims")] if db.has(conn, "owed_claims") else []
    for session in owed:
        if pay_claim(root, session) is False:
            warn(f"Session sync: session {session} was opened elsewhere as the server came back: this platform's "
                 "process gives it up at its next turn")


def _refused_table(conn: sqlite3.Connection) -> None:
    conn.execute("CREATE TABLE IF NOT EXISTS refused (id TEXT PRIMARY KEY, revision INTEGER NOT NULL, "
                 "reason TEXT NOT NULL, at REAL NOT NULL)")


class NotKept(sqlite3.IntegrityError):
    """The server refused a pending row for good (module doc): kept as refused, `reason` in plain words."""

    def __init__(self, sid: str, reason: str) -> None:
        super().__init__(f"session {sid} not kept on the server: {reason}")
        self.sid, self.reason = sid, reason


def _plainly(exc: sqlite3.IntegrityError) -> str:
    """Why the server refused, as Chat says it (`not_kept`)."""
    said = str(exc)
    if "no longer on the server" in said or "session was deleted" in said:
        return "it was deleted on the server meanwhile"
    if "changed its starting group" in said:
        return "its group was changed on the server meanwhile"
    if "different creation" in said:
        return "the server holds another agent under its id"
    return said


def not_kept(root: str) -> Dict[str, str]:
    """{session: why the server refused, for good, what this copy changed of it} (module doc); {} where none was, or
    the data is no copy."""
    file = path(root)
    if file is None or not file.exists():
        return {}
    with closing(sqlite3.connect(file)) as conn:
        if not db.has(conn, "refused"):
            return {}
        return {sid: reason for sid, reason in conn.execute("SELECT id,reason FROM refused")}


def _run_tables(conn: sqlite3.Connection) -> None:
    conn.execute("CREATE TABLE IF NOT EXISTS active_runs (id TEXT PRIMARY KEY, hash TEXT NOT NULL)")
    conn.execute("CREATE TABLE IF NOT EXISTS retired_runs (id TEXT, hash TEXT, sent INTEGER DEFAULT 0, "
                 "PRIMARY KEY (id,hash))")


def keep_run(file: Path, sid: str, digest: str) -> None:
    """Remember the server-confirmed hash before handing its credential to a local process."""
    with closing(_open(file)) as conn, conn:
        _run_tables(conn)
        conn.execute("INSERT OR REPLACE INTO active_runs (id,hash) VALUES (?,?)", (sid, digest))
        conn.execute("DELETE FROM retired_runs WHERE id=? AND hash=''", (sid,))


def retire(file: Path, sid: str, expected: Optional[str], local_only: bool = False) -> None:
    """Use the last locally confirmed mint after reattach. Never infer a retired hash from a replica."""
    with closing(_open(file)) as conn, conn:
        _run_tables(conn)
        conn.execute("BEGIN IMMEDIATE")
        if expected is None:
            found = conn.execute("SELECT hash FROM active_runs WHERE id=?", (sid,)).fetchone()
            expected = found[0] if found else ""
        conn.execute("INSERT OR IGNORE INTO retired_runs (id,hash) VALUES (?,?)", (sid, expected))
        conn.execute("DELETE FROM active_runs WHERE id=? AND hash=?", (sid, expected))
        if local_only:
            conn.execute("INSERT OR IGNORE INTO retired_runs (id,hash) VALUES (?,'')", (sid,))


def retirements(root: str, sid: Optional[str] = None) -> Dict[str, set[str]]:
    file = path(root)
    if file is None or not file.exists():
        return {}
    with closing(sqlite3.connect(file)) as conn:
        if not db.has(conn, "retired_runs"):
            return {}
        sql = "SELECT id,hash FROM retired_runs"
        found = conn.execute(sql) if sid is None else conn.execute(sql + " WHERE id=?", (sid,))
        retired: Dict[str, set[str]] = {}
        for agent, digest in found:
            retired.setdefault(agent, set()).add(digest)
        return retired


def _publish_retirements(root: str, file: Path) -> None:
    from . import run_tokens
    if not file.exists():
        return
    with closing(sqlite3.connect(file)) as conn:
        if not db.has(conn, "retired_runs"):
            return
        pending = list(conn.execute("SELECT id,hash FROM retired_runs WHERE sent=0"))
        for sid, digest in pending:
            if digest and not digest.startswith(run_tokens.ENDED):
                run_tokens.end_matching(sid, digest, root)
            with conn:
                conn.execute("UPDATE retired_runs SET sent=1 WHERE id=? AND hash=?", (sid, digest))


def add(file: Path, row: Row) -> None:
    sid = row["session_id"]
    with db.reading() as replica:
        pos = changes.held(replica) if replica is not None else None
    if not pos or not pos.get("scope"):
        raise sqlite3.OperationalError("this copy has no confirmed session scope")
    row = {**row, "_scope": pos["scope"]}
    with closing(_open(file)) as conn, conn:
        conn.execute("INSERT INTO revisions VALUES (?,1)", (sid,))
        conn.execute("INSERT INTO pending (id,revision,row) VALUES (?,1,?)", (sid, json.dumps(row)))


def rows(file: Optional[Path], sid: Optional[str] = None) -> Dict[str, Row]:
    if file is None or not file.exists():
        return {}
    with closing(sqlite3.connect(file)) as conn:
        if not db.has(conn, "pending"):
            return {}
        query = "SELECT id,row,through FROM pending WHERE " + (
            "id NOT IN (SELECT id FROM refused)" if db.has(conn, "refused") else "1")
        found = conn.execute(query) if sid is None else conn.execute(query + " AND id=?", (sid,))
        return {key: {**json.loads(raw), "_through": through} for key, raw, through in found}


def replica_row(root: str, sid: str) -> Optional[Row]:
    with db.reading(root=root, rows=True) as replica:
        if replica is None or not db.has(replica, "sessions"):
            return None
        found = replica.execute("SELECT * FROM sessions WHERE session_id=?", (sid,)).fetchone()
        return dict(found) if found is not None else None


def _same(pending: Row, replica: Row) -> bool:
    return all(pending.get(key) == replica.get(key) for key in ("instance", "created_at", "machine"))


def visible(root: str, pending: Dict[str, Row]) -> Dict[str, Row]:
    """An update can only overlay its owner row while that row is visible on this copy."""
    if not pending:
        return pending
    with db.reading(root=root, rows=True) as replica:
        pos = changes.held(replica) if replica is not None else None
        if replica is None or not pos or not pos.get("scope") or not db.has(replica, "sessions"):
            return {}
        has_owner = db.columns(replica, "sessions") >= {"session_id", "instance", "created_at", "machine"}
        if not has_owner:
            return {}
        has_deletions = db.has(replica, "session_tombstones")
        visible_rows: Dict[str, Row] = {}
        ids = list(pending)
        for start in range(0, len(ids), 400):
            batch = ids[start:start + 400]
            marks = ", ".join("?" for _ in batch)
            present = {r["session_id"]: dict(r) for r in replica.execute(
                f"SELECT * FROM sessions WHERE session_id IN ({marks})", batch
            )}
            deleted: set[Any] = {r[0] for r in replica.execute(
                f"SELECT id FROM session_tombstones WHERE id IN ({marks})", batch)} if has_deletions else set()
            for sid in batch:
                row = pending[sid]
                found = present.get(sid)
                if found is not None:
                    if _same(row, found) and row["group_name"] == found["group_name"]:
                        fields = row.get("_dirty", ())
                        visible_rows[sid] = {**found, **{field: row[field] for field in fields}}
                elif not row.get("_update_only") and sid not in deleted and (
                    row.get("_scope", "whole") == pos["scope"]
                    and (row.get("_through") is None or row["_through"] > pos["seq"])
                ):
                    visible_rows[sid] = row
        return visible_rows


def change(file: Path, root: str, sid: str, values: Row, instance: str) -> bool:
    # Read the base while serializing local changes. The uploader releases its transaction
    # during the RPC and retires a row only after the replica has applied it.
    with closing(_open(file)) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        found = conn.execute("SELECT revision,row,through FROM pending WHERE id=?", (sid,)).fetchone()
        replica = replica_row(root, sid)
        if found is not None:
            row = json.loads(found[1])
            if not visible(root, {sid: {**row, "_through": found[2]}}):
                raise sqlite3.OperationalError("the pending session is outside this copy's current scope")
            if replica is not None:
                row["_update_only"] = True
        elif replica is not None:
            row = {**replica, "_update_only": True}
        else:
            return False
        if row.get("instance") != instance or row.get("machine"):
            return False
        previous = conn.execute("SELECT revision FROM revisions WHERE id=?", (sid,)).fetchone()
        revision = max(found[0] if found else 0, previous[0] if previous else 0,
                       (replica or {}).get("sync_revision", 0)) + 1
        row.update(values)
        row["_dirty"] = sorted(set(row.get("_dirty", ())) | values.keys())
        conn.execute("INSERT INTO revisions VALUES (?,?) ON CONFLICT(id) DO UPDATE SET revision=excluded.revision",
                     (sid, revision))
        conn.execute("INSERT INTO pending VALUES (?,?,?,NULL) "
                     "ON CONFLICT(id) DO UPDATE SET revision=excluded.revision,row=excluded.row,through=NULL",
                     (sid, revision, json.dumps(row)))
        return True


def _upload(root: str, row: Row) -> int:
    from . import agents
    fields = [k for k in row if k in agents.COLUMNS or k in ("instance", "sync_revision")]
    mutable = [k for k in fields if k in row.get("_dirty", ()) and k in agents.CHANGES]
    mutable.append("sync_revision")
    sid = row["session_id"]
    with db.transaction(agents.TABLE, root=root) as remote:
        current = remote.execute(
            "SELECT instance,created_at,machine,sync_revision,group_name FROM sessions WHERE session_id=?", (sid,)
        ).fetchone()
        if current is not None:
            if current[:3] != (row["instance"], row["created_at"], row.get("machine")):
                raise sqlite3.IntegrityError(f"session {sid} belongs to a different creation")
            if current[4] != row["group_name"]:
                raise sqlite3.IntegrityError(f"session {sid} changed its starting group")
            if current[3] < row["sync_revision"]:
                remote.execute(
                    f"UPDATE sessions SET {', '.join(k + '=?' for k in mutable)} WHERE session_id=?",
                    (*[row[k] for k in mutable], sid))
        elif row.get("_update_only"):
            raise sqlite3.IntegrityError(f"session {sid} is no longer on the server")
        else:
            # The sessions insert trigger also protects against older copy clients.
            remote.execute(
                f"INSERT INTO sessions ({', '.join(fields)}) VALUES ({', '.join('?' for _ in fields)})",
                tuple(row[k] for k in fields))
        through = changes.position(remote, log=False)["seq"]
    return through


def _applied(root: str) -> Optional[Dict[str, Any]]:
    with db.reading(root=root) as replica:
        return changes.held(replica) if replica is not None else None


def publish(root: str, file: Path, sid: str) -> None:
    # Serialize uploads across processes. Readers and local writers never take this lock.
    with file.with_suffix(".lock").open("a") as guard, closing(sqlite3.connect(file)) as local:
        fcntl.flock(guard, fcntl.LOCK_EX)
        with local:
            _refused_table(local)
        while found := local.execute("SELECT revision,row,through FROM pending WHERE id=? "
                                     "AND id NOT IN (SELECT id FROM refused)", (sid,)).fetchone():
            revision, payload, through = found
            if through is None:
                row = json.loads(payload)
                if not visible(root, {sid: row}):
                    raise sqlite3.OperationalError(f"session {sid} is outside this copy's current scope")
                try:
                    through = _upload(root, {**row, "sync_revision": revision})
                except sqlite3.IntegrityError as exc:       # (for good: never sent again, Chat told)
                    reason = _plainly(exc)
                    with local:
                        local.execute("INSERT OR REPLACE INTO refused VALUES (?,?,?,?)",
                                      (sid, revision, reason, time.time()))
                    raise NotKept(sid, reason) from None
                with local:
                    if not local.execute("UPDATE pending SET through=? WHERE id=? AND revision=?",
                                         (through, sid, revision)).rowcount:
                        continue
            applied = _applied(root)
            if not applied or applied["seq"] < through:
                # The acknowledged row stays locally readable until replication applies it,
                # even if the caller can already carry out a server-authoritative action.
                return
            with local:
                if local.execute("DELETE FROM pending WHERE id=? AND revision=?", (sid, revision)).rowcount:
                    return


def flush(sid: str) -> None:
    root = home.HOME
    file = path(root)
    if file and rows(file, sid):
        publish(root, file, sid)


def flush_group(group: str) -> None:
    root = home.HOME
    file = path(root)
    if file:
        for sid, row in rows(file).items():
            if row["group_name"] == group:
                publish(root, file, sid)


def run(root: str, stop: threading.Event, warn: Callable[[str], None]) -> None:
    """Upload the instance's pending session rows until `stop`. Whether its data is a copy, and so where its pending
    rows are (`path`), is read again each round, not once as it starts: a home whose data became a copy after its
    agent service started (UNCOPIED_WAIT) has its new sessions uploaded all the same -- else none reached the server
    until that service was restarted, and another Lighthouse launching there never saw the session's owner."""
    previous: Set[str] = set()                     # what was said last round: each error said once while it lasts
    while not stop.is_set():
        said: Set[str] = set()
        down = False
        wait = 0.5
        try:
            file = path(root)
            if file is None:
                wait = UNCOPIED_WAIT
            else:
                _publish_retirements(root, file)
                _pay_claims(root, file, warn)
                for sid in rows(file):
                    if stop.is_set():
                        return
                    try:
                        publish(root, file, sid)
                    except NotKept as exc:              # for good: said once, never sent again (module doc)
                        warn(f"Session sync: {exc}")
                    except DbDown as exc:               # the server not reached: every row waits for it
                        said.add(str(exc))
                        down = True
                        break
                    except (OSError, sqlite3.Error) as exc:     # this row's alone: the others go on at their pace
                        said.add(str(exc))
        except (OSError, sqlite3.Error) as exc:
            said.add(str(exc))
            down = True
        for line in sorted(said - previous):
            warn(f"Session sync pending: {line}")
        previous = said
        stop.wait(4 if down else wait)
