"""Each agent run's token (DESIGN.md, "Step 32", 32.2b): agents.db's `run_tokens`, execution's -- one row an agent, the
hash of the token its latest run was given (lighthouse/utils/run_token.py: minted at launch, kept only as its SHA-256), so
that what it says of itself is checked by what it holds. Kept in the database, so it outlives the agent service's
restarts as the agents do: a run held by the supervisor across one presents the token it was launched with, and is
known by it still.

    mint(agent, home)        a new token for the run of `agent` being launched -> it: its hash kept, the one before it
                             replaced (a run's token is good while that run is its agent's latest: an ended run's is
                             refused once its agent runs again); `home`: another home's (a test's harness standing in
                             for a run, as claims.py's)
    agent_of(token)          the agent whose latest run `token` is, or None
    tokened(agents)          those of `agents` whose latest run was given a token: none, an agent launched before this
                             table was (step 32.2b's update), or never by the agent service (`lighthouse <harness>` in a
                             shell)
    forget(conn, agent)      its row gone, in `conn`'s transaction: the agent discarded (agents.py's `discard`)
    end(agent)               its latest run ended (closed, its terminal or process gone, not an update's hand-over):
                             its token retired, so a command its run left running acts as it no more (STALE) -- the
                             agent still one whose runs carry tokens, so a call with none is refused as before
    check(said, token)       the rule (below): the agent a caller saying it is `said` is answered as; Refused else

THE RULE, the one place it is read (service/callers.py's hello, AgentAPI's `run_of` for the platform's routes):
- **a token presented** must be the latest run's of an agent, and `said` must name that agent: its id, the id it was
  started under, its harness's own id for it (as `named`, the model's one rule for matching an agent by its id, finds
  it, a unique start included), or that harness's own id as its group's log names it before its row does (a codex
  thread, `own_id`). Answered as that agent.
- **no token** is refused (32.3a) -- unless `said` names, whole or as an id's start, an agent still on the old rule
  (old_rule.py: a run live when this rule began, with no token, which is started again with one once its turn is over,
  or one started outside the agent service, until it ends): that one is answered as said.

Until the agent service has listed the runs on the old rule (old_rule.py's `take`, as it first starts on this code),
no token is answered as said, as before 32.2b, unless `said` names an agent whose latest run was given one.
"""

import sqlite3
from datetime import datetime, timezone
from typing import Iterable, List, Optional, Set

from lighthouse.agents import db
from lighthouse.agents.execution.runtime import old_rule, session_sync
from lighthouse.core import home as homes
from lighthouse.core.db.client import UpstreamDown
from lighthouse.agents.model.agent import Agent, named
from lighthouse.agents.model.errors import Refused
from lighthouse.utils import run_token

TABLE = "run_tokens"

#: Why a call is not answered as the agent it names (`check`), in plain words, for whoever reads the refusal -- most
#: often the user, who ran `lighthouse actors --as X` or `lighthouse apps --as X` in a shell of their own:
#: no token, for an agent whose run was given one; another agent's token; a token no run has now.
NONE = ("{said}'s commands carry {said}'s own run token ({var}, which Lighthouse gives every agent run it starts), and "
        "this command has none, so it is refused as {said}: a call made as an agent from anywhere else -- your own "
        "shell, or another agent's -- could be anyone. To do something as {said}, run the command in {said}'s own "
        "shell (its terminal, or `!` before the command in its Chat), or ask {said} to run it.")
ANOTHERS = ("this command runs in {agent}'s shell, and its run token is {agent}'s, so it is refused as {said}: an "
            "agent's commands act only as that agent. To have {said} do something, message it "
            "(`lighthouse agents send {said} ...`).")
OLD = ("{said} has no run token: no run of it that Lighthouse's agent service started since run tokens began is live, "
       "and it isn't one of the runs from before that keep the old rule, so a call made as {said} with none is refused. "
       "Its next message or terminal starts it again with one (start it from Lighthouse: `lighthouse <harness>` in a shell "
       "gives its run one too); then run the command in its own shell.")
