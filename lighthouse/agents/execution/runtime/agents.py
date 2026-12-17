"""The agents this layer started, its one owner: table `sessions` of the agent layer's database (db.py), one row per
agent, typed in and out (the model's Agent; the runtime's sessions.py says what each field means and does):

    session_id       the agent's id                        harness, cwd, permission_mode, model, harness_id, started_as
    group_name       the group it was STARTED IN (Agent.started_in): its group is the log's record (groups.py), this
                     only until it has one -- a move is a new record, never a change of this row; a merge renames it,
                     the group it names being gone
    created_at, turns, status, last_error, kept, ended     what the runtime last did with it
    role             the agent layer's own role of it: "coordinator", or NULL (a row from before the platform kept an
                     app's own agents kept that app's in it, as JSON: read as none -- roles.py's `kept`)
    instance         (step 43) the Lighthouse instance that started it (instances.py): the only one that holds and drives
                     it; NULL only for a row from before, taken as the first instance's as an instance registers
                     (`own_unowned`). Not a field of the model's Agent: read by `instance_of` and `mine`

(Step 21's home move renamed `gatherer` `group_name`, and took the columns the platform's -- `over`, the part of its
list a coordinator agent is over, and `app`, `app_instance`, the app instance an app started the agent for -- into the
platform's own database, dropping them here.)

Nothing else reads or writes this table: the agent layer asks these calls."""

import enum
import json
import sqlite3
import time
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from lighthouse.agents.model.agent import Agent, RunPhase, GroupId
from lighthouse.agents.model.agent import aliases as aliases, harness_of as harness_of, named as named  # (the model's)
from lighthouse.agents.model.roles import kept

from lighthouse.agents import db
from lighthouse.agents.organization import members as groups, kept_scopes as scopes
from lighthouse.core import home
from . import session_sync

TABLE = "sessions"
SCHEMA = """CREATE TABLE IF NOT EXISTS sessions (
    session_id      TEXT PRIMARY KEY,
    group_name      TEXT NOT NULL,
    harness         TEXT NOT NULL,
    cwd             TEXT NOT NULL,
    permission_mode TEXT NOT NULL,
    created_at      TEXT NOT NULL,
    turns           INTEGER NOT NULL DEFAULT 0,
    status          TEXT NOT NULL,
    last_error      TEXT,
    kept            REAL NOT NULL DEFAULT 0,
    model           TEXT,
    started_as      TEXT,
    ended           REAL NOT NULL DEFAULT 0,
    role            TEXT,
    harness_id      TEXT,
    machine         TEXT,
    instance        TEXT,
    switch_id       TEXT,
    sync_revision   INTEGER NOT NULL DEFAULT 0
)"""
COLUMNS = ("session_id", "group_name", "harness", "cwd", "permission_mode", "created_at", "turns", "status",
           "last_error", "kept", "model", "started_as", "ended", "role", "harness_id", "machine", "switch_id")
ADDED = (("kept", "REAL NOT NULL DEFAULT 0"), ("model", "TEXT"), ("started_as", "TEXT"),
         ("ended", "REAL NOT NULL DEFAULT 0"), ("role", "TEXT"), ("harness_id", "TEXT"), ("switch_id", "TEXT"),
         ("machine", "TEXT"), ("instance", "TEXT"), ("sync_revision", "INTEGER NOT NULL DEFAULT 0"))
#: The model's names for the fields the table names otherwise
NAMES = {"id": "session_id", "started_in": "group_name"}
#: (step 43) This process's Lighthouse instance (instances.py's `register` sets it): what an agent it starts is kept as
#: started by (`add`), and what it alone holds and drives (`mine`). None: none registered -- every agent this
#: process's, as before instances were kept (a test's agent layer)
own_instance: Optional[str] = None
#: What a change may set (`change`): the runtime's facts of what it did, and what an agent is
CHANGES = {"turns", "status", "last_error", "kept", "model", "ended", "role", "harness_id", "started_as", "harness", "switch_id"}


def _added(conn: sqlite3.Connection, column: str) -> None:
    if column == "ended":                # what had run and stopped, not kept: ended by now
        conn.execute("UPDATE sessions SET ended = ? WHERE status IN ('stopped', 'failed') AND kept = 0 AND turns > 0",
                     (time.time(),))


def _stays(conn: sqlite3.Connection, group: GroupId, to: str, actors: Sequence[str]) -> None:
    """An agent moved to another group: its row as it was -- the move is the log's record (module doc)."""


