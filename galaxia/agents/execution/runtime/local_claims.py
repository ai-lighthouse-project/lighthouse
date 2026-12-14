"""Which process has each of this instance's own sessions open, decided on this machine (DESIGN: the offline work's
local claims). NOT IN USE BY DEFAULT: nothing here decides a claim until a home has been explicitly cut over
(`establish` with `enabled`), and no code path does that yet -- claims.py's server table stays the one authority, and
a copy whose server is not reached refuses to open a session (launching.py's `claim`).

Why it exists: claims.py keeps claims in the server's agents.db, so a copy that cannot reach its server can neither
make nor check one. A claim excludes processes of ONE machine (a holder is told alive by its pid and start, which
only its own machine can read), and a session is one instance's for good (runtime/agents.py's `instance`: nothing
reassigns it). So for the sessions an instance owns and runs on its own machine the decision can be this machine's.

THE STORE: <home>/agents/local-claims/claims.db, with a marker beside it (authority.json). Both are made together,
once, by `establish`, and never again implicitly: the marker names the store's random id, the instance and the copy's
generation (galaxia/core/db/copy.py's `identity_key`), and the database says the same of itself. A marker with no
database, a database made anew, another instance's or another generation's is NOT an empty store: `Unavailable`, and
every caller refuses. Nothing is ever taken for "no claims" because a file is missing.

WHAT IT DECIDES: the sessions `convert`ed into it, one at a time, each by an explicit act (its server claim drained
and fenced: the cutover's, not written yet). While a home is cut over, a session NOT converted is not decidable by
anyone here -- `Unavailable` -- rather than left on the older writable path.

ONE DECISION: `claim`, `hold` and `holder` each run in one BEGIN IMMEDIATE of that file, so the platform's runner, a
terminal's launcher and a model call's hook, in whatever processes, are serialized by SQLite's lock. The rules are
claims.py's, with what is not known never read as free:

    a holder whose running cannot be told        holds (refused)
    a holder that yields                         is sent SIGTERM and WAITED for (`wait` seconds, under the lock): the
                                                 session is taken only once that very process (pid and start) is
                                                 gone. A signal that fails, or a holder still there, refuses and
                                                 changes nothing
    a claimant whose identity cannot be read     Unavailable
    a process holds one session                  one it held before is let go, as claims.py

MIRROR: each decision gets the store's next number (`seq`); `pending` lists what the server's table should be told,
newest per session, and `mirrored(session, seq)` clears an entry only if no newer decision replaced it -- a delayed
write never stands for a newer claim. Nothing uploads yet.

WHAT THIS DOES NOT ESTABLISH (so it stays off): that no other home presents the same identity. A home folder copied
byte for byte carries the marker, the database and the generation, and reads as the same store. Telling the two
apart needs something outside the folder; until that exists, cutover is not offered.
Nor that the store is the one that was cut over: where the marker and the database were BOTH lost, or both restored
from an older copy, nothing in the folder can tell -- an absent pair reads as "never cut over", an old pair as current.
Activation therefore needs evidence of the cutover kept somewhere else (the server's), checked before a home is
treated as not cut over or its store as current. None exists yet.

    Unavailable                              what cannot be established: its caller refuses
    establish(home, instance, generation, enabled)   the store and its marker made, once (FileExistsError after)
    decides(home, session) -> bool           whether the session's claims are decided here (False: no cutover)
    convert(home, session)                   the session decided here from now on
    claim(home, session, process, by, ...)   as claims.py's `claim`
    hold(home, session, process, yields)     as claims.py's `hold`
    holder(home, session)                    as claims.py's `holder`, with `known` False where its running can't be told
    pending(home), mirrored(home, session, seq)   the mirror's queue
"""

import errno
import json
import os
import signal
import sqlite3
import time
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple, cast

FOLDER = "local-claims"
DB, MARKER = "claims.db", "authority.json"
WAIT = 5.0                          # seconds a taker waits, under the lock, for a yielding holder to be gone
LOCK_WAIT = 8.0                     # seconds a decision waits for another's

Alive = Callable[[Any, Any], Optional[bool]]
Kill = Callable[[int, int], None]


class Unavailable(Exception):
    """Whose a session is, or which process has it open, cannot be established on this machine: refuse."""