STALE = ("this command's run token belongs to no agent's current run: the run it was given to has ended, or its agent "
         "was started again since, with a new token. Run the command again in the agent's shell as it is now.")
db.table(TABLE, """CREATE TABLE IF NOT EXISTS run_tokens (
    agent       TEXT PRIMARY KEY,   -- the agent: its session's id (the runtime's sessions.session_id)
    hash        TEXT NOT NULL,      -- its latest run's token's SHA-256, hex (run_token.hashed): never the token
    minted_at   TEXT NOT NULL       -- when that run was launched (UTC, ISO)
)""", """CREATE UNIQUE INDEX IF NOT EXISTS run_tokens_hash ON run_tokens (hash)""")


def mint(agent: str, home: Optional[str] = None) -> str:
    """A new token for the run of `agent` being launched -> it (module doc): its hash kept in place of the one
    before. `home`: another home's than this process keeps to."""
    token = run_token.mint()
    with db.transaction(TABLE, root=home) as conn:
        conn.execute("INSERT OR REPLACE INTO run_tokens (agent, hash, minted_at) VALUES (?, ?, ?)",
                     (agent, run_token.hashed(token), datetime.now(timezone.utc).isoformat()))
        old_rule.drop(agent, conn=conn)              # (32.3a) its run has one now: off the old rule
    return token


# A run started with this marker gets no platform contributions. Its identity
# cannot authenticate any of the server-authoritative actor routes.
LOCAL_ONLY = "local-only:"


def mint_for_runner(agent: str) -> str:
    file = session_sync.path(homes.HOME)
    try:
        token = mint(agent)
    except UpstreamDown:
        from . import agents
        who = agents.get(agent)
        if file is None or who is None or who.role or not agents.local_own(agent):
            raise
        session_sync.retire(file, agent, None, local_only=True)
        return LOCAL_ONLY + run_token.mint()
    if file is not None:
        session_sync.keep_run(file, agent, run_token.hashed(token))
    return token


def end_matching(agent: str, digest: str, home: str) -> bool:
    """An old run's retirement cannot change the token of a newer run."""
    with db.transaction(TABLE, root=home) as conn:
        return conn.execute("UPDATE run_tokens SET hash=? WHERE agent=? AND hash=?",
                            (ENDED + digest, agent, digest)).rowcount > 0


def agent_of(token: str, conn: Optional[sqlite3.Connection] = None) -> Optional[str]:
    """The agent whose latest run `token` is; None: no agent's (an ended run's, or none minted here)."""
    if not token or token.startswith(LOCAL_ONLY):
        return None
    digest = run_token.hashed(token)
    if conn is None:
        with db.reading() as replica:
            return None if replica is None else agent_of(token, replica)
    row = conn.execute("SELECT agent FROM run_tokens WHERE hash = ?", (digest,)).fetchone() if db.has(conn, TABLE) else None
    if not row:
        return None
    agent = str(row[0])
    retired = session_sync.retirements(homes.HOME, agent).get(agent, set())
    return None if not retired.isdisjoint(("", digest)) else agent


def tokened(agents: Iterable[str], conn: Optional[sqlite3.Connection] = None) -> Set[str]:
    """Those of `agents` whose latest run was given a token."""
    wanted = sorted({a for a in agents if a})
    if not wanted:
        return set()
    fenced = set(session_sync.retirements(homes.HOME)).intersection(wanted)
    if conn is None:
        with db.reading() as replica:
            return fenced if replica is None else tokened(wanted, replica)
    if not db.has(conn, TABLE):
        return fenced
    marks = ", ".join("?" * len(wanted))
    return fenced | {str(r[0]) for r in conn.execute(f"SELECT agent FROM run_tokens WHERE agent IN ({marks})", wanted)}