# These markers outlive the session and its receipts. A delayed creation,
# including a legacy copy's INSERT, must never reuse a deleted ID. Declared as a table of its own (no actor column:
# a move, a merge and a discard leave its rows), and made with `sessions`, whose triggers write it.
TOMBSTONES = "CREATE TABLE IF NOT EXISTS session_tombstones (id TEXT PRIMARY KEY)"
db.table("session_tombstones", TOMBSTONES)
db.table(TABLE, SCHEMA,
         TOMBSTONES,
         """CREATE TRIGGER IF NOT EXISTS session_remember_deletion AFTER DELETE ON sessions
            BEGIN INSERT OR IGNORE INTO session_tombstones VALUES (OLD.session_id); END""",
         """CREATE TRIGGER IF NOT EXISTS session_refuse_deleted BEFORE INSERT ON sessions
            WHEN EXISTS (SELECT 1 FROM session_tombstones WHERE id=NEW.session_id)
            BEGIN SELECT RAISE(ABORT, 'session was deleted'); END""",
         added=ADDED, on_added=_added, actor="session_id", merged=db.MOVE, on_move=_stays)

DISCARDS = "session_discards"
db.table(DISCARDS, """CREATE TABLE IF NOT EXISTS session_discards (
    receipt TEXT PRIMARY KEY, session_id TEXT NOT NULL, instance TEXT NOT NULL, group_name TEXT NOT NULL
)""", merged=db.STAY)


def discard_confirmed(receipt: str, channel: str, instance: str, group: str) -> bool:
    """A copy's evidence from the same server transaction that deleted this session."""
    with db.reading() as conn:
        return conn is not None and db.has(conn, DISCARDS) and conn.execute(
            "SELECT 1 FROM session_discards WHERE receipt=? AND session_id=? AND instance=? AND group_name=?",
            (receipt, channel, instance, group)).fetchone() is not None


def discard_rejected(conn: sqlite3.Connection, agent: Agent, receipt: str) -> bool:
    """Read on the server's ordered write connection after the delete attempt. Missing evidence is unknown."""
    row = conn.execute("SELECT instance, machine, group_name FROM sessions WHERE session_id=?",
                       (agent.id,)).fetchone()
    return (own_instance is not None and row == (own_instance, None, agent.started_in) and
            conn.execute("SELECT 1 FROM session_discards WHERE receipt=?", (receipt,)).fetchone() is None)


def _agent(row: sqlite3.Row | Dict[str, Any], recorded: Dict[str, Optional[str]]) -> Agent:
    r: Dict[str, Any] = dict(row)
    started_in = r["group_name"]
    return Agent(id=r["session_id"], group=groups.group_of(recorded, r["session_id"], r.get("started_as")) or started_in,
                 harness=harness_of(r["harness"]), cwd=r["cwd"],
                 permission_mode=r["permission_mode"], created_at=r["created_at"],
                 turns=r["turns"], status=RunPhase(r["status"]), last_error=r["last_error"], kept=r.get("kept") or 0,
                 model=r.get("model"), started_as=r.get("started_as"), ended=r.get("ended") or 0,
                 role=kept(r.get("role")),
                 harness_id=r.get("harness_id"), started_in=started_in, machine=r.get("machine") or None,
                 switch_id=r.get("switch_id"))


def _recorded() -> Dict[str, Optional[str]]:
    """{channel: its group} as the log records them (groups.py): {} with a database per group. The records alone
    (step 43, I6): with none yet, an agent's group is its row's, the one it was started in -- never the guess that
    every channel of a home of one group is that group's (which put a fresh home's first agent, started in a new
    group, in `default`, and launched it there)."""
    return groups.now(records=True) if home.merged() else {}


def _db() -> sqlite3.Connection:
    return db.write(TABLE, rows=True)


def add(agent: Agent, *, local: bool = False) -> Agent:
    """`agent` kept, its row made: its group as the one it is started in. -> it, as read back. ValueError for a role
    not the agent layer's own (COORDINATOR or None)."""
    return _add(agent, False, local=local)[0]


def add_reserved(agent: Agent) -> Tuple[Agent, bool]:
    """Create a reserved session or return the existing row. The flag says whether this call inserted it."""
    return _add(agent, True)


