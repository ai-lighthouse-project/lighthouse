"""Each agent's state now (the view, DESIGN.md "Step 19b"): the reducer's (agents/state/), as the state follower keeps
it, and the feed of its changes; what is an agent's own now that is not an event, in the home's words; and what it
asks the user.

    state(follower, agent)              its AgentNow, of its state alone (`now_of_state`): working, asking (and
                                        what), idle, stopped, failing; its background tasks; its version, context and
                                        recap; NotFound for one the follower has not seen
    changes(follower, since)            the agents changed after a version, each with the version it changed at
                                        (AgentAPI's Change: an agent's AgentNow, as `state` makes it)
    now_of_state(agent, state, now, group, database)   an agent's AgentNow of its state alone
    with_states(groups, now)            each agent of the home's groups given its status fields (`with_state`)
    asking_of(group, channel), ask_view(fact, harness), shown_ask(shown, harness)
                                        what it asks: as its hook recorded it, read whole; a dialog its terminal shows
    chattable(agent)                    whether the page may message it
    answer_result(group, channel, call) what the harness made of an answer typed from the page

An agent's STATUS is the reducer's state of it (step.py), read with its session's row and what is seen of its process
(the one that made its newest call, `_reads.pid`, or holds it open, its claim: `alive`, `since`, `holder`) and of the
platform's terminal of it -- in the page's words (model/status.py's WORDS: CLOSED, IDLE, RUNNING, BACKGROUND, ASKING,
ERROR), with what it came of: `turn_over`, how its turn `stopped` (Esc, or its harness's error), its calls `failing`,
what it is `asking` (the fact asked, read whole: `ask_view`; or a dialog its terminal shows, `shown_ask`), its
`background` tasks, `taken_back` (the message Esc took back: agent_records.py's `taken_back`), and `running`: RUNNING or
BACKGROUND, or a build running for it. Answered from the page (sessions.py's `answer`), its `answer` says whether
Claude Code's result for the call holds what was picked (`recorded`; None: no result yet).

A BACKGROUND TASK is one the harness started and went on without (`background`): a command run in the background, an
agent, a monitor, a workflow. Its hook records that it started (`task_started`), its signs of life (`task_activity`)
and its end (`task_ended`) -- which of them still run is the reducer's to say.

`follower` is the state follower (agents/state/follow.py's Follower), caught up first.
"""

import json
import sqlite3
import threading
import time
import weakref
import zlib
from typing import TYPE_CHECKING, Any, Callable, Collection, Dict, List, Mapping, Optional, Tuple, cast

from lighthouse.agents.model.plain import NO_OBJECT, is_object
from lighthouse.agents.execution import harnesses
from lighthouse.agents.execution.harnesses import registry
from lighthouse.agents.model import ask as asks, status as status_words
from lighthouse.agents.model.agent import GroupId, Listed
from lighthouse.agents.model.errors import NotFound
from lighthouse.agents.protocols.agent_api import AgentId, AgentNow, Change
from lighthouse.agents.model.state import AgentState
from lighthouse.agents.model import agent as kept_agents
from lighthouse.agents.knowledge.agents import agent_records
from lighthouse.agents import db as store
from lighthouse.agents import log as agent_log
from lighthouse.core import home as paths
from lighthouse.agents.knowledge.history import parts as view_parts
from lighthouse.agents.knowledge.agents.home_reads import AgentRead
from lighthouse.agents.knowledge.agents.records import Entry, now_of_entry

if TYPE_CHECKING:
    from lighthouse.agents.knowledge.state.follow import Follower


def state(follower: "Follower", agent: AgentId) -> AgentNow:
    now = time.time()
    follower.catch_up(now)
    got = follower.tracked(agent)
    if got is None:
        raise NotFound(f"no agent {agent}")
    return _alone(follower, agent, got, now)


