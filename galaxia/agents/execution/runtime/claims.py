"""Which process has each session open (agents.db's `claims`: execution's since step 22.5b, context.db's `_open`
before): one per session, so two processes (a terminal, the platform's chat) never run it at once -- claimed by the
launcher as it starts the harness on a known session (launching.py's `claim`), and by each model call of a process the
relay could tell (Claude Code's hook), a holder that `yields` giving way to another's claim (`hold`: the runtime's,
between a platform agent's turns). A row whose process has ended holds nothing; a process holds one session. Where a
process cannot be told (neither Linux nor macOS), nothing is claimed (galaxia/utils/processes/recorded.py; on macOS
since 2026-12-09). A holder is stopped only when it is surely the one that claimed: its pid and start both still match.

    claim(session, process, by)          `process` opens `session`, unless a live holder that does not yield has it
    hold(session, process, yields)       the holder yields to another's claim (idle) or not (a turn begins)
    holder(session)                      who has it open, and still runs
        (each `home=`: another home's -- a command run for a home it does not keep to: `galaxia <harness> --home`)
    told(group, home)                    a claim's change told to the home's change feed (the context service's
                                         `changed`, "open"): the agent service's follower hears it, the home read again
    named(pid, since)                    a holder as a refusal names it: its pid, its command, since when
    kept(home)                           whether a home keeps claims: not a client's node (32.3c2b)

What the home shows of each holder is knowledge's to read (knowledge/agents/home_reads.py's `claimed`: this table, by
its SQL). None of a home's claims outlives a full restart -- every process that held one ends with it -- so the table
starts empty, and context.db's `_open` of before is read by nothing.
"""

import os
import signal
import sqlite3
import threading
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple, cast

from galaxia.agents import db

TABLE = "claims"
db.table(TABLE, """CREATE TABLE IF NOT EXISTS claims (
    session     TEXT    PRIMARY KEY,   -- the session: its calls' `channel`
    pid         INTEGER NOT NULL,      -- the harness's process, and when it started
    pid_started TEXT    NOT NULL,      -- ("<boot id>:<start ticks>", as the read log has it)
    opened_at   TEXT    NOT NULL,
    opened_by   TEXT,                  -- what claimed it: "launcher", "call"
    yields      INTEGER NOT NULL DEFAULT 0   -- 1: idle, and gives way to another process's claim
)""")

WAIT = 0.25                     # the longest a change waits to be told: a connection's try (the change feed's own)
LONG = 48                       # an argument longer than this is "..." where a refusal names a process (`named`)


def now() -> str:
    """When a claim was made (UTC, ISO): one function, so a test holds it."""
    return datetime.now(timezone.utc).isoformat()


def _alive(pid: Any, started: Any) -> Optional[bool]:
    from galaxia.utils.processes import recorded        # (the supervisor's library: typed here, as read)
    alive: Optional[bool] = cast(Any, recorded).alive(pid, started, start_unreadable=False)
    return alive


def server_not_reached(exc: BaseException) -> bool:
    """Whether `exc` is this table not written because the home's data is a copy and its server is not reached (the
    database client's UpstreamDown): nothing was claimed, and nothing could be checked."""
    from galaxia.core.db.client import UpstreamDown
    return isinstance(exc, UpstreamDown)


def decided_here(home: Optional[str] = None) -> bool:
    """Whether the home (this process's, by default) decides its own claims (local_claims.py's `active`).
    local_claims.Unavailable where that cannot be said."""
    from galaxia.agents.execution.runtime import local_claims
    from galaxia.core import home as homes
    return local_claims.active(home or homes.galaxia())


def _here(session: str, home: Optional[str]) -> Optional[str]:
    """The home whose own store decides `session`'s claims (local_claims.py: a home cut over, the session handed to
    it), or None: this table decides, as ever. local_claims.Unavailable where a cut-over home cannot decide it:
    every caller refuses then -- none falls back to this table."""
    from galaxia.agents.execution.runtime import local_claims
    from galaxia.core import home as homes
    root = home or homes.galaxia()
    return root if local_claims.decides(root, session) else None


def claim(session: str, process: Dict[str, Any], by: str, home: Optional[str] = None) -> Dict[str, Any]:
    """`process` ({"pid", "started"}) opens `session`: {"claimed": True}, and "took_over", the holder it stopped, when
    that one yielded (idle, `hold`). Refused while another process that still runs has it and does not yield:
    {"claimed": False, "holder": that one ({"pid", "started", "opened_at", "opened_by"})}, and nothing changes. A
    holder that yields is stopped only when it surely runs (its pid and start match); one whose running can't be told
    is never signalled, and refuses as one that does not yield. A process holds one session: one it held before is
    let go."""
    here = _here(session, home)
    if here is not None:
        from galaxia.agents.execution.runtime import local_claims
        return local_claims.claim(here, session, process, by)
    pid, started = process["pid"], process["started"]
    out: Dict[str, Any] = {"claimed": True}
    with db.transaction(TABLE, root=home) as conn:     # read and write as one: two claims never both win
        row: Optional[Tuple[Any, ...]] = conn.execute(
            "SELECT pid, pid_started, opened_at, opened_by, yields FROM claims WHERE session = ?", (session,)).fetchone()
        runs = _alive(row[0], row[1]) if row is not None and (row[0], row[1]) != (pid, started) else False
        if row is not None and runs is not False:
            held: Dict[str, Any] = {"pid": row[0], "started": row[1], "opened_at": row[2], "opened_by": row[3]}
            if not row[4] or runs is not True:      # (a signal only to the very process that claimed it)
                return {"claimed": False, "holder": held}    # (nothing written: committed as it is)
            try:                                 # idle, and yields: stopped, under the lock (its `hold` waits)
                os.kill(int(row[0]), signal.SIGTERM)
            except OSError:
                pass
            out["took_over"] = held
        conn.execute("DELETE FROM claims WHERE pid = ? AND pid_started = ? AND session != ?", (pid, started, session))
        if row is None or (row[0], row[1]) != (pid, started):
            conn.execute("INSERT OR REPLACE INTO claims (session, pid, pid_started, opened_at, opened_by, yields) "
                         "VALUES (?, ?, ?, ?, ?, 0)", (session, pid, started, now(), by))
    return out


