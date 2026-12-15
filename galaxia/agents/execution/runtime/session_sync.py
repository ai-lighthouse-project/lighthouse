"""Local session creations awaiting acknowledgement by the data server and its replica.

The pending row is the session until the copy service has applied it. A worker
uploads a snapshot without holding the local transaction. Its revision makes
an acknowledgement harmless if the runtime changed the session in the meantime.
"""
import fcntl
import json
import sqlite3
import threading
from contextlib import closing
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from galaxia.agents import db
from galaxia.core import home
from galaxia.core.db import changes

Row = Dict[str, Any]

# How often `run` looks again at a home whose data is no copy: it can become one while the agent service runs (a
# standby's data made a copy of a moved server's), and its pending rows are then uploaded without a restart.
UNCOPIED_WAIT = 2.0


def path(root: str) -> Optional[Path]:
    if not home.copied(root):
        return None
    from galaxia.core.db.copy import identity_key
    return Path(root, "agents", "session-sync", identity_key(root), "pending.db")


def add(file: Path, row: Row) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(file)) as conn, conn:
        conn.execute("CREATE TABLE IF NOT EXISTS pending (id TEXT PRIMARY KEY, revision INTEGER NOT NULL, row TEXT NOT NULL, through INTEGER)")
        conn.execute("INSERT INTO pending (id,revision,row) VALUES (?,1,?)", (row["session_id"], json.dumps(row)))


def rows(file: Optional[Path], sid: Optional[str] = None) -> Dict[str, Row]:
    if file is None or not file.exists():
        return {}
    with closing(sqlite3.connect(file)) as conn:
        # A creator can be making this file while the list is read for the first time.
        if not db.has(conn, "pending"):
            return {}
        query = "SELECT id,row FROM pending"
        values = conn.execute(query) if sid is None else conn.execute(query + " WHERE id=?", (sid,))
        return {key: json.loads(row) for key, row in values}


def change(file: Optional[Path], sid: str, values: Row) -> bool:
    if file is None or not file.exists():
        return False
    with closing(sqlite3.connect(file)) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        if not db.has(conn, "pending"):
            return False
        found = conn.execute("SELECT row FROM pending WHERE id=?", (sid,)).fetchone()
        if not found:
            return False
        row = json.loads(found[0])
        row.update(values)
        conn.execute("UPDATE pending SET row=?,revision=revision+1,through=NULL WHERE id=?", (json.dumps(row), sid))
        return True


def _upload(root: str, row: Row) -> int:
    from . import agents
    fields = [k for k in row if k in agents.COLUMNS or k == "instance"]
    updates = ", ".join(f"{k}=excluded.{k}" for k in fields if k in agents.CHANGES)
    with closing(db.write(agents.TABLE, root=root)) as remote:
        result = remote.execute(
            f"INSERT INTO sessions ({', '.join(fields)}) VALUES ({', '.join('?' for _ in fields)}) "
            f"ON CONFLICT(session_id) DO UPDATE SET {updates} WHERE sessions.instance=excluded.instance",
            tuple(row[k] for k in fields))
        if not result.rowcount:
            raise sqlite3.IntegrityError(f"session {row['session_id']} belongs to another instance")
        return changes.position(remote, log=False)["seq"]


def publish(root: str, file: Path, sid: str, *, flushing: bool = False) -> None:
    # Serialize uploads across processes. Readers and local writers never take this lock.
    with file.with_suffix(".lock").open("a") as guard, closing(sqlite3.connect(file)) as local:
        fcntl.flock(guard, fcntl.LOCK_EX)
        while found := local.execute("SELECT revision,row,through FROM pending WHERE id=?", (sid,)).fetchone():
            revision, payload, through = found
            if through is None:
                through = _upload(root, json.loads(payload))
                with local:
                    if not local.execute("UPDATE pending SET through=? WHERE id=? AND revision=?",
                                         (through, sid, revision)).rowcount:
                        continue
            # A flush hands ownership to a subsequent server operation (discard or merge).
            if not flushing:
                with db.reading(root=root) as replica:
                    applied = changes.held(replica) if replica is not None else None
                if not applied or applied["seq"] < through:
                    return
            with local:
                if local.execute("DELETE FROM pending WHERE id=? AND revision=?", (sid, revision)).rowcount:
                    return


def flush(sid: str) -> None:
    root = home.HOME
    file = path(root)
    if file and rows(file, sid):
        publish(root, file, sid, flushing=True)


def flush_group(group: str) -> None:
    root = home.HOME
    file = path(root)
    if file:
        for sid, row in rows(file).items():
            if row["group_name"] == group:
                publish(root, file, sid, flushing=True)


def run(root: str, stop: threading.Event, warn: Callable[[str], None]) -> None:
    """Upload the instance's pending session rows until `stop`. Whether its data is a copy, and so where its pending
    rows are (`path`), is read again each round, not once as it starts: a home whose data became a copy after its
    agent service started (UNCOPIED_WAIT) has its new sessions uploaded all the same -- else none reached the server
    until that service was restarted, and another Lighthouse launching there never saw the session's owner."""
    previous = ""
    while not stop.is_set():
        error = ""
        wait = 0.5
        try:
            file = path(root)
            if file is None:
                wait = UNCOPIED_WAIT
            else:
                for sid in rows(file):
                    if stop.is_set():
                        return
                    try:
                        publish(root, file, sid)
                    except (OSError, sqlite3.Error) as exc:
                        error = str(exc)
        except (OSError, sqlite3.Error) as exc:
            error = str(exc)
        if error and error != previous:
            warn(f"Session sync pending: {error}")
        previous = error
        stop.wait(4 if error else wait)