def changes(follower: "Follower", since: Optional[int] = None) -> List[Change]:
    now = time.time()
    follower.catch_up(now)
    return [Change(v=c.v, kind="agent", id=c.agent, set=_alone(follower, c.agent, c.state, now).to_dict())
            if c.state is not None else Change(v=c.v, kind="agent", id=c.agent, deleted=True)
            for c in follower.changes(since)]


#: Where the home placed its agents (placement.py's), by the follower's last row read of the home's one database then:
#: read again only once the follower has read a row since -- a `group` record among them, perhaps.
_PLACED: "weakref.WeakKeyDictionary[object, Tuple[int, Dict[str, Optional[str]]]]" = weakref.WeakKeyDictionary()


def _alone(follower: "Follower", agent: AgentId, state: AgentState, now: float) -> AgentNow:
    """`now_of_state` of an agent the follower has: its group the one whose database its state is read from (its
    source), else where the home places it (in the home's one database: `_PLACED`), that database opened only if
    asked."""
    source = follower.source(agent)
    if source:
        group = source
    else:
        row, kept = follower.at_row(source or ""), _PLACED.get(follower)
        if kept is None or kept[0] != row:
            from lighthouse.agents.knowledge.agents import placement
            kept = _PLACED[follower] = (row, placement.now().groups)
        group = kept[1].get(agent) or ""
    opened: List[Optional[sqlite3.Connection]] = []

    def database() -> Optional[sqlite3.Connection]:
        if not opened:
            opened.append(store.group_db(source or group))
        return opened[0]
    try:
        return now_of_state(agent, state, now, group, database)
    finally:
        if opened and opened[0] is not None:
            opened[0].close()


def now_of_state(agent: AgentId, state: AgentState, now: float, group: GroupId,
                 database: Callable[[], Optional[sqlite3.Connection]]) -> AgentNow:
    """The agent's AgentNow of its state alone (`state`, `changes`): its status fields as `with_state` makes them of the
    state read at `now` with nothing seen outside the log -- no process, no runtime row: the state as the follower has
    it, at its version -- what it asks read whole from `database` (only while it asks), and the message Esc took back
    where its harness puts one back (only once cut); the runtime's fields empty; its harness the one its calls named
    (the state's)."""
    e = Entry(read=AgentRead(channel=agent, harness=state.memory.harness or None))
    with_state(e, state, now, database)
    return now_of_entry(group, e)


ASK_CHARS = 4000               # the most of a question's words `ask_view` returns
PLAN_CHARS = 20000             # the most of a plan it returns
ERROR_CHARS = 2000             # the most of an error's words it returns


def with_states(groups: List[Dict[str, Any]], now: float, follower: Optional["Follower"] = None, listed: Optional[Mapping[str, Listed]] = None, *, selected: bool = False,
                elsewhere: Collection[str] = ()) -> None:
    """Each agent's status, as the reducer has it (lighthouse/agents/knowledge/state: its state read now, with its
    session's row -- `listed`, the runtime's Listed of each agent that has a `session`, by its id -- and what is seen of
    its process and terminal -- step.py's `as_read`), in the words the page reads (`with_state`): each group's `agents`
    the home's records of them (records.py's Entry). The states of each database's agents read once. `elsewhere`: the
    agents another Lighthouse instance runs (instances.py's `places`), whose processes `with_state` does not ask after
    here."""
    from lighthouse.agents.knowledge.state import follow
    merged = paths.merged()
    by_source: Dict[str, List[Tuple[str, Entry]]] = {}
    for g in groups:
        for a in g["agents"]:
            by_source.setdefault(agent_log.HOME_SOURCE if merged else g["name"], []).append((g["name"], a))
    for source, agents in by_source.items():
        try:
            states = follow.states(source, {a.channel for _, a in agents}, now, follower, registry.info, selected=selected)
        except Exception as exc:  # noqa: BLE001 - the home read all the same, its statuses as nothing of them read
            states = {}
            agent_log.say(f"the statuses of {source or 'the home'}'s agents not read: {exc!r}")
        opened: List[Optional[sqlite3.Connection]] = []   # its database, opened once a status names what only it says
        #                                                     in full: what is asked, the message Esc took back

        def database(group: GroupId = agents[0][0]) -> Optional[sqlite3.Connection]:
            if not opened:
                opened.append(store.group_db(source or group))
            return opened[0]
        try:
            for _, a in agents:
                row = (listed or NO_OBJECT).get(a.channel) if a.session is not None else None
                with_state(a, states.get(a.channel), now, database, row, elsewhere=a.channel in elsewhere)
        finally:
            if opened and opened[0] is not None:
                opened[0].close()


