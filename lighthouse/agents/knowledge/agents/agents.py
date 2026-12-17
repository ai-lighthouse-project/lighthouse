"""Who exists (knowledge, DESIGN.md "Step 22: the agent layer by its parts"): the agents the agent layer started, as
AgentAPI's `session` and `sessions` give them -- each with what its runtime holds of it now (its queue, its terminal,
its process) -- and what the page shows of each harness. (What a new agent can run on here, the home's groups and which
group a write runs under are execution's and organization's: the agent service asks them, service/handlers/.)

    sessions(started)                  every agent started here, newest first
    session(started, agent)            one of them; NotFound for one not started here
    harness_info()                     what the page shows of each harness: its label, mark, what it can do
    has_conversation(group, channel)   whether an agent has a conversation (a model call, or an event of its
                                       conversation): the store's home_reads.py's read, for a group

Each agent of a database as the home lists it -- its events, reads, sizes, process, tasks, name, harness, last message
-- is the store's home_reads.py `agents_of`, read by its SQL (step 20c, phase 5).

`started`: the agents started here, as execution lists them (protocols/execution.py's Started: the runtime's registry);
None, where none runs (a page made with no server): no agent started here.
"""

from typing import Any, Dict, List, Mapping, Optional

from lighthouse.agents.model.errors import NotFound
from lighthouse.agents.model.agent import GroupId, HarnessName, Listed, NOTHING_RUNNING
from lighthouse.agents.protocols.agent_api import AgentId
from lighthouse.agents.protocols.execution import Started
from lighthouse.agents import db as store
from lighthouse.agents.knowledge.agents import home_reads
from lighthouse.agents.execution.harnesses import registry


def sessions(registry: Optional[Started]) -> List[Listed]:
    """Every session started from the platform, newest first, as its table has it (the registry's `list`)."""
    return registry.list() if registry is not None else []


def session(registry: Optional[Started], agent: AgentId) -> Listed:
    """The agent's session, as `sessions` lists it."""
    lookup = getattr(registry, "listed", None)
    if lookup is not None:
        try:
            return lookup(agent)
        except StopIteration:
            raise NotFound(f"no session {agent} started from the platform") from None
    row = next((x for x in sessions(registry) if x.agent.id == agent), None)
    if row is None:
        raise NotFound(f"no session {agent} started from the platform")
    return row


def session_of(listed: Listed, place: Optional[Mapping[str, Any]] = None,
               not_kept: Optional[str] = None) -> Dict[str, Any]:
    """An agent as AgentAPI's `session` and `sessions` give it (the wire's, until step 20c's phase 5 types it): its
    row's fields under the table's names (Agent.session()), and -- the registry's, not the store's alone -- what the
    runtime holds of it now. `place`: where another Lighthouse instance runs it (instances.py's `places`: {name, home,
    up}), None for this instance's own. This runtime holds nothing of such an agent, so whether its terminal is open
    is read from its row: open while the row's status says so ("terminal", written by the instance that runs it), and
    that instance is not known to be down. `not_kept` (11.13): why the server refused for good what this instance, its
    data a copy, changed of the session while it could not reach it (execution's session_sync.py `not_kept`), given
    only where it did."""
    out = listed.agent.session()
    now = listed.now
    if now is NOTHING_RUNNING:                  # (most: the runtime runs nothing for it)
        out.update(queued=[], terminal=False, answer=None, typed=None, stopped_at=None, shown=None, box=None,
                   fullscreen=False, pid=None, since=None, sent=[], unsent=[], waiting_for=None, native_only=False)
        if place is not None:
            out["terminal"] = out.get("status") == "terminal" and place.get("up") is not False
    elif now is not None:
        out.update(queued=list(now.queued), terminal=now.terminal,
                   answer=now.answer.said() if now.answer is not None else None, typed=now.typed,
                   stopped_at=now.stopped_at, shown=now.shown, box=now.box, fullscreen=now.fullscreen, pid=now.pid,
                   since=now.since, sent=[{"cid": m.cid, "text": m.text, "at": m.at,
                                           **({"sender": m.sender} if m.sender is not None else {})} for m in now.sent],
                   unsent=[{"cid": m.cid, "text": m.text, "at": m.at, "why": m.why,
                            **({"sender": m.sender} if m.sender is not None else {})} for m in now.unsent],
                   waiting_for=now.waiting_for, native_only=now.native_only)
    if not_kept:
        out["not_kept"] = not_kept
    return out


_HARNESS_INFO: Optional[Dict[str, Dict[str, Any]]] = None


def harness_info() -> Dict[str, Dict[str, Any]]:
    """What the page shows of each harness harness_kit knows, by its name -- the page names none itself:
        label       its name, for a person
        mark        its mark, an SVG (lighthouse/agents/execution/harnesses/<folder>/mark.svg); None: it has none
        runs        whether a session can be started on it from here (its `command`): Chat may message one
        fullscreen  the screen its terminal runs in: its full screen, else its classic one, scrolled by the page
        stopped     how its terminal says a turn stopped short (`stopped_says`)
        ask_says    how a reader answers what it asks: its words, the ways to take a plan (`ask_says`)
        asks_shown_again  whether a terminal opened after it asked still asks it (`asks_shown_again`): else what it
                    asked is answered in a message, not from the page
        reply_block a block its model writes in a reply that its terminal draws apart, as a card (`reply_block`)
        mcp         whether a run of it can be given an MCP server's tools (`mcp_args`): a DocWriter's, a Browser's
        memory_folder  where it keeps its memory of a directory, a pattern of the folder's path (`memory_folder`)
        switch_targets  the registered harnesses that can take over this one's channel
        saves       what History can save where it reads it, by kind (`saves`)
    Read once: what harness_kit says does not change while the platform runs."""
    global _HARNESS_INFO
    if _HARNESS_INFO is None:                       # (each harness's info: its plugin's, the registry's)
        _HARNESS_INFO = {n: {"label": i.label, "mark": i.mark, "runs": i.terminal, "fullscreen": i.fullscreen,  # pyright: ignore[reportConstantRedefinition]
                             "stopped": dict(i.stopped_says), "ask_says": dict(i.ask_says),
                             "asks_shown_again": i.asks_shown_again, "reply_block": i.reply_block, "mcp": i.mcp,
                             "memory_folder": i.memory_folder, "saves": dict(i.saves),
                             **({"switch_targets": list(i.switch_targets)} if i.switch_targets else {})}
                         for n in registry.load() for p in [registry.get(HarnessName(n))] if p is not None for i in [p.info]}
    return _HARNESS_INFO


def has_conversation(group: GroupId, channel: str) -> bool:
    """Whether `group` holds a conversation of the agent `channel` (the store's home_reads.py `has_conversation`): a
    model call of it, or an event of its conversation. sqlite3.Error: the database could not be read."""
    conn = store.group_db(group)
    if conn is None:
        return False
    try:
        return home_reads.has_conversation(conn, channel)
    finally:
        conn.close()