def _add(agent: Agent, if_absent: bool, *, local: bool = False) -> Tuple[Agent, bool]:
    if kept(agent.role) != agent.role:
        raise ValueError(f"role {agent.role!r}: an agent layer's own, or none")
    row = {"session_id": agent.id, "group_name": agent.started_in or agent.group, "harness": str(agent.harness),
           "cwd": agent.cwd, "permission_mode": agent.permission_mode, "created_at": agent.created_at,
           "turns": agent.turns, "status": agent.status.value, "last_error": agent.last_error, "kept": agent.kept,
           "model": agent.model, "started_as": agent.started_as, "ended": agent.ended,
           "role": agent.role.value if agent.role is not None else None, "harness_id": agent.harness_id,
           "machine": agent.machine or None, "instance": own_instance}
    if local and own_instance:
        file = session_sync.path(home.HOME)
        if file:
            session_sync.add(file, row)
            return agent, True
    conn = _db()
    try:
        conflict = " ON CONFLICT(session_id) DO NOTHING" if if_absent else ""
        written = conn.execute(f"INSERT INTO sessions ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})" + conflict,
                               tuple(row.values())).rowcount
        stored = conn.execute("SELECT * FROM sessions WHERE session_id=?", (agent.id,)).fetchone()
    finally:
        conn.close()
    return _agent(stored, groups.recorded_for(agent.id, dict(stored).get("started_as"))), bool(written)


def _pending(agent_id: Optional[str] = None) -> Dict[str, Dict[str, Any]]:
    root = home.HOME
    rows = session_sync.rows(session_sync.path(root), agent_id)
    return session_sync.visible(root, {sid: row for sid, row in rows.items() if row.get("instance") == own_instance})


def get(agent_id: str) -> Optional[Agent]:
    """The agent kept under `agent_id`; None: none is."""
    pending = _pending(agent_id)
    if agent_id in pending:
        row = pending[agent_id]
        return _agent(row, groups.recorded_for(agent_id, row.get("started_as")))
    with db.reading(rows=True) as conn:
        if conn is None or not db.has(conn, TABLE):
            return None
        r = conn.execute("SELECT * FROM sessions WHERE session_id=?", (agent_id,)).fetchone()
    return _agent(r, groups.recorded_for(agent_id, dict(r).get("started_as"))) if r else None


def instance_of(agent_id: str) -> Optional[str]:
    pending = _pending(agent_id)
    if agent_id in pending:
        return pending[agent_id]["instance"]
    with db.reading() as conn:
        if conn is None or "instance" not in db.columns(conn, TABLE):
            return None
        r = conn.execute("SELECT instance FROM sessions WHERE session_id=?", (agent_id,)).fetchone()
    return r[0] if r else None


def mine(agent_id: str) -> bool:
    """(step 43) Whether this process's instance holds and drives the agent: it started it, or it is no instance's (a
    row from before), or no instance is registered here (`own_instance`); an agent not kept is this one's to take in (`adopt`)."""
    if own_instance is None:
        return True
    owner = instance_of(agent_id)
    return owner is None or owner == own_instance


def local_state(agent_id: str) -> Any:
    """What the agent is to this process's instance, and the group it is in, as read now (local_records.py's Owned):
    OWN -- this instance started it and runs it on this machine (no `machine` of its own); UNSETTLED -- the same, but
    an actor on its own (a group of its own, or another's private one) with no `group` record of it on this machine
    yet: a record committed here before would be given a group by default (the context service's `grouped`), and its
    group is the server's or its start's to record, never that; OTHER -- another instance's, or run on another
    machine, or no instance is registered here; NONE -- its table was read, and holds no row of it (never made, or
    discarded); UNKNOWN -- not read now (no table to read, a column it lacks, a database that does not answer):
    nothing is to be taken from it. Its group: its latest `group` record's, else the one it was started in (as `get`
    has it)."""
    from lighthouse.agents.execution.runtime import local_records as kept_here
    if own_instance is None:
        return kept_here.Owned(kept_here.OTHER)
    try:
        pending = _pending(agent_id)
        row: Dict[str, Any]
        if agent_id in pending:
            row = pending[agent_id]
        else:
            with db.reading(rows=True) as conn:
                if conn is None or not db.has(conn, TABLE) or not {"instance", "machine"} <= db.columns(conn, TABLE):
                    return kept_here.Owned(kept_here.UNKNOWN)
                r = conn.execute("SELECT * FROM sessions WHERE session_id=?", (agent_id,)).fetchone()
            if r is None:
                return kept_here.Owned(kept_here.NONE)
            row = dict(r)
        if row.get("instance") != own_instance or row.get("machine"):
            return kept_here.Owned(kept_here.OTHER)
        started_in = str(row.get("group_name") or "")
        group = groups.group_of(groups.recorded_for(agent_id, row.get("started_as")), agent_id,
                                row.get("started_as")) or started_in
        if groups.is_alone(started_in) and not groups.recorded_here(agent_id):
            return kept_here.Owned(kept_here.UNSETTLED, group)
    except (OSError, sqlite3.Error):
        return kept_here.Owned(kept_here.UNKNOWN)
    return kept_here.Owned(kept_here.OWN, group)