#: What a retired token's row keeps (`end`): its hash, marked, so no token matches it and it stays unique.
ENDED = "ended:"


def end(agent: str, home: Optional[str] = None) -> bool:
    """`agent`'s latest run ended (module doc): its token retired -> whether one was. `home`: another home's."""
    with db.transaction(TABLE, root=home) as conn:
        return conn.execute("UPDATE run_tokens SET hash = ? || hash WHERE agent = ? AND hash NOT LIKE ?",
                            (ENDED, agent, ENDED + "%")).rowcount > 0


def forget(conn: sqlite3.Connection, agent: str) -> None:
    """In `conn`'s transaction: the agent's row gone (it is discarded: agents.py's `discard`), so a token of its runs
    is no one's."""
    if db.has(conn, TABLE):
        conn.execute("DELETE FROM run_tokens WHERE agent = ?", (agent,))


def _ids(a: Agent) -> List[str]:
    return [x for x in (a.id, a.started_as, a.harness_id) if x]


def _names_it(said: str, agent: str, rows: List[Agent]) -> bool:
    """Whether `said` names `agent` (module doc, "a token presented")."""
    row = next((a for a in rows if a.id == agent), None)
    if said == agent or (row is not None and said in _ids(row)):
        return True
    found, _ = named(rows, said)
    if found is not None:
        return found.id == agent
    return row is not None and _own_id(row) == said


def check(said: str, token: Optional[str], rows: Optional[List[Agent]] = None,
          *, conn: Optional[sqlite3.Connection] = None) -> Optional[str]:
    """The rule (module doc) for a caller saying it is the agent `said`, presenting `token` (None or "": none):
    the agent whose run the token is -- the caller answered as `said`, which names it -- or None: no token, answered
    as said (a run on the old rule: old_rule.py; before it was listed, any). Refused: a token that is no agent's run
    now, or another's than `said`'s; no token, where `said` names an agent whose run was given one, or none on the old
    rule. `rows`: the agents the runtime keeps (its table, read here where not given)."""
    said = (said or "").strip()
    if rows is None:
        from lighthouse.agents.execution.runtime import agents
        rows = agents.every()
    if token:
        agent = agent_of(token, conn)
        if agent is None:
            raise Refused(STALE)
        if said and not _names_it(said, agent, rows):
            raise Refused(ANOTHERS.format(said=said, agent=agent))
        return agent
    if not said:
        return None
    named_by = {a.id for a in rows if any(x == said or x.startswith(said) for x in _ids(a))}
    held = tokened(named_by or [a.id for a in rows if not a.harness_id], conn)
    if named_by:
        held &= named_by
    else:                                   # its harness's own id, as its group's log names it before its row does
        held = {a.id for a in rows if a.id in held and _own_id(a) == said}
    if conn is not None:
        # Actor requests from a copy name the current session ID. Check it
        # directly even if a replacement replica is still loading its rows.
        held |= tokened([said], conn)
    if held:
        raise Refused(NONE.format(said=said, var=run_token.VAR))
    if not old_rule.taken(conn=conn):                # (the runs on the old rule not listed yet: every one keeps it)
        return None
    kept = old_rule.exempt(conn=conn)
    if any(a == said or a.startswith(said) for a in kept) or named_by & kept or \
            (not named_by and any(_own_id(a) == said for a in rows if a.id in kept)):
        return None                         # a run on the old rule (old_rule.py): answered as said until it ends
    raise Refused(OLD.format(said=said))


def _own_id(a: Agent) -> Optional[str]:
    """Its harness's own id for the agent `a`, as its group's log names it where its row does not yet (sessions.py's
    `own_id`: read of the log only for a harness that picks its own, codex's thread); None where it cannot be read."""
    from lighthouse.agents.execution.runtime import sessions
    try:
        return sessions.own_id(a)
    except Exception:  # noqa: BLE001 - a log that cannot be read names nothing
        return None


__all__ = ["agent_of", "check", "forget", "mint", "tokened"]