def folder(home: str) -> Path:
    return Path(home, "agents", FOLDER)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _alive(pid: Any, started: Any) -> Optional[bool]:
    """Whether the process `pid`, started at `started`, still runs: True; False ONLY where it is surely not that
    process -- no process has the pid, or one with another start has; None for everything that could not be read (its
    start, the boot's id, a /proc entry there and not readable, a read that failed for any other reason than the
    process being gone). recorded.py's own `alive` reads a /proc/<pid>/stat it could not open as "no such process":
    right for its callers, not for a claim, which None must never free."""
    from galaxia.utils.processes import recorded as typed_recorded     # (the supervisor's library: typed here, as read)
    recorded: Any = typed_recorded
    if not isinstance(pid, int) or not isinstance(started, str):
        return None
    if recorded.SYSTEM == "darwin" or not os.path.isdir(recorded.PROC):
        alive: Optional[bool] = recorded.alive(pid, started)           # (macOS: asked of the kernel; no /proc: None)
        return alive
    try:
        with open(os.path.join(recorded.PROC, str(pid), "stat"), "rb") as fh:
            raw = fh.read()
    except (FileNotFoundError, ProcessLookupError):
        return False                                                    # no process has that pid
    except OSError as exc:
        return False if exc.errno == errno.ESRCH else None              # (gone as it was read; else: not readable)
    fields = raw.decode("ascii", "replace").rsplit(")", 1)[-1].split()
    boot: Optional[str] = recorded._boot_id()
    if boot is None or len(fields) < 20:
        return None
    return started == f"{boot}:{fields[19]}"


def _marker(home: str) -> Optional[Dict[str, Any]]:
    """The home's marker; None where it has none (no cutover). Unavailable where it cannot be read."""
    try:
        with open(folder(home) / MARKER, encoding="utf-8") as fh:
            got: Any = json.load(fh)
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        raise Unavailable(f"this machine's claims marker cannot be read ({exc})") from None
    marker = cast(Dict[str, Any], got) if isinstance(got, dict) else {}
    if not all(isinstance(marker.get(k), str) and marker.get(k) for k in ("store", "instance", "generation")):
        raise Unavailable("this machine's claims marker is not one")
    return marker


def _binding(home: str) -> Tuple[str, str]:
    """(this instance, this copy's generation) as the home has them now. Unavailable where either is not known."""
    from galaxia.core.db.copy import identity_key
    try:
        generation = identity_key(home)
        with open(Path(home, "agents", "instance-registration.json"), encoding="utf-8") as fh:
            proof: Any = json.load(fh)
    except (OSError, ValueError, sqlite3.Error) as exc:
        raise Unavailable(f"which copy and instance this machine's home is cannot be read ({exc})") from None
    instance: Any = cast(Dict[str, Any], proof).get("instance") if isinstance(proof, dict) else None
    if not isinstance(instance, str) or not instance:
        raise Unavailable("this machine's home has no confirmed instance")
    return instance, generation


def establish(home: str, instance: str, generation: str, enabled: bool = False) -> str:
    """The store and its marker made, once -> the store's id. FileExistsError where either is there already: a store
    is never made over another. The database first, synced, then the marker, so a marker always names a database
    that was complete."""
    root = folder(home)
    root.mkdir(parents=True, exist_ok=True)
    if (root / MARKER).exists() or (root / DB).exists():
        raise FileExistsError(f"{root} holds a claims store already")
    store = uuid.uuid4().hex
    conn = sqlite3.connect(root / DB, isolation_level=None)
    try:
        conn.execute("PRAGMA synchronous=FULL")
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        conn.executemany("INSERT INTO meta VALUES (?, ?)",
                         [("store", store), ("instance", instance), ("generation", generation), ("seq", "0"),
                          ("enabled", "1" if enabled else "0")])
        conn.execute("CREATE TABLE decided (session TEXT PRIMARY KEY, since TEXT NOT NULL)")
        conn.execute("CREATE TABLE claims (session TEXT PRIMARY KEY, pid INTEGER NOT NULL, pid_started TEXT NOT NULL, "
                     "opened_at TEXT NOT NULL, opened_by TEXT, yields INTEGER NOT NULL DEFAULT 0, seq INTEGER NOT NULL)")
        conn.execute("CREATE TABLE mirror (session TEXT PRIMARY KEY, seq INTEGER NOT NULL)")
        conn.execute("COMMIT")
    finally:
        conn.close()
    part = root / f"{MARKER}.{os.getpid()}.tmp"
    with open(part, "w", encoding="utf-8") as fh:
        json.dump({"store": store, "instance": instance, "generation": generation, "enabled": bool(enabled)}, fh)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(part, root / MARKER)
    return store