def hold(session: str, process: Dict[str, Any], yields: bool, home: Optional[str] = None) -> bool:
    """`process`, which has `session` open, says whether it yields to another's claim (idle: it may be stopped) or not
    (a turn begins). Whether it still has the session: False when another took it (or it never had it)."""
    here = _here(session, home)
    if here is not None:
        from galaxia.agents.execution.runtime import local_claims
        return local_claims.hold(here, session, process, yields)
    with db.transaction(TABLE, root=home) as conn:
        cur = conn.execute("UPDATE claims SET yields = ? WHERE session = ? AND pid = ? AND pid_started = ?",
                           (1 if yields else 0, session, process["pid"], process["started"]))
    return cur.rowcount == 1


def kept(home: Optional[str] = None) -> bool:
    """Whether `home` (the home's, by default) keeps claims: not a client's node, its server's services carried there
    (32.3c2b) -- a run there is held by that client's supervisor, one process a session, and the node has no database
    service of its own to keep them in (2026-12-09: a launch there waited for one, then failed)."""
    from galaxia.core import home as homes
    carried: bool = homes.carried(home or homes.galaxia())
    return not carried


def named(pid: Any, since: Optional[str] = None) -> str:
    """A process that has a session open as a refusal names it: "1234 (claude --model haiku ... --resume <id>), since
    <when>" -- its command as the system shows it (recorded.py's `command`), its long or JSON arguments shown as "..."
    (a harness's --mcp-config, its allowed tools), when it opened the session where that is known."""
    from galaxia.utils.processes import recorded        # (the supervisor's library: typed here, as read)
    words: List[str] = []
    depth = 0                                           # inside a JSON argument, split at its spaces as ps shows it
    for n, word in enumerate(str(cast(Any, recorded).command(pid)).split()):
        inside = depth > 0
        depth = max(0, depth + sum(word.count(c) for c in "{[") - sum(word.count(c) for c in "}]"))
        if n == 0 and len(word) > LONG:
            word = os.path.basename(word)               # (the program, by its name)
        elif inside or depth or len(word) > LONG or any(c in word for c in '{}[]"'):
            word = "..."
        if word != "..." or not words or words[-1] != "...":
            words.append(word)
    line = " ".join(words)
    shown = f"{pid} ({line[:200]}{'...' if len(line) > 200 else ''})" if line else f"{pid}"
    return f"{shown}, since {since}" if since else shown


def holder(session: str, home: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """The process that has `session` open and still runs (`claim`'s), or None."""
    here = _here(session, home)
    if here is not None:
        from galaxia.agents.execution.runtime import local_claims
        return local_claims.holder(here, session)        # (one whose running can't be told holds: `known` False)
    with db.reading(root=home) as conn:
        if conn is None or not db.has(conn, TABLE):
            return None
        row = conn.execute("SELECT pid, pid_started, opened_at, opened_by, yields FROM claims WHERE session = ?",
                           (session,)).fetchone()
    if row is None or _alive(row[0], row[1]) is False:
        return None
    return {"pid": row[0], "started": row[1], "opened_at": row[2], "opened_by": row[3], "yields": bool(row[4])}


# ---------------------------------------------------------------- told to the change feed

_clients: Dict[str, Any] = {}           # socket path -> this process's client of it
_lock = threading.Lock()


def told(group: Optional[str], home: Optional[str] = None) -> bool:
    """A claim's change told to the home's change feed -- the context service's `changed` ("open"; no property named:
    every stream of the group looks), a tell over one connection kept per process -- after it committed: True where the
    service took it. Never raises, never waits long (WAIT): one lost delays the home's update, never makes it wrong (the
    agent service's fallback check covers it)."""
    try:
        from galaxia.core import home as homes
        path = homes.context_socket(home or homes.galaxia())
        if not os.path.exists(path):
            return False
        from galaxia.agents.protocols import context_client
        from galaxia.utils import rpc
        with _lock:
            client = _clients.get(path)
            if client is None:
                client = _clients[path] = context_client.connect(path, lazy=True, connect_wait=WAIT, timeout=WAIT,
                                                                 name="claims")
        try:
            client.changed(what="open", group=group, at=time.time())
        except rpc.Error:
            return False
        return True
    except (OSError, ValueError, TypeError, sqlite3.Error):
        return False