def with_state(e: Entry, state: Optional[AgentState], now: float, database: Callable[[], Optional[sqlite3.Connection]],
               listed: Optional[Listed] = None, *, elsewhere: bool = False) -> None:
    """The agent's status fields from its state (lighthouse/agents/knowledge/state/step.py's; None: nothing of it read), on
    its record (records.py's Entry): `status` (in the page's words, WORDS), `turn_over`, `stopped` (how its turn
    stopped: {kind "interrupted" or "error", at, text, status}), `failing` (its calls failing: {at, first, attempts,
    status, error, retrying}), `asking` (what it waits on the user for, as `ask_view` or `shown_ask` has it),
    `background` (its tasks that still run, each with `active`, its last sign of life, and `waited_on`: False, left
    running once its work is done -- a server; True or None, waited on), `running` (at work, or a build
    running for it), `taken_back` (the message Esc took back, `taken_back`'s), `user_turn_last` (its latest activity in
    its newest turn with a message of the user's own in it: what the page's Finished is measured by), `wake` (when the
    clock alone changes it);
    and `state`, the state's own words of what the status came of (AgentAPI's AgentNow: Chat's view takes them from
    here, not a reducer of its own) -- {code (its StatusCode), cut_off (how its turn was cut off: "esc", "closed"), cut
    (when its newest call was hung up on, as its turn ran), stop (how its record says the turn stopped, where that ended
    it), takes_back (its harness puts a message Esc stopped before any of its answer back in its box: `esc_takes_back`),
    queue_ends (the messages its harness holds go with its process: `queue_ends_with_process`), as_of (the row of its
    newest event the state has stepped: a reader of its events puts the status beside those up to it)} -- of the
    harness its calls named, None where none did. `listed`: the runtime's row of its session (its `session`'s, the model's Listed;
    None: none). `elsewhere`: another Lighthouse instance runs it, its harness's process on that instance's machine -- whether
    that process runs is not known here (this machine's processes say nothing of it: a pid of another machine's is
    none here, which read as its process gone made it CLOSED, and its running turn "Interrupted" in Chat)."""
    from lighthouse.agents.knowledge.state import step as reducer
    a = e.read
    held = listed.now if listed is not None else None
    outside = reducer.Outside(alive=None if elsewhere else a.alive, since=a.since,
                              dialog=shown_ask(held.shown if held is not None else None, listed.agent.harness, now)
                              if listed is not None else None,
                              queued=bool(held is not None and held.queued))
    got, why = reducer.as_read(state, a.channel, now, listed, outside, registry.info)
    e.status = status_words.WORDS[got.status.value]
    runs_on = harnesses.get(a.harness)             # (its harness's, where its calls named one)
    e.state = {"code": got.status.value, "cut_off": got.stopped, "cut": why.cut,
               "stop": dict(why.stop) if why.stop else None,
               "takes_back": bool(runs_on and runs_on.esc_takes_back),
               "queue_ends": bool(runs_on and runs_on.queue_ends_with_process),
               "as_of": state.memory.row if state is not None else 0}   # the events it came of: through this row
    e.turn_over = why.turn_over
    stop = why.stop
    e.stopped = {"kind": stop["how"], "at": stop["at"], "text": stop["error"], "status": stop["status"]} \
        if stop and stop["how"] in ("error", "interrupted") else None
    if why.cut is not None and not (e.stopped and e.stopped["kind"] == "interrupted"):
        e.stopped = {"kind": "interrupted", "at": why.cut}   # its coming changes the actor, and the page's Chat
        #                                                      loads the turn it marks again
    e.failing = dict(why.trouble) if why.trouble else None
    e.asking = ask_of(why.ask, a.harness, database)
    e.background = [{"id": key, "kind": t.get("kind"), "label": t.get("label"), "started": t.get("started"),
                     "output": t.get("output"), "event": t.get("event"), "event_at": t.get("event_at"),
                     "written": t.get("written"), "active": t.get("active"), "waited_on": t.get("waited_on")}
                    for key, t in why.tasks]
    e.todos = [dict(i) for i in got.todos]            # (step 30) its own list, as its task tools left it
    e.todos_at = got.todos_at
    e.running = bool(a.building) or e.status in (status_words.RUNNING, status_words.BACKGROUND)
    e.taken_back, wake = None, got.due
    mine = reducer.user_turn_last(state.memory) if state is not None else None
    e.user_turn_last = min(mine, a.last) if mine is not None and a.last else mine   # never past `last`: the page
    #     takes a look as of `last` (the Sidebar's seen.ts), and the log's time of a call can come after the read log's,
    #     or the read log not have it (left behind by `ag home merge`): a look would never reach it, Finished for good
    e.stated, e.said = True, got
    h = harnesses.get(kept_agents.harness_of(a.harness))
    conn = database() if why.cut is not None and h and h.esc_takes_back else None
    if conn is not None:
        try:
            back_then, back = agent_records.taken_back(conn, a.channel, agent_log.tables(conn),
                                                       agent_records.record_of(conn, a.channel), now)
            e.taken_back = back_then.to_dict() if back_then is not None else None
        except sqlite3.Error:
            back = None
        wake = min(x for x in (wake, back) if x) if (wake or back) else None
    if wake:
        e.wake = wake