def _open(home: str) -> Optional[sqlite3.Connection]:
    """The home's store, checked against its marker and against the home as it is now; None only where the home was
    never cut over: neither file there, or a store made and never enabled (its marker AND its database both say so).
    Anything else that is not a whole, matching, enabled store is Unavailable -- a marker with no database, a database
    with no marker, a marker that does not say plainly whether it is enabled, the two disagreeing: local proof that
    went missing never sends a session back to the server's table."""
    path = folder(home) / DB
    marker = _marker(home)
    if marker is None:
        if path.exists():
            raise Unavailable(f"this machine's claims store {path} has lost its marker: it decides nothing until that "
                              f"is put right")
        return None
    if not isinstance(marker.get("enabled"), bool):
        raise Unavailable("this machine's claims marker does not say whether it is in use")
    if not path.exists():
        raise Unavailable(f"this machine's claims store {path} is missing: it is not made again by itself")
    try:
        conn = sqlite3.connect(f"file:{path}?mode=rw", uri=True, isolation_level=None, timeout=LOCK_WAIT)
        try:
            conn.execute("PRAGMA synchronous=FULL")
            meta = dict(conn.execute("SELECT key, value FROM meta").fetchall())
        except BaseException:
            conn.close()
            raise
    except sqlite3.Error as exc:
        raise Unavailable(f"this machine's claims store cannot be read ({exc})") from None
    try:
        if meta.get("store") != marker["store"] or meta.get("enabled") != ("1" if marker["enabled"] else "0"):
            raise Unavailable("this machine's claims store is not the one its marker names: it was replaced, restored "
                              "or changed")
        if not marker["enabled"]:
            conn.close()
            return None
        instance, generation = _binding(home)
        if (marker["instance"], marker["generation"], meta.get("instance"), meta.get("generation")) != \
                (instance, generation, instance, generation):
            raise Unavailable("this machine's claims were kept for another instance or another copy of the home's data")
    except BaseException:
        conn.close()
        raise
    return conn


def active(home: str) -> bool:
    """Whether the home decides claims of its own (cut over). Unavailable where that cannot be said."""
    conn = _open(home)
    if conn is None:
        return False
    conn.close()
    return True


def decides(home: str, session: str) -> bool:
    """Whether `session`'s claims are decided here. False: the home is not cut over (the server's table decides).
    Unavailable: the home is cut over and the session was not converted, or the store cannot be used."""
    conn = _open(home)
    if conn is None:
        return False
    with closing(conn):
        try:
            found = conn.execute("SELECT 1 FROM decided WHERE session = ?", (session,)).fetchone()
        except sqlite3.Error as exc:
            raise Unavailable(f"this machine's claims store cannot be read ({exc})") from None
    if found is None:
        raise Unavailable(f"session {session} has not been handed to this machine's claims: it cannot be opened until "
                          f"it is")
    return True


def _decided(home: str, session: str) -> sqlite3.Connection:
    conn = _open(home)
    if conn is None:
        raise Unavailable("this machine keeps no claims of its own")
    try:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("SELECT 1 FROM decided WHERE session = ?", (session,)).fetchone() is None:
            raise Unavailable(f"session {session} has not been handed to this machine's claims")
    except sqlite3.Error as exc:
        conn.close()
        raise Unavailable(f"this machine's claims store could not be locked ({exc})") from None
    except BaseException:
        conn.close()
        raise
    return conn


def convert(home: str, session: str) -> None:
    """`session` decided here from now on (the cutover's act, once its server claim is drained and fenced)."""
    conn = _open(home)
    if conn is None:
        raise Unavailable("this machine keeps no claims of its own")
    with closing(conn):
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("INSERT OR IGNORE INTO decided (session, since) VALUES (?, ?)", (session, _now()))
        conn.execute("COMMIT")


def _next(conn: sqlite3.Connection, session: str) -> int:
    seq = int(conn.execute("SELECT value FROM meta WHERE key = 'seq'").fetchone()[0]) + 1
    conn.execute("UPDATE meta SET value = ? WHERE key = 'seq'", (str(seq),))
    conn.execute("INSERT OR REPLACE INTO mirror (session, seq) VALUES (?, ?)", (session, seq))
    return seq


def _sigterm(pid: int, sig: int) -> None:
    os.kill(pid, sig)


