"""The home's record of an agent, typed (DESIGN.md, "Step 20c", phase 5: the home read on read models): what the store
read of it from its log (home_reads.py's AgentRead), and what the view's home read fills it with -- its session, if the
platform started it, its role and the last answer typed from the page (home.py's `with_started`), its status and what it
came of (status.py's `with_state`), whether the page may message it -- and the wire's record of it (AgentAPI's
AgentRecord), made once, at the end (`wire`), its keys in the order they always came, those it lacks left out.

    Entry           an agent as the home lists it
    wire(entry)     its AgentRecord (the JSON the home's read, `home_records` and the platform's home carry)
    wire_all(groups)   every group's agents made wire records, in place
    now_of(group, record), now_of_entry(group, entry)
                    its AgentNow (AgentAPI's): of its record, or of the Entry -- with its state's version, context
                    and recap
"""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, cast

from lighthouse.agents.protocols.agent_api import AgentNow, AgentTerminal, ContextSize, StatusCode
from lighthouse.agents.model.plain import new_list
from lighthouse.agents.model.state import AgentState
from lighthouse.agents.knowledge.agents.home_reads import AgentRead
from lighthouse.agents.model.agent import GroupId


@dataclass(slots=True)
class Entry:
    """An agent as the home lists it (module doc): `read`, the store's; `session`, its session as AgentAPI's `session`
    says it (None: not started here); `role`, its session's role where it has one; `answer`, the last answer typed from
    the page, with what came of it; then its status fields, as status.py's `with_state` sets them (`state`, the state's
    own words of them); `wake`, when the clock alone changes it (the home's to watch, never on the wire); `said`, its
    state as read (AgentNow's version, context and recap: never on the home's wire)."""
    read: AgentRead
    session: Optional[Dict[str, Any]] = None
    role: Optional[str] = None
    answer: Optional[Dict[str, Any]] = None
    status: str = ""
    state: Optional[Dict[str, Any]] = None
    turn_over: bool = True
    stopped: Optional[Dict[str, Any]] = None
    failing: Optional[Dict[str, Any]] = None
    asking: Optional[Dict[str, Any]] = None
    background: List[Dict[str, Any]] = field(default_factory=new_list)
    #: (step 30) its own list of what it plans to do, and when it last changed (`with_state`'s, its state's)
    todos: List[Dict[str, Any]] = field(default_factory=new_list)
    todos_at: Optional[float] = None
    running: bool = False
    taken_back: Optional[Dict[str, Any]] = None
    user_turn_last: Optional[float] = None       # its latest activity in its newest turn with a message of the user's
    #                                              own in it (step.py's `user_turn_last`): what Finished is measured by
    wake: Optional[float] = None
    chattable: bool = False
    stated: bool = False                         # its status fields set (`with_state`): on the wire from then on
    said: Optional[AgentState] = None            # its state as `with_state` read it (step.py's `as_read`)
    #: (step 43, I3) the Lighthouse instance it runs on, where another of the server's than this one: {name, home, up};
    #: None (most, and always in a whole home): this one -- never on the wire then
    instance: Optional[Dict[str, Any]] = None

    @property
    def channel(self) -> str:
        return self.read.channel


def wire(e: Entry) -> Dict[str, Any]:
    """The agent's AgentRecord: its keys in the order the home's reads always laid them out -- the log's read (its
    process's `since` before its holder where its newest call named the process, after it where only the holder is
    known), then its session, role, starter and answer where it has them, then its status fields, then whether it is
    chattable."""
    a = e.read
    if a.started:                                # one started here with no event yet: of its row alone
        out: Dict[str, Any] = {
            "channel": a.channel, "events": a.events, "last_event": a.last_event, "reads": a.reads,
            "last_read": a.last_read, "cwd": a.cwd, "tasks": a.tasks, "est_tokens": a.est_tokens,
            "real_tokens": a.real_tokens, "limit_tokens": a.limit_tokens, "sent_tokens": a.sent_tokens,
            "harness": a.harness, "last_user_message": a.last_user_message, "last_user_by": a.last_user_by,
            "recap": a.recap.wire() if a.recap is not None else None,
            "name": a.name.wire() if a.name is not None else None,
            "created": a.created, "last": a.last, "building": a.building}
    else:
        out = {"channel": a.channel, "events": a.events, "created": a.created, "last_event": a.last_event,
               "reads": a.reads, "last_read": a.last_read, "cwd": a.cwd, "tasks": a.tasks, "est_tokens": a.est_tokens,
               "real_tokens": a.real_tokens, "limit_tokens": a.limit_tokens, "sent_tokens": a.sent_tokens,
               "pid": a.pid, "alive": a.alive}
        if a.called:
            out["since"] = a.since
            if a.holder is not None:
                out["holder"] = a.holder.wire()
        elif a.holder is not None:
            out["holder"] = a.holder.wire()
            out["since"] = a.since
        out["harness"] = a.harness
        out["last_user_message"] = a.last_user_message
        out["last_user_by"] = a.last_user_by                # (step 30) who that message is from
        out["recap"] = a.recap.wire() if a.recap is not None else None
        out["name"] = a.name.wire() if a.name is not None else None
        out["last"] = a.last
        out["building"] = a.building
        out["said_at"] = a.said_at
    if e.session is not None:
        out["session"] = e.session
    if e.role:
        out["role"] = e.role
    if a.started_by:
        out["started_by"] = a.started_by
    if a.subagent:
        out["subagent"] = True
    if e.answer is not None:
        out["answer"] = e.answer
    if e.stated:
        out["status"] = e.status
        out["state"] = e.state
        out["turn_over"] = e.turn_over
        out["stopped"] = e.stopped
        out["failing"] = e.failing
        out["asking"] = e.asking
        out["background"] = e.background
        out["todos"] = e.todos
        out["todos_at"] = e.todos_at
        out["running"] = e.running
        out["taken_back"] = e.taken_back
        out["chattable"] = e.chattable
        out["user_turn_last"] = e.user_turn_last
    if e.instance is not None:
        out["instance"] = e.instance
    return out