def ask_of(ask: Optional[Dict[str, Any]], harness: Optional[str],
            database: Callable[[], Optional[sqlite3.Connection]]) -> Optional[Dict[str, Any]]:
    """What an ask of the reducer's (step.py's `Why.ask`) asks, for the page: a dialog as its terminal shows it
    (`shown_ask`'s); else the `asked` fact it was remembered from, read whole (`ask_view`) -- a question or permission
    its turn waits on, a question asked as it goes on, the plan its turn proposed; None: nothing asked."""
    if not ask:
        return None
    if ask.get("dialog"):
        return {k: v for k, v in ask.items() if k not in ("wait", "dialog")}
    f, conn = None, database() if ask.get("row") is not None else None
    if conn is not None:
        try:
            r = conn.execute("SELECT payload_json FROM events WHERE row_id = ?", (ask["row"],)).fetchone()
        except sqlite3.Error:
            r = None
        f = agent_log.parsed(r[0]) if r else None
    f = f or {"call": ask.get("call"), "kind": ask.get("kind"), "at": ask.get("at")}
    if ask.get("offer"):
        return ask_view({"kind": "plan", "call": f.get("call"), "at": f.get("at"), "plan": f.get("plan") or ""}, harness)
    return ask_view({**f, "kind": f.get("kind") or ask.get("kind") or "question", "async": not ask.get("wait")}, harness)


_RUNS = tuple(harnesses.runnable())     # the harnesses a session can be started on here (the runtime's HARNESSES)


def chattable(e: Entry) -> bool:
    """Whether the page may message the agent: a session of a harness the platform runs (the runtime's
    HARNESSES), with a directory to resume it in, that no other process has open (its `holder`, else the
    process its last call named) -- the platform's own agent or terminal aside, and any process under it
    (codex's real codex, under its wrapper)."""
    a = e.read
    if a.harness not in (*_RUNS, None) or not (a.cwd or e.session):
        return False
    held = a.holder
    if held is not None:
        return held.platform
    return a.alive is not True or bool(e.session and paths.runs_under(a.pid, e.session.get("pid")))