def claim(home: str, session: str, process: Optional[Dict[str, Any]], by: str, *, wait: float = WAIT,
          alive: Alive = _alive, kill: Kill = _sigterm, sleep: Callable[[float], None] = time.sleep
          ) -> Dict[str, Any]:
    """`process` ({"pid", "started"}) opens `session`: {"claimed": True}, with "took_over" where a yielding holder was
    stopped and seen gone; {"claimed": False, "holder": ...}, nothing changed, where another holds it (module doc)."""
    if not process or process.get("pid") is None or not process.get("started"):
        raise Unavailable("the process opening the session cannot be identified on this machine")
    pid, started = process["pid"], process["started"]
    out: Dict[str, Any] = {"claimed": True}
    conn = _decided(home, session)
    try:
        row = conn.execute("SELECT pid, pid_started, opened_at, opened_by, yields FROM claims WHERE session = ?",
                           (session,)).fetchone()
        mine = row is not None and (row[0], row[1]) == (pid, started)
        if row is not None and not mine:
            held: Dict[str, Any] = {"pid": row[0], "started": row[1], "opened_at": row[2], "opened_by": row[3]}
            runs = alive(row[0], row[1])
            if runs is not False:
                if runs is None or not row[4]:
                    conn.execute("ROLLBACK")
                    return {"claimed": False, "holder": held}
                try:
                    kill(int(row[0]), signal.SIGTERM)
                except ProcessLookupError:
                    pass                               # (gone between the two looks: confirmed below)
                except OSError:
                    conn.execute("ROLLBACK")
                    return {"claimed": False, "holder": held}
                end = time.monotonic() + wait
                while alive(row[0], row[1]) is not False:
                    if time.monotonic() >= end:
                        conn.execute("ROLLBACK")
                        return {"claimed": False, "holder": held}
                    sleep(0.05)
                out["took_over"] = held
        for (other,) in conn.execute("SELECT session FROM claims WHERE pid = ? AND pid_started = ? AND session != ?",
                                     (pid, started, session)).fetchall():
            conn.execute("DELETE FROM claims WHERE session = ?", (other,))    # (a process holds one session)
            _next(conn, other)
        if not mine:
            conn.execute("INSERT OR REPLACE INTO claims (session, pid, pid_started, opened_at, opened_by, yields, seq) "
                         "VALUES (?, ?, ?, ?, ?, 0, ?)", (session, pid, started, _now(), by, _next(conn, session)))
        conn.execute("COMMIT")
    except sqlite3.Error as exc:
        raise Unavailable(f"this machine's claims store could not be written ({exc})") from None
    finally:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        conn.close()
    return out


def hold(home: str, session: str, process: Optional[Dict[str, Any]], yields: bool) -> bool:
    """`process`, which has `session` open, says whether it yields. Whether it still has the session."""
    if not process or process.get("pid") is None or not process.get("started"):
        raise Unavailable("the process holding the session cannot be identified on this machine")
    conn = _decided(home, session)
    try:
        kept = conn.execute("UPDATE claims SET yields = ? WHERE session = ? AND pid = ? AND pid_started = ?",
                            (1 if yields else 0, session, process["pid"], process["started"])).rowcount == 1
        if kept:
            conn.execute("UPDATE claims SET seq = ? WHERE session = ?", (_next(conn, session), session))
        conn.execute("COMMIT")
    except sqlite3.Error as exc:
        raise Unavailable(f"this machine's claims store could not be written ({exc})") from None
    finally:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        conn.close()
    return kept


def holder(home: str, session: str, *, alive: Alive = _alive) -> Optional[Dict[str, Any]]:
    """The process that has `session` open and may still run (`known` False: its running cannot be told -- it holds),
    or None."""
    conn = _decided(home, session)
    try:
        row = conn.execute("SELECT pid, pid_started, opened_at, opened_by, yields FROM claims WHERE session = ?",
                           (session,)).fetchone()
        conn.execute("ROLLBACK")
    except sqlite3.Error as exc:
        raise Unavailable(f"this machine's claims store cannot be read ({exc})") from None
    finally:
        conn.close()
    if row is None:
        return None
    runs = alive(row[0], row[1])
    if runs is False:
        return None
    return {"pid": row[0], "started": row[1], "opened_at": row[2], "opened_by": row[3], "yields": bool(row[4]),
            "known": runs is True}


def pending(home: str) -> List[Dict[str, Any]]:
    """What the server's table is still to be told: each session's newest decision ({session, seq, claim: its row as
    it is now, or None: no process has it})."""
    conn = _open(home)
    if conn is None:
        return []
    with closing(conn):
        rows = conn.execute("SELECT m.session, m.seq, c.pid, c.pid_started, c.opened_at, c.opened_by, c.yields "
                            "FROM mirror m LEFT JOIN claims c ON c.session = m.session ORDER BY m.seq").fetchall()
    return [{"session": r[0], "seq": r[1],
             "claim": None if r[2] is None else {"pid": r[2], "started": r[3], "opened_at": r[4], "opened_by": r[5],
                                                 "yields": bool(r[6])}} for r in rows]


def mirrored(home: str, session: str, seq: int) -> bool:
    """The server told of `session`'s decision `seq`: cleared only if none newer was made since -> whether it was."""
    conn = _open(home)
    if conn is None:
        return False
    with closing(conn):
        conn.execute("BEGIN IMMEDIATE")
        done = conn.execute("DELETE FROM mirror WHERE session = ? AND seq = ?", (session, seq)).rowcount == 1
        conn.execute("COMMIT")
    return done