def local_own(agent_id: str) -> bool:
    """Whether the agent's records are kept on this machine first (`local_state` OWN)."""
    from lighthouse.agents.execution.runtime import local_records as kept_here
    return local_state(agent_id).state == kept_here.OWN


def gone(agent_id: str) -> bool:
    """(step 45) Whether the agent was started by another Lighthouse instance that has since been removed from the server
    (instances.py's `listed`: its row gone, not merely down). Such an agent may be closed or discarded by any instance
    -- nothing else of it: no process of it runs anywhere to drive, and none is started here (registry.py)."""
    if own_instance is None:
        return False
    owner = instance_of(agent_id)
    if owner is None or owner == own_instance:
        return False
    from lighthouse.agents.execution.runtime import instances
    return instances.listed(owner) is False


def own(instance: Optional[str]) -> None:
    """(step 43) This process's instance from now on (`own_instance`): instances.py's `register`."""
    global own_instance
    own_instance = instance


def others(channels: Optional[Sequence[str]] = None) -> Dict[str, str]:
    """(step 43, I3) Every agent another instance started: {agent: that instance} -- one read; {} where no instance is
    registered here, or none but this one has an agent (a whole home's, always)."""
    if own_instance is None:
        return {}
    with db.reading() as conn:
        if conn is None or not db.has(conn, TABLE) or "instance" not in db.columns(conn, TABLE):
            return {}
        query = "SELECT session_id, instance FROM sessions WHERE instance IS NOT NULL AND instance != ?"
        args = [own_instance]
        if channels is not None:
            query += f" AND session_id IN ({', '.join('?' for _ in channels)})"
            args.extend(channels)
        return dict(conn.execute(query, args))


def own_unowned(conn: sqlite3.Connection, instance: str) -> int:
    """(step 43) In `conn`'s transaction: the agents kept with no instance -- those of before instances were kept --
    taken as `instance`'s (instances.py's `register`: the first instance's) -> how many."""
    return conn.execute("UPDATE sessions SET instance = ? WHERE instance IS NULL", (instance,)).rowcount


def _ours() -> Tuple[str, Tuple[Any, ...]]:
    """(SQL condition, params) for the agents this process's instance holds (`mine`): all, where none is registered."""
    if own_instance is None:
        return "", ()
    return " AND (instance IS NULL OR instance = ?)", (own_instance,)


def every() -> List[Agent]:
    """Every agent kept, newest first, read-only: [] while there is no table."""
    pending = _pending()
    with db.reading(rows=True) as conn:
        rows = list(conn.execute("SELECT * FROM sessions ORDER BY created_at DESC")) if conn and db.has(conn, TABLE) else []
    recorded = _recorded()
    result = [_agent(r, recorded) for r in rows if r["session_id"] not in pending]
    if pending:
        result.extend(_agent(r, recorded) for r in pending.values())
        result.sort(key=lambda a: a.created_at, reverse=True)
    return result


def change(agent_id: str, **values: Any) -> Optional[Agent]:
    """The agent's fields changed (CHANGES, the model's names) -> it after; None for one not kept."""
    unknown = set(values) - CHANGES
    if unknown:
        raise ValueError(f"no such field of an agent to change: {', '.join(sorted(unknown))}")
    if "role" in values and kept(values["role"]) != values["role"]:
        raise ValueError(f"role {values['role']!r}: an agent layer's own, or none")
    columns = {k: v.value if isinstance(v, enum.Enum) else v for k, v in values.items()}   # (an enum: its word)
    file = session_sync.path(home.HOME) if own_instance and columns else None
    if file is not None and own_instance:
        if "role" in columns:
            session_sync.flush(agent_id)
        elif session_sync.change(file, home.HOME, agent_id, columns, own_instance):
            return get(agent_id)
    if columns:
        conn = _db()
        try:
            conn.execute(f"UPDATE sessions SET {', '.join(k + ' = ?' for k in columns)} WHERE session_id = ?",
                         (*columns.values(), agent_id))
        finally:
            conn.close()
    return get(agent_id)