def wire_all(groups: List[Dict[str, Any]]) -> None:
    """Every group's agents -- Entries -- made their wire records, in place."""
    for g in groups:
        g["agents"] = [wire(e) for e in g["agents"]]


#: The state's own code of a status in the page's words, for a record from before records carried it (`now_of`).
_CODES = {"running": "running", "background": "background", "asking": "asking", "idle": "idle", "error": "error",
          "closed": "closed"}


def now_of(group: GroupId, record: Dict[str, Any], said: Optional[AgentState] = None) -> AgentNow:
    """The agent's record as the home lists it (its `status` and the rest, its `state` -- the state's own words -- and
    its `session`, the runtime's row) as AgentAPI's AgentNow; with its state's version, context and recap where `said`
    (its state as read) is given."""
    state: Dict[str, Any] = record.get("state") or {}
    s: Dict[str, Any] = record.get("session") or {}
    queued: List[Any] = s.get("queued") or []
    status = str(record.get("status") or "idle")
    return AgentNow(agent=str(record["channel"]), group=group, status=status,
                    code=StatusCode(state.get("code") or _CODES.get(status, "idle")),
                    turn_over=bool(record.get("turn_over", True)), running=bool(record.get("running")),
                    stopped=record.get("stopped"), cut_off=state.get("cut_off"), cut=state.get("cut"),
                    stop=state.get("stop"), failing=record.get("failing"), asking=record.get("asking"),
                    background=list(record.get("background") or []), taken_back=record.get("taken_back"),
                    todos=list(record.get("todos") or []), todos_at=record.get("todos_at"),
                    queued=[str(q) for q in queued], sent=list(s.get("sent") or []),
                    unsent=list(s.get("unsent") or []), waiting_for=s.get("waiting_for") or None,
                    native_only=bool(s.get("native_only")), ended=float(s.get("ended") or 0.0),
                    terminal=AgentTerminal(open=bool(s.get("terminal")), shown=s.get("shown"), box=s.get("box"),
                                           stopped_at=s.get("stopped_at"), typed=s.get("typed"),
                                           answered=_answered(record)),
                    harness=record.get("harness") or None, esc_takes_back=bool(state.get("takes_back")),
                    queue_ends_with_process=bool(state.get("queue_ends")),
                    v=said.v if said is not None else 0, as_of=int(state.get("as_of") or 0),
                    context=ContextSize(tokens=said.context.tokens, limit=said.context.limit) if said is not None
                    else ContextSize(),
                    recap=said.recap if said is not None else None)


def _answered(record: Dict[str, Any]) -> Optional[float]:
    """When the last answer from the page was typed into its terminal (the home's `answer`, else its session's): None for
    none."""
    session: Dict[str, Any] = record.get("session") or {}
    given: Any = record.get("answer") or session.get("answer")
    at: Any = cast(Dict[str, Any], given).get("at") if isinstance(given, dict) else None
    return float(at) if isinstance(at, (int, float)) and not isinstance(at, bool) else None


def now_of_entry(group: GroupId, e: Entry) -> AgentNow:
    """The agent's AgentNow, of its Entry: its record's (`now_of` of `wire`), with its state as read."""
    return now_of(group, wire(e), e.said)