def ask_view(f: Optional[Dict[str, Any]], harness: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """What an `asked` fact asks, for the page: {id (what an answer names: its call, or a permission's own key), kind,
    harness (whose dialog answers it: answers.py), async (the turn goes on while it asks), at, call, questions (clipped,
    each {id, header, question, multiSelect, options: [{label, description}]}: a question's title for its words, an
    option given as its label alone, as some harnesses record them) or plan} -- a permission's {id, kind "permission",
    tool, call (its tool call's id; None: not known), said (what the call is for, in a line), input (what it would run
    with), view (how its harness shows the call: harness_kit's ToolCall.view), agent (the subagent asking; None: the
    session)}; None for None."""
    if not f:
        return None
    out = {"id": f.get("call"), "kind": f.get("kind") or "question", "harness": harness, "async": bool(f.get("async")),
           "at": f.get("at"), "call": f.get("call")}
    if out["kind"] == "permission":
        return {**out, "call": f.get("tool_call"), "tool": str(f.get("tool") or ""), "said": view_parts.clip(f.get("said"), ASK_CHARS) or "",
                "input": f.get("input") if is_object(f.get("input")) else {},
                "view": f.get("view") if is_object(f.get("view")) else {}, "agent": f.get("agent")}
    if out["kind"] == "plan":
        out["plan"] = view_parts.clip(f.get("plan"), PLAN_CHARS)
        return out
    out["questions"] = []
    questions: List[Any] = f.get("questions") or []
    for q in questions:
        if not is_object(q):
            continue
        given: List[Any] = q.get("options") or []
        options: List[Dict[str, Any]] = [o if is_object(o) else {"label": str(o)} for o in given
                                         if is_object(o) or isinstance(o, str)]
        out["questions"].append({"id": q.get("id"), "header": q.get("header"),
                                 "question": view_parts.clip(q.get("question") or q.get("title"), ASK_CHARS),
                                 "multiSelect": bool(q.get("multiSelect")),
                                 "options": [{"label": o.get("label"), "description": view_parts.clip(o.get("description"), ASK_CHARS)}
                                             for o in options]})
    return out


#: How long a permission dialog the platform's terminal shows (sessions.py's `shown`) goes unrecorded before it counts:
#: its hook, where it calls one, records it sooner.
SHOWN_SECONDS = asks.SHOWN_SECONDS


def shown_ask(shown: Optional[Dict[str, Any]], harness: Optional[str], now: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """A dialog the platform's terminal shows that no hook reported, shown SHOWN_SECONDS: a permission (some the
    harness asks of a person alone: Claude Code's auto mode, when its check gave no verdict), or a menu its harness
    shows as it starts, before its message box (`menu`: an update it offers, a folder to trust, a project's MCP
    server). What it asks, as its screen has it -- {id, kind "dialog", harness, at, title, said (its question), lines
    (what it shows), options, cursor (the option its cursor is on), menu, restarts (options its harness ends after, to
    update itself, and is started again)}. Answered by picking an option (sessions.py's `_pick`). A screen no
    rule of its harness reads, met by a waiting message, has a panel made for it on the fly (the runtime's panels.py):
    `panel`, its options as the model read them (`details` a line about each) and `field`, the label of words it asks
    for (`secret`) -- answered by an option's place, or the words; neither: too much for a panel. None for none."""
    now = time.time() if now is None else now
    if not shown or now - (shown.get("since") or now) < SHOWN_SECONDS:
        return None
    key = zlib.crc32(json.dumps([shown.get("title"), shown.get("question"), shown.get("lines")]).encode())
    return {"id": f"dialog:{key:08x}", "kind": "dialog", "harness": harness, "async": False, "at": shown.get("since"),
            "call": None, "title": shown.get("title") or "", "said": shown.get("question") or "",
            "lines": list(shown.get("lines") or [])[:40], "options": list(shown.get("options") or []),
            "cursor": shown.get("cursor"), "menu": bool(shown.get("menu")), "restarts": list(shown.get("restarts") or []),
            **({"panel": True, "details": [str(d) for d in cast(List[Any], shown.get("details") or [])], "field": shown.get("field"),
                "secret": bool(shown.get("secret"))} if shown.get("panel") else {})}


def asking_of(group: GroupId, channel: str, cwd: Optional[str] = None,
              follower: Optional["Follower"] = None) -> Optional[Dict[str, Any]]:
    """What the agent waits on the user for now, as its hook recorded it -- what its turn waits on, or a question asked
    as it goes on; its turn over, the plan it proposed (lighthouse/agents/knowledge/state/step.py's `asking`) -- as
    `ask_view` has it, None if nothing; `cwd`, where the session runs (no longer needed)."""
    from lighthouse.agents.knowledge.state import follow, step as reducer
    source = agent_log.HOME_SOURCE if paths.merged() else group
    state = follow.states(source, {channel}, follower=follower, info=registry.info).get(channel)
    if state is None:
        return None
    m = state.memory
    ask = reducer.asking(m, not reducer.over(m))
    if ask is None:
        return None
    conn = store.group_db(group)
    try:
        return ask_of(ask, m.harness, lambda: conn)
    finally:
        if conn is not None:
            conn.close()


_RECORDED: Dict[Tuple[str, str, str], str] = {}   # (database, channel, call) -> the record's result for it: kept once read
_RECORDED_LOCK = threading.Lock()                  # (home reads run in threads of their own)
RECORDED_KEPT = 4096                               # the most kept (the oldest let go first)


def newest_row(group: GroupId, channel: str) -> Optional[int]:
    """The channel's newest row, as the home's index has it (home_index.py's `newest`): caught up by the read asking."""
    from lighthouse.agents.knowledge.agents import home_index
    try:
        return home_index.newest(store.history_files(group)[0], channel)
    except FileNotFoundError:
        return None


def answer_result(group: GroupId, channel: str, call: Optional[str], newest: Optional[int] = None) -> Optional[str]:
    """What the harness recorded as the answer to `call` -- as its own record says (`Record.result`), else the words of
    the tool's result once a call has carried it -- None before either has. The record's, once there, is kept: the home
    asks again on every read, for each session the platform answered, closed ones included, and the record's first
    result for a call is the one it keeps (`Record`). `newest`: the channel's newest row now, where the caller knows it
    (the home's index): what was found before -- a tool's result, or none -- is kept with the channel in the index
    (home_index.py's `look`, its snapshot too) as of the channel's newest row then, and looked for again only once the
    channel has a newer one (both come as rows of the channel), and then among the tools' results stored since alone:
    a permission's answer, which no result ever carries, searched every tool's result of its channel on each read of
    the home."""
    from lighthouse.agents.knowledge.agents import home_index
    if not call:
        return None
    try:
        key = (store.history_files(group)[0], channel, call)
    except FileNotFoundError:
        return None
    with _RECORDED_LOCK:
        if key in _RECORDED:
            return _RECORDED[key]
    looked = home_index.looked(key[0], channel, call) if newest is not None else None
    if looked is not None and looked[0] >= newest:
        return looked[1]
    conn = store.group_db(group)
    if conn is None:
        return None
    try:
        if not agent_log.channels_kept(conn):
            return None
        got = agent_records.record_of(conn, channel).result(call)
        if got is not None:
            with _RECORDED_LOCK:
                _RECORDED[key] = got
                while len(_RECORDED) > RECORDED_KEPT:
                    del _RECORDED[next(iter(_RECORDED))]
            return got
        found = agent_records.result_in(conn, channel, call, after=looked[0]) or looked[1] if looked is not None \
            else agent_records.result_in(conn, channel, call)
    finally:
        conn.close()
    if newest is not None:
        home_index.look(key[0], channel, call, newest, found)
    return found