def left_running(held: Iterable[str], at: Optional[float] = None) -> Tuple[List[str], Set[str]]:
    """What a process from before left running -- starting, running, idle or in a terminal -- that is not `held` (the
    supervisor holds it on), stopped and kept as of `at`: (those ids, every agent's id). Of this process's instance's
    agents alone (`mine`, step 43): another instance holds its own."""
    held = set(held)
    pending = _pending()
    ours, params = _ours()                  # (step 43) another instance's agents are its own to stop
    if home.copied(home.HOME) and own_instance:
        with db.reading(rows=True) as replica:
            found = {r["session_id"]: dict(r) for r in replica.execute("SELECT * FROM sessions")} \
                if replica is not None and db.has(replica, TABLE) else {}
        found.update(pending)
        stopped: List[str] = []
        for sid, row in found.items():
            if (sid in held or row.get("instance") != own_instance or row.get("machine") or
                    row["status"] not in ("starting", "running", "idle", "terminal")):
                continue
            change(sid, status="stopped", kept=time.time() if at is None else at)
            stopped.append(sid)
        # Stop missed remote runs on their existing path, when there are any.
        remote = [sid for sid, row in found.items() if sid not in held and row.get("machine") and
                  row.get("instance") == own_instance and row["status"] in ("starting", "running", "idle", "terminal")]
        if remote:
            with db.transaction(TABLE) as conn:
                conn.executemany("UPDATE sessions SET status='stopped', kept=? WHERE session_id=? AND instance=?",
                                 [(time.time() if at is None else at, sid, own_instance) for sid in remote])
            stopped.extend(remote)
        return stopped, set(found)
    conn = _db()
    try:
        running = [r[0] for r in conn.execute(
            "SELECT session_id FROM sessions WHERE status IN ('starting', 'running', 'idle', 'terminal')" + ours,
            params)]
        known = {r[0] for r in conn.execute("SELECT session_id FROM sessions")}
        stopped = [sid for sid in running if sid not in held and sid not in pending]
        conn.executemany("UPDATE sessions SET status = 'stopped', kept = ? WHERE session_id = ?",
                         [(time.time() if at is None else at, sid) for sid in stopped])
    finally:
        conn.close()
    for sid, row in pending.items():
        if sid not in held and row["status"] in ("starting", "running", "idle", "terminal"):
            change(sid, status="stopped", kept=time.time() if at is None else at)
            stopped.append(sid)
    return stopped, known | pending.keys()


def placed_running() -> Dict[str, str]:
    """(32.3c2) The agents a process from before left running on a client: {id: its machine} -- what `left_running`
    is told of where that machine is reached (its runs there taken back) or not (left as they are, taken back once it
    is: runner.py's `open_terminal`), never stopped for not being held on the home."""
    ours, params = _ours()                  # (step 43) this instance's alone
    if home.copied(home.HOME):
        with db.reading() as replica:
            if replica is None or not {"instance", "machine"} <= db.columns(replica, TABLE):
                return {}
            return {r[0]: r[1] for r in replica.execute(
                "SELECT session_id, machine FROM sessions WHERE machine IS NOT NULL AND machine != '' "
                "AND status IN ('starting', 'running', 'idle', 'terminal')" + ours, params)}
    conn = _db()
    try:
        return {r[0]: r[1] for r in conn.execute(
            "SELECT session_id, machine FROM sessions WHERE machine IS NOT NULL AND machine != '' "
            "AND status IN ('starting', 'running', 'idle', 'terminal')" + ours, params)}
    finally:
        conn.close()


def discard(conn: sqlite3.Connection, agent: Agent, receipt: Optional[str] = None) -> None:
    """In `conn`'s transaction: the agent's row gone, with every row the agent layer keeps of it as an actor
    (db.py's `discard_actor`, by the group its row names), its scope (scopes.py), its runs' token (run_tokens.py) and
    the relay's word of its executor, which holds that token (harnesses/executor.py's `forget`)."""
    from lighthouse.agents.execution.harnesses import executor
    from lighthouse.agents.execution.runtime import run_tokens
    if receipt is not None:
        row = conn.execute("SELECT instance, machine, group_name, turns, status FROM sessions WHERE session_id=?",
                           (agent.id,)).fetchone()
        if own_instance is None or row is None or row[0] != own_instance or row[1] or row[2] != agent.started_in \
                or row[3] or row[4] in (RunPhase.STARTING, RunPhase.RUNNING, RunPhase.IDLE, RunPhase.TERMINAL):
            raise ValueError("the server's session changed before it could be discarded")
        conn.execute("INSERT INTO session_discards VALUES (?,?,?,?)",
                     (receipt, agent.id, own_instance, agent.group))
    db.discard_actor(conn, agent.started_in, agent.id)
    if receipt is not None and conn.execute("SELECT 1 FROM sessions WHERE session_id=?", (agent.id,)).fetchone():
        raise ValueError("the server did not delete the session")
    scopes.forget(conn, agent.id)
    run_tokens.forget(conn, agent.id)
    executor.forget(home.HOME, agent.id)


def as_json(agent: Agent) -> str:
    """The agent's row as JSON (a log line's)."""
    return json.dumps(agent.session(), sort_keys=True)
