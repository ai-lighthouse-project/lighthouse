"""What an agent is doing, from ag's log alone (DESIGN.md, "The agent layer": `state`): one reducer,

    step(state, event) -> state

over the events of the agent's channel in row order -- what its harness's hook records (records.py: model_call,
reply_part, reply_end, call_failed, recap, session_file), what its harness's own record says (harness_kit's Facts:
message_*, asked, ask_settled, turn_stopped, task_*), the platform's actions on it (actions.py: chat_sent,
answer_given, terminal_input, notice_dismissed), the runtime's facts (facts.py: session_made, session_state,
session_discarded), and its
conversation (every other type) -- and the clock, which comes in as an event too ({"type": "tick", "at": ...}), so a
deadline is a step like any other. Pure: no I/O, no clock read; the state given is never changed.

An event is the model's Event: its row, type, at (when ag stored it, in seconds), agent (its channel), payload (what
the types this reads carry; None for the conversation's), text (a user message's words) and, of its properties,
`read_id`, `answer_id` and `hand_back` (whether a user message is a background agent's report).
lighthouse/agents/knowledge/state/tail.py reads them so; the clock's (`tick`) and a read's facts (`row_facts`) are of no
row.

What the state remembers between events is its `memory`; what it says -- its status and the rest the model's SAYS
names -- is worked out from that memory at `now`, the latest time it was told (an event's or a tick's), in this order:

  1. the turn: over when the answer the hook recorded last says so (its stop: GOES_ON, OVER, else whether it is an
     agent message) -- and so while the call after it stores it, its reasoning before its words; an end naming an
     older turn call than the newest (`_older_end`: stored after the next call came in) not --, else when the
     conversation's newest event is the agent's message; not while its harness holds a message for the turn's end
     (`held`), which it goes on with; a turn not over with nothing for STALE_SECONDS counts as over, unless a process
     known to have it still runs -- IDLE, else RUNNING; and CLOSED where the process that made its calls, or held it,
     is known gone (`Outside`);
  2. a RUNNING turn's newest call hung up on (Esc, HUNG_UP) with no message since: STOPPED ("esc"); the harness's
     record saying the turn stopped since its newest call or message -- on an error: ERROR; interrupted: STOPPED; over
     (a harness whose record ends turns): IDLE; its calls failing with no try for GIVE_UP_SECONDS (GIVE_UP_LONG where
     an error was answered and the record is followed): ERROR;
  3. what it asks that is not answered, dismissed or moved on from: a RUNNING turn waiting on it is ASKING (a question
     asked as the turn goes on leaves it RUNNING); an IDLE one's plan offered, where its terminal is the runtime's and
     nothing was typed there since: ASKING; a dialog its terminal shows that no hook reported, as it runs: ASKING;
  4. the runtime's session, where it has one: starting -- STARTING; a headless turn, or messages in the runtime's own
     queue for it -- RUNNING; a message sent from Chat its harness has not had for UNSEEN_SECONDS -- RUNNING; closed
     (ended, not kept, no process, nothing since) -- CLOSED, and put away (kept) not; its process ended in the middle
     of the turn, a new one running since with nothing -- STOPPED ("closed"); failed, nothing since -- FAILED; a menu
     its terminal shows as it starts -- ASKING, whatever else;
  5. an IDLE agent whose background tasks still run -- those started by the process it has, and, where no process
     is known to have it, with a sign of life in STALE_SECONDS -- is BACKGROUND, where it waits on any of them: a task
     its call said it leaves running once its work is done (`waited_on` False: a server, a preview, a watcher) leaves
     it IDLE, listed all the same; one that did not say is waited on.

`due` (AgentState's) is the next time the clock alone changes what it says: when to tick it. Statuses that depend on the
person (Finished, Saved) are the application's, not here -- but what Finished is measured by is: `user_turn_last`, the
latest activity of its newest turn with a message of the user's own in it. A message stored is the user's own unless
the runtime's `delivered` record says it came from another agent, a coordinator agent, a watch's news or an app -- an
app's that sends the user's own words aside (its sender's `by_user`) -- by its words, or by the row the `chat_stored`
record of its send names, the record stored before the message or after it; or unless it is a background agent's
report (`hand_back`). A turn another agent opened and the user said nothing in is not theirs to read: a coordinator
agent answering an actor, or a subagent its starter, is never Finished for it.

A read of an agent (`as_read`) adds what the log does not hold, never kept: the runtime's row of its session (the
model's Listed: the store's Agent and what the runtime holds of it now), given as the facts it is written as
(`row_facts`) -- the runtime writes them in the background, and one that serves no page
writes none -- and what is seen outside the log (`Outside`): whether the process ag recorded with its calls, or that
holds it open, still runs; a dialog its terminal shows; the runtime's own queue for it. `Why` says what a status came
of, as the home lists it and Chat shows it.
"""

import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple, cast

from lighthouse.agents.model.state import (MEMORY_FIELDS, AgentState, Ask, AskKind, BackgroundTask, Failing, Memory,
                                       Option, StatusCode)
from lighthouse.agents.log import APP_RECORDS, RECORDS, TOLD
from lighthouse.agents.knowledge.agents.agent_records import GOES_ON, HUNG_UP, OVER, STREAMING
from lighthouse.agents.model.agent import harness_of
from lighthouse.agents.model import event_types
from lighthouse.agents.model.agent import HarnessName, Listed
from lighthouse.agents.model.event import Event
from lighthouse.agents.model.harness import HarnessInfo
from lighthouse.agents.model.plain import new_list

STALE_SECONDS = 1800             # an unfinished turn with no process known to run: over, after this long
UNSEEN_SECONDS = 15.0            # a message from Chat its harness has not had this long: not seen (its terminal may ask
                                 # something first: Chat's view's), no longer shown at work (`_sent_pending`)
GIVE_UP_SECONDS = 90             # a failed call with no try since: given up (Claude Code waits at most ~40 s between
                                 # its tries)
GIVE_UP_LONG = 600               # the same for an error answered, where its record could still say (Retry-After)

TICK = "tick"
#: The runtime's facts (lighthouse/agents/execution/runtime/facts.py), which say what it did to a session, never what the agent says.
SESSION_MADE, SESSION_STATE, SESSION_DISCARDED = (event_types.SESSION_MADE, event_types.SESSION_STATE,
                                                  event_types.SESSION_DISCARDED)
RUNTIME = (SESSION_MADE, SESSION_STATE, SESSION_DISCARDED)
#: Dict[str, Any]ords: everything but the agent's conversation and what it is told.
NOT_CONVERSATION = frozenset(RECORDS + APP_RECORDS + RUNTIME)
#: The runtime's session states in which a process of its own has the session (facts.py's `status`).
WITH_PROCESS = ("starting", "running", "idle", "terminal")
CALLS_KEPT = 50                  # the most calls remembered (the platform's FAILED_READS before it)
SAID_KEPT = 20                   # the user's newest messages remembered, to tell one held stored since
DELIVERED_KEPT = 50              # the newest messages delivered from others remembered, to tell one stored since (one
                                 # delivered to an agent at work is stored at its turn's end)
USERS_KEPT = 8                   # the most messages of the user's own remembered of a turn
#: What leaves a turn its answer ended over: what it is told (the call that brings the next message stores what it says
#: first -- a reminder, tools gone -- after that call's record) and reasoning stored with the answer
KEEPS_ENDED = frozenset(("context", "agent_reasoning"))
SENT_BEFORE = 1.0                # a message stored this long before its harness's record says it was queued: it, sent
SETTLED_KEPT = 500               # how many settled asks are remembered (an ask settled before its own fact is stored)
OUTPUTS_KEPT = 200                # the most tasks' outputs remembered
RAN_KEPT = 200                    # how many calls an executor said ran are remembered (a start stored after its end)
ENDED_KEPT = 200                  # how many tasks' ends are remembered (a start stored after its end)
QUEUE_KEPT = 20                  # the most messages held for its turn's end remembered (one never sent nor taken out
                                 # stays in its record's queue)
TEXT_CHARS = 600                 # the most of a message's, a recap's or an ask's words kept
ERROR_CHARS = 2000
LATER = 0.001                    # a deadline is passed once the time is beyond it



@dataclass
class Outside:
    """What a read sees of an agent outside the log (module doc), never kept in its state."""
    alive: Optional[bool] = None     # the process that made its newest call, or holds it open, still runs (None: none
                                     # recorded, or it cannot be told)
    since: Optional[float] = None    # when that process began having it
    dialog: Optional[Dict[str, Any]] = None    # a dialog its terminal shows that no hook reported, shown long enough: {id, at,
                                     # menu (one its harness shows as it starts), ...} (status.py's `shown_ask`)
    queued: bool = False             # messages wait in the runtime's own queue for its terminal


@dataclass
class Why:
    """What a state's status came of, beside it: what the home lists of an agent and Chat shows."""
    turn_over: bool = True           # its turn over: by its answer, or ended by a stop (Esc, its record, given up,
                                     # cut off)
    cut: Optional[float] = None      # when its newest call was hung up on (Esc), as its turn ran
    stop: Optional[Dict[str, Any]] = None      # how its record says the turn stopped, where that ended it: {how, at, error, status}
    trouble: Optional[Dict[str, Any]] = None   # its calls failing (`failing`)
    ask: Optional[Dict[str, Any]] = None       # what it asks: an ask as remembered ({row, call, kind, async, at, ...}, `wait`), or
                                     # the dialog (`Outside`), `dialog` True
    tasks: List[Tuple[str, Dict[str, Any]]] = field(default_factory=new_list)   # its background tasks that run: (id, {kind, label, started,
                                     # event_at, written, active, waited_on})


#: What the reducer reads of an agent's harness: its info (the model's HarnessInfo) by the harness's name, handed in by
#: what runs the reducer -- the follower, given it by the agent service (service/process.py), and the view's reads -- so
#state/ : names no harness (DESIGN.md, "Step 20c"). None, or None for a name: a harness with neither flag the reducer
#reads : (`queue_ends_with_process`, `record_ends_turns`).
Lookup = Callable[[HarnessName], Optional[HarnessInfo]]


def _info(info: Optional[Lookup], m: Memory) -> Optional[HarnessInfo]:
    return info(harness_of(m.harness)) if info is not None else None      # (its log naming none: the default's)


def fresh(agent: str) -> AgentState:
    """An agent nothing has been heard of yet."""
    return AgentState(agent=agent, v=0, status=StatusCode.IDLE, memory=Memory())


def tick(at: float) -> Event:
    """The clock, at `at`, as an event: what a deadline is stepped on."""
    return Event(row=None, type=TICK, at=at, agent=None)


def step(state: Optional[AgentState], event: Event, info: Optional[Lookup] = None) -> AgentState:
    """The state after `event` (module doc): `state` None for an agent not heard of yet; `info`, its harness's
    (`Lookup`)."""
    old = state if state is not None else fresh(event.agent or "")
    memory = memory_of(old)
    remember(memory, event)
    return seen(old, memory, memory.now, info=info)


def memory_of(state: Optional[AgentState]) -> Memory:
    """A copy of what the state remembers, to step on (`remember`): a state kept before a field was remembered given its
    default; none, a fresh memory."""
    return state.memory.copy() if state is not None else Memory()


def of_this_reducer(memory: Dict[str, Any]) -> bool:
    """Whether a memory kept (a snapshot's) is one this reducer made: it holds every field it remembers -- one from
    before a field was added has not remembered it all along."""
    return set(MEMORY_FIELDS) <= set(memory)


def remember(memory: Memory, event: Event) -> None:
    """`event` taken into `memory` -- in place: `step` without its state worked out, for a reader that steps an agent's
    events on a memory of its own (a copy: `memory_of`) and works the state out once after them (`worked_out`)."""
    if event.type != TICK:
        _apply(memory, event)
    at = event.at
    if at is not None:
        memory.now = max(memory.now, float(at))


def worked_out(state: Optional[AgentState], agent: str, memory: Memory, info: Optional[Lookup] = None) -> AgentState:
    """The state `memory` makes, at the latest time it was told, keeping `state`'s version (None: a new agent's)."""
    old = state if state is not None else fresh(agent)
    return seen(old, memory, memory.now, info=info)


def listed(state: AgentState) -> bool:
    """Whether the agent is one a list shows: something of its conversation or of what it is told, or a session the
    runtime made, not discarded."""
    m = state.memory
    return not m.discarded and bool(m.events or m.session)


# ---- what each event changes

def _apply(m: Memory, e: Event) -> None:
    kind, at, row = e.type, _time(e.at), e.row
    payload: Dict[str, Any] = e.payload or {}           # (an object or None: as tail.py and `row_facts` give it)
    if isinstance(row, int):
        m.row = max(m.row, row)
    if kind in RUNTIME:
        _runtime(m, kind, payload, at)
    elif kind in NOT_CONVERSATION or "." in str(kind):
        _record(m, kind, payload, e, at, row)
    else:
        _conversation(m, kind, e, at, row)


def _conversation(m: Memory, kind: str, e: Event, at: Optional[float], row: Optional[int]) -> None:
    m.events += 1
    m.discarded = False
    if at is not None:
        m.created = at if m.created is None else min(m.created, at)
        m.last_event = at if m.last_event is None else max(m.last_event, at)
    if isinstance(row, int):
        m.event_row = row
    if kind in TOLD:                                  # told it: no call carries an answer back with it
        return
    turn: Optional[Dict[str, Any]] = dict(m.turn) if m.turn else None
    if kind in ("user_message", "tool_output") and isinstance(row, int):
        m.said_row_any = row
    if kind == "user_message" and not e.properties.get("hand_back"):
        words = said(e.text)
        if words:
            m.said_lately = (m.said_lately + [[words, at]])[-SAID_KEPT:]
            if any(_held_by(q, words, at) for q in m.queue.values()):
                m.queue = {k: q for k, q in m.queue.items() if not _held_by(q, words, at)}   # stored: sent
        if turn is None or turn.get("ended") is not None or over(m) or hung_up(m) is not None \
                or (m.stop and (m.stop["at"] or 0) >= (turn.get("began") or 0)):
            if turn is not None and users_turn(turn):   # the user's turn before this one: its latest activity, kept
                m.user_last = turn_activity(m, turn) or m.user_last
            turn = {"n": (turn or {}).get("n", 0) + 1, "began": at, "ended": None,
                    "message": " ".join(str(e.text or "").split())[:TEXT_CHARS], "first": row, "last": row,
                    "calls": 0, "users": [], "active": None, "at": None}
        known = said_key(words)
        if not any(k == known for k, _ in m.delivered):   # no delivery's record has its words: the user's own (so far)
            users: List[Any] = list(turn.get("users") or [])
            turn["users"] = (users + [[row, known]])[-USERS_KEPT:]
        m.said_at, m.said_row = at, row if isinstance(row, int) else m.said_row
    m.conversation, m.answers, m.turned = kind, {}, 0
    calls = m.calls
    for i in range(len(calls) - 1):                   # stored by the newest call: those before it are through
        c = calls[i]                                  # (`_open`, written out: for each event, every call kept -- most
        if c["id"] is None and not c["failed"] and not c["ended"] and not c.get("done"):   # of a log's replay)
            m.calls = _kept_calls([dict(c, done=True) if _open(c) else c for c in calls[:-1]] + calls[-1:])
            break
    if turn is not None:
        turn["last"] = row if isinstance(row, int) else turn.get("last")
        newest: float = turn.get("at") or 0.0
        turn["at"] = max(newest, at or 0.0) or None
        if kind == "agent_message":
            turn["ended"] = at
        elif kind not in KEEPS_ENDED:                 # its work goes on (a tool's call or output)
            turn["ended"] = None
        m.turn = turn


def _record(m: Memory, kind: str, p: Dict[str, Any], e: Event, at: Optional[float], row: Optional[int]) -> None:
    if kind == "model_call":
        m.harness = p.get("harness")
        if p.get("kind") == "turn":
            m.reads += 1
            m.last_read = at
            if isinstance(row, int):
                m.turned = m.call_row = row
            m.calls = _kept_calls(m.calls + [{
                "id": e.properties.get("read_id"), "at": at, "event": m.event_row, "failed": False, "status": None,
                "error": None, "failed_at": None, "failed_row": None, "answered": False, "ended": False,
                "done": False, "call": p.get("call")}])
            if m.turn:
                m.turn = dict(m.turn, calls=m.turn.get("calls", 0) + 1)
                if m.turn.get("ended") is None:       # its turn's: one after its answer ended is the next one's (the
                    _active(m, at)                    # call that brings its message is recorded before it is stored)
    elif kind == "harness":
        m.harness = p.get("harness")
    elif kind == "reply_end" and _older_end(m, p):
        m.answered = at if m.answered is None or at is None else max(m.answered, at)
        _active(m, at)
        _older_ended(m, p, e)
    elif kind in ("reply_part", "reply_end"):
        m.answered = at if m.answered is None or at is None else max(m.answered, at)
        _active(m, at)
        answers = dict(m.answers)
        key = str(e.properties.get("answer_id") or "")
        got: Dict[str, Any] = dict(answers.get(key) or {"row": None, "type": None, "ended": False, "stop": None})
        if kind == "reply_part":
            got["row"], got["type"] = row, p.get("type")
        else:
            got["ended"], got["stop"] = True, p.get("stop")
        answers[key] = got
        m.answers = answers
        calls = list(m.calls)
        ends = kind == "reply_end"
        i = _call_of(calls, e.properties.get("read_id")) if ends else len(calls) - 1 if calls else None
        if i is not None and not (calls[i]["answered"] and (calls[i]["ended"] or not ends)):
            calls[i] = dict(calls[i], answered=True, ended=calls[i]["ended"] or ends)
            m.calls = _kept_calls(calls)
        if kind == "reply_end" and isinstance(row, int):
            m.answer_end = {"row": row, "stop": p.get("stop")}
        if kind == "reply_end" and p.get("stop") in OVER and m.turn and m.turn.get("ended") is None:
            m.turn = dict(m.turn, ended=at)
    elif kind == "call_failed":
        _failed(m, e.properties.get("read_id"), p, at, row)
    elif kind == "session_file":
        m.followed = True
    elif kind == "recap":
        text = " ".join(str(p.get("text") or "").split())[:TEXT_CHARS]
        m.recap = text or None
    elif kind == "message_queued":
        if p.get("queued"):
            words = str(p.get("words") or p.get("text") or "")[:TEXT_CHARS]
            entry = {"words": words, "at": _time(p.get("at"))}
            if not any(_held_by(entry, w, when) for w, when in m.said_lately):   # not stored already: held
                m.queue = dict(list(dict(m.queue, **{str(p["queued"]): entry}).items())[-QUEUE_KEPT:])
    elif kind in ("message_sent", "message_withdrawn"):
        if p.get("queued") is not None and str(p["queued"]) in m.queue:
            queue = dict(m.queue)
            del queue[str(p["queued"])]
            m.queue = queue
        if kind == "message_sent" and not p.get("joins") and isinstance(p.get("at"), (int, float)):
            m.opened = max(m.opened, float(p["at"]))
    elif kind == "asked":
        _asked(m, p, row)
    elif kind in ("ask_settled", event_types.NOTICE_DISMISSED):
        call = p.get("call")
        if kind == event_types.NOTICE_DISMISSED:
            if not call:
                source, error_at = p.get("source"), _time(p.get("error_at"))
                current = m.stop if source == "stop" else failing(m) if source == "failure" else None
                if isinstance(source, str) and error_at is not None and current and current["at"] == error_at:
                    m.dismissed_errors = {**m.dismissed_errors, source: error_at}
            elif p.get("interrupt"):
                ask_at = _time(p.get("ask_at"))
                current = asking(m, True)
                # Esc's settlement can reach the log first. A different question or a newer turn wins.
                if ask_at is not None and (current is None or current.get("call") == call) \
                        and max(began(m) or 0, m.opened) <= ask_at:
                    m.dismissed_question = ask_at
        if call:
            if call in m.asks:
                asks = dict(m.asks)
                del asks[call]
                m.asks = asks
            if call not in m.settled:
                m.settled = (m.settled + [call])[-SETTLED_KEPT:]
    elif kind == "turn_stopped":
        m.stop = {"how": p.get("how") or "over", "at": p.get("at"),
                     "error": _clip(p.get("error"), ERROR_CHARS) or None,
                     "status": p.get("status") if isinstance(p.get("status"), int) else None}
    elif kind in ("task_started", "task_ended", "task_activity"):
        _task(m, kind, p)
    elif kind == event_types.BROWSER_NOTIFICATION:
        _browser_notification(m, p)
    elif kind == event_types.TODOS:
        _todos(m, p, at)
    elif kind == event_types.EXECUTOR_RAN:
        _ran(m, p)
    elif kind == event_types.DELIVERED and not by_user(p):   # another agent's, a watch's, an app's own: not the user's
        known = said_key(said(p.get("text")))
        m.delivered = (m.delivered + [[known, p.get("cid")]])[-DELIVERED_KEPT:]
        _not_users(m, lambda _row, k: k == known)     # (stored before its record)
    elif kind == event_types.CHAT_STORED:             # a send stored as the row `row`: a delivery's, none of the user's
        cid, stored = p.get("cid"), p.get("row")
        if cid and any(c == cid for _, c in m.delivered):
            _not_users(m, lambda r, _key: r == stored)
    elif kind == "chat_sent":
        text = str(p.get("text") or "").strip()
        if text and not text.startswith("/") and isinstance(p.get("at"), (int, float)):
            m.chat_at = max(m.chat_at or 0.0, float(p["at"]))
    elif kind == "answer_given":
        m.answer_at = max(m.answer_at or 0.0, _time(p.get("at")) or at or 0.0) or None
    elif kind == "terminal_input":
        m.typed = max(m.typed or 0.0, _time(p.get("at")) or at or 0.0) or None


def _kept_calls(calls: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The calls still to be read from: from the newest one through (answered whole, or carried back) on, CALLS_KEPT at
    most -- one before it can be neither the newest nor in a run of failures at it, and no word of it is to come."""
    through = max((i for i, c in enumerate(calls) if (c["ended"] or c.get("done")) and not c["failed"]), default=0)
    return calls[through:][-CALLS_KEPT:]


def _open(call: Dict[str, Any]) -> bool:
    """Whether a call is still to hear of: no read named, neither failed nor answered whole, nor carried back."""
    return call["id"] is None and not call["failed"] and not call["ended"] and not call.get("done")


def _older_end(m: Memory, p: Dict[str, Any]) -> bool:
    """Whether an answer's end is an older turn call's than the newest: it names its call (records.py's `call`, its
    hook's id for it) and the newest turn call names another. Codex and Claude Code send their next call once they
    have the whole answer, before its stream's end reaches the hook, so that end may be stored after the next call
    came in. An end or a newest call that names none (stored before calls were named, or a hook that names none)
    is read as ever. A side call is no turn call (`calls` keeps turns' alone): its end, which no hook writes now,
    would name no call of them."""
    named = p.get("call")
    newest = m.calls[-1].get("call") if m.calls else None
    return bool(named) and bool(newest) and named != newest


def _older_ended(m: Memory, p: Dict[str, Any], e: Event) -> None:
    """An older turn call's end (`_older_end`): that call ended, if still kept, and nothing else -- not the newest
    call's answer, nor the turn's end, nor its answer's (`answer_end`, `answers`: a turn is over by its newest call's
    answer alone)."""
    calls = list(m.calls)
    i = next((i for i, c in enumerate(calls) if c.get("call") == p.get("call")), None)
    if i is not None and not calls[i]["ended"]:
        read_id = e.properties.get("read_id")
        calls[i] = dict(calls[i], answered=True, ended=True,
                        id=calls[i]["id"] if calls[i]["id"] is not None else read_id)
        m.calls = _kept_calls(calls)


def _call_of(calls: List[Dict[str, Any]], read_id: Any) -> Optional[int]:
    """The call (its index) a read is of: the one it names -- or, its hook naming no read on its calls (as it does since
    it records a call as it comes in, before ag reads for it), the oldest still to hear of where the read fits among
    those named (ag reads a session's calls in order, and a read's id is above every earlier one's); an answer or a
    failure that names no read, the oldest still to hear of. None: none fits. A call whose answer a later call carried
    back is heard of no more (`_conversation`): a call ag never read leaves none waiting, to take another's read."""
    open_call = _open
    if read_id is None:
        return next((i for i, c in enumerate(calls) if open_call(c)), None)
    found = next((i for i, c in enumerate(calls) if c["id"] == read_id), None)
    if found is not None:
        return found
    below = max((i for i, c in enumerate(calls) if c["id"] is not None and c["id"] < read_id), default=-1)
    above = min((i for i, c in enumerate(calls) if c["id"] is not None and c["id"] > read_id), default=len(calls))
    found = next((i for i in range(below + 1, above) if open_call(calls[i])), None)
    if found is not None:
        calls[found] = dict(calls[found], id=read_id)
    return found


def _failed(m: Memory, read_id: Any, p: Dict[str, Any], at: Optional[float], row: Optional[int]) -> None:
    """A call failed, at `at`: the one it names (records.py's `call`, its hook's id for it), where the calls kept are
    named -- none, if that one is no longer kept --, else the one `_call_of` finds. A hang-up's failure is stored once
    ag's read for the call is through, which may be after the harness's next call came in -- Esc with a message
    queued: Claude Code stops the turn and sends it at once --, and read by its read alone it would fail that next call,
    which no read names yet (`_call_of`: the oldest still to hear of, the stopped one carried back by it)."""
    m.failed = at if m.failed is None or at is None else max(m.failed, at)
    calls = list(m.calls)
    named = p.get("call")
    if named and any(c.get("call") for c in calls):
        i = next((i for i, c in enumerate(calls) if c.get("call") == named), None)
    else:
        i = _call_of(calls, read_id)
    if i is None or calls[i]["failed"]:
        return
    calls[i] = dict(calls[i], failed=True, status=p.get("status"), error=_clip(p.get("error"), ERROR_CHARS) or "failed",
                    failed_at=at, failed_row=row, id=calls[i]["id"] if calls[i]["id"] is not None else read_id)
    m.calls = _kept_calls(calls)


def _asked(m: Memory, p: Dict[str, Any], row: Optional[int]) -> None:
    call = p.get("call")
    if call and call in m.settled:
        return                                      # settled before its own fact was stored
    key = str(call) if call else f"row:{row}"
    kind = p.get("kind") or "question"
    if kind == "permission":
        text = p.get("said") or p.get("tool") or ""
        options: List[str] = []
    elif kind == "plan":
        text, options = p.get("plan") or "", []
    else:
        asked: List[Any] = p.get("questions") or []
        questions = [cast(Dict[str, Any], q) for q in asked if isinstance(q, dict)]
        first: Dict[str, Any] = questions[0] if questions else {}
        text = first.get("question") or first.get("title") or ""
        offered: List[Any] = first.get("options") or []
        options = [_label(o) for o in offered if isinstance(o, (dict, str))]
    before: Dict[str, Any] = m.asks.get(key) or {}
    m.asks = dict(m.asks, **{key: {
        "first": before.get("first", row), "row": row, "at": p.get("at"), "kind": kind, "async": bool(p.get("async")),
        "call": call, "text": _clip(text, ERROR_CHARS), "options": options[:20]}})


def _ran(m: Memory, p: Dict[str, Any]) -> None:
    """An executor's record of a command run (`executor.ran`): the background tasks its call started are over -- a
    stand-in's background command, whose end Claude Code's own notice never tells (step 23) -- and the call kept, for a
    start stored after it."""
    call = p.get("call")
    if not call:
        return
    call = str(call)
    if any(t.get("call") == call for t in m.tasks.values()):
        m.tasks = {k: t for k, t in m.tasks.items() if t.get("call") != call}
    if call not in m.ran:
        m.ran = (m.ran + [call])[-RAN_KEPT:]


#: The most items of an agent's own list kept: a list longer is cut, its newest kept.
TODOS_KEPT = 100


def _todos(m: Memory, p: Dict[str, Any], at: Optional[float]) -> None:
    """(step 30) Its own list changed by its task tools (event_types.TODOS): set whole, an item added (to a new list
    where its harness had cleared the old one, `_cleared`), or one changed by its id (status "deleted": gone); when it
    changed remembered (`at`, the event's)."""
    op = p.get("op")
    items: List[Dict[str, Any]] = [dict(cast(Dict[str, Any], i)) for i in m.todos]
    given: Any = p.get("items")
    if op == "set" and isinstance(given, list):
        items = [dict(cast(Dict[str, Any], i)) for i in cast(List[Any], given) if isinstance(i, dict)]
    elif op == "add" and isinstance(p.get("item"), dict):
        new: Dict[str, Any] = dict(cast(Dict[str, Any], p["item"]))
        if _cleared(items, p.get("done_cleared_after"), m.todos_at, at):
            items = []
        items = [i for i in items if i.get("id") != new.get("id")] + [new]
    elif op == "update" and p.get("id") is not None:
        key = str(p["id"])
        if p.get("status") == "deleted":
            items = [i for i in items if i.get("id") != key]
        else:
            for i in items:
                if i.get("id") == key:
                    i.update({k: p[k] for k in ("status", "text", "active_form") if p.get(k) is not None})
    else:
        return
    m.todos = items[-TODOS_KEPT:]
    m.todos_at = at


def _cleared(items: List[Dict[str, Any]], after: Any, last: Optional[float], at: Optional[float]) -> bool:
    """Whether its harness had cleared its list itself, with no call to say so, before an item came (Claude Code clears
    one whose items are all completed, `after` seconds on -- the add's `done_cleared_after`): every item completed, and
    the list unchanged since for at least that long."""
    if not items or isinstance(after, bool) or not isinstance(after, (int, float)) or last is None or at is None:
        return False
    return all(i.get("status") == "completed" for i in items) and at - last >= after


def _task(m: Memory, kind: str, p: Dict[str, Any]) -> None:
    task = p.get("task")
    if not task:
        return
    task = str(task)
    tasks = m.tasks
    if kind == "task_started":
        output = m.outputs.get(task) or p.get("output")      # as its first start said: a resumed agent's too
        if p.get("output") and task not in m.outputs:
            m.outputs = dict(list(dict(m.outputs, **{task: p["output"]}).items())[-OUTPUTS_KEPT:])
        if p.get("call") and p["call"] in m.ran:            # its command ended before its start was stored
            return
        if task in m.ended and _ended_after(m.ended[task], p.get("kind"), p.get("at")):    # its run's end stored first
            return
        waited = p.get("waited_on")
        m.tasks = dict(tasks, **{task: {"kind": p.get("kind"), "label": p.get("label"), "started": p.get("at"),
                                           "output": output, "event": None, "event_at": None, "written": None,
                                           "call": p.get("call"),
                                           "waited_on": waited if isinstance(waited, bool) else None}})
    elif kind == "task_ended":
        m.ended = _end_kept(m.ended, task, p.get("at"))
        if task in tasks and _ends(p.get("at"), tasks[task]["kind"], tasks[task]["started"]):
            m.tasks = {k: v for k, v in tasks.items() if k != task}
    elif task not in tasks:
        return
    elif p.get("event"):
        m.tasks = dict(tasks, **{task: dict(tasks[task], event=_clip(p["event"], TEXT_CHARS), event_at=p.get("at"))})
    else:
        written = max(tasks[task]["written"] or 0, p.get("at") or 0) or None
        m.tasks = dict(tasks, **{task: dict(tasks[task], written=written)})


def _time_of(at: Any) -> Optional[float]:
    return float(at) if isinstance(at, (int, float)) and not isinstance(at, bool) else None


def _end_kept(ended: Dict[str, Any], task: str, at: Any) -> Dict[str, Any]:
    """`ended` with an end of task `task` at `at` taken in: the latest end known of it kept -- an older end read again
    (its record read again from its start by a follower), or one with no time, never replaces a later one -- the task
    newest last, the most ENDED_KEPT remembered."""
    was, now = _time_of(ended.get(task)), _time_of(at)
    if was is not None and (now is None or now < was):
        at = ended[task]
    rest = {k: v for k, v in ended.items() if k != task}
    return dict(list(dict(rest, **{task: at}).items())[-ENDED_KEPT:])


def _ends(ended: Any, kind: Any, started: Any) -> bool:
    """Whether an end at `ended` ends the run of a task of `kind` that started at `started`. A call Claude Code moved to
    the background (kind "call": its id its own, never started again) whenever it is stamped -- it may be stamped before
    its start, the call ending as it was moved there; any other, at or after its start: an end from before it started
    again (a resumed agent's task, its record read again from its start by a follower and stored late) is not this
    run's."""
    return kind == "call" or started is None or ended is None or ended >= started


def _ended_after(ended: Any, kind: Any, started: Any) -> bool:
    """Whether a start, at `started`, stored after an end of its task at `ended` is of the run that end ended: a call
    moved to the background always (`_ends`); any other only where both times say so -- an end from before it started
    again leaves the new run listed."""
    end, start = _time_of(ended), _time_of(started)
    return kind == "call" or (end is not None and start is not None and end >= start)


def _browser_notification(m: Memory, payload: Dict[str, Any]) -> None:
    key, kind = payload.get("key"), payload.get("kind")
    started, expires = _time(payload.get("started")), _time(payload.get("expires"))
    if not isinstance(key, str) or not key or kind not in ("wait", "watch") or started is None or expires is None:
        return
    key = "notification:browser:" + key
    if payload.get("pending") is True:
        m.tasks = dict(m.tasks, **{key: {
            "kind": "notification-browser-" + kind, "label": _clip(payload.get("label"), TEXT_CHARS),
            "started": started, "expires": expires, "waited_on": False,
        }})
    elif payload.get("pending") is False and key in m.tasks:
        m.tasks = {k: task for k, task in m.tasks.items() if k != key}


def _runtime(m: Memory, kind: str, p: Dict[str, Any], at: Optional[float]) -> None:
    when = _time(p.get("at")) or at
    if kind == SESSION_DISCARDED:
        m.discarded = True
        return
    session = dict(m.session or {"status": "stopped", "kept": 0, "ended": 0, "since": None, "at": when,
                                    "made": when, "adopted": False, "error": None})
    m.discarded = False
    if kind == SESSION_MADE:
        session["made"], session["adopted"] = when, bool(p.get("adopted"))
    else:
        status = p.get("status") or session["status"]
        if status in WITH_PROCESS and session["status"] not in WITH_PROCESS:
            session["since"] = _time(p["since"]) if "since" in p else when   # a process of its own has it from now
            #                                                                    on (a row's: when that process started)
        elif status not in WITH_PROCESS:
            session["since"] = None
        session.update(status=status, at=when)
        for field_name, kept_as in (("kept", "kept"), ("ended", "ended"), ("last_error", "error")):
            if field_name in p:                     # (facts.py's carry them all; one without keeps what it was)
                session[kept_as] = p[field_name] or (None if field_name == "last_error" else 0)
    m.session = session


# ---- what the state says, at a time

def seen(state: AgentState, memory: Memory, now: float, outside: Optional[Outside] = None,
         info: Optional[Lookup] = None) -> AgentState:
    """The state that `memory` makes at `now` (module doc), keeping `state`'s agent and version; `outside`: what a read
    sees of it outside the log (None: nothing)."""
    return _made(state, memory, _status(memory, now, outside, info))


def _made(state: AgentState, memory: Memory, said: Dict[str, Any]) -> AgentState:
    m = memory
    return AgentState(agent=state.agent, v=state.v, status=said["status"], asking=said["asking"],
                   failing=said["failing"], stopped=said["stopped"], queued=[q["words"] for q in said["held"]],
                   background=said["background"], recap=m.recap, todos=[dict(i) for i in m.todos],
                   todos_at=m.todos_at, memory=memory, due=said["due"])


def step_all(state: Optional[AgentState], events: List[Event], info: Optional[Lookup] = None) -> AgentState:
    """The state after `events`, in order: as `step` on each, the state worked out once, after the last."""
    if not events:
        return state if state is not None else fresh("")
    memory = memory_of(state)
    for event in events:
        remember(memory, event)
    return worked_out(state, events[0].agent or "", memory, info)


def as_read(state: Optional[AgentState], agent: str, now: float, row: Optional[Listed] = None,
            outside: Optional[Outside] = None, info: Optional[Lookup] = None) -> Tuple[AgentState, Why]:
    """The agent's state as a read at `now` finds it (module doc): `state` (None: nothing of it read) with the runtime's
    row of its session (`row`: the model's Listed) given as the facts it is written as, and what is seen outside the log
    (`outside`); and what its status came of. Nothing given is changed."""
    old = state if state is not None else fresh(agent)
    memory = memory_of(old)
    for event in row_facts(row, memory, now) if row is not None else ():
        _apply(memory, event)
    session = memory.session
    if row is not None and session:                  # whether a process of the runtime's has it now, as its row says,
        held = row.now                               # and when that started (None: not known);
        process = bool(held is not None and held.pid)
        memory.session = dict(session, process=process,
                              since=_time(held.since) if held is not None and process else None,
                              terminal=bool(held is not None and held.terminal))   # and whether that is a terminal
    memory.now = max(memory.now, now)
    said = _status(memory, now, outside, info)
    return _made(old, memory, said), said["why"]


def _fact(kind: str, payload: Dict[str, Any]) -> Event:
    """A fact a read gives the reducer (`row_facts`): of no row, no time of its own."""
    return Event(row=None, type=kind, at=None, agent=None, payload=payload)


def row_facts(row: Listed, memory: Memory, now: float) -> List[Event]:
    """The runtime's row of a session (the model's Listed: its Agent's status, kept, ended, last_error; of what the
    runtime holds of it now, its process's `since`, the messages sent from Chat, `sent`, the last answer typed from the
    page, `answer`, when keys were last typed into its terminal, `typed`) as the facts and actions the runtime writes of
    it -- those the state (`memory`) has not had yet. A session's state not as its row has it is given at `now`, its
    process's start at the row's `since`."""
    out: List[Event] = []
    session = memory.session
    a, held = row.agent, row.now
    made = _seconds(a.created_at)
    if session is None:
        out.append(_fact(SESSION_MADE, {"at": made or now, "harness": a.harness, "adopted": False}))
    status = a.status or (session.get("status") if session else None) or "stopped"   # (a row that says none: as it
    #                                                                                     was)
    if session is None or (session["status"], session["kept"] or 0, session["ended"] or 0) \
            != (status, a.kept or 0, a.ended or 0) \
            or (session["error"] or None) != (a.last_error or None):
        out.append(_fact(SESSION_STATE, {
            "at": now, "since": held.since if held is not None else None, "status": status, "kept": a.kept or 0,
            "ended": a.ended or 0, "last_error": a.last_error}))
    if held is None:
        return out
    for sent in held.sent:
        if sent.at > (memory.chat_at or 0):
            out.append(_fact("chat_sent", {"at": sent.at, "text": sent.text, "cid": sent.cid}))
    answer = held.answer
    if answer is not None and answer.at is not None:
        out.append(_fact("answer_given", {"at": answer.at, "call": answer.call}))
        if answer.closed and answer.call:                            # a permission answered here, its dialog seen closed
            out.append(_fact("ask_settled", {"call": answer.call, "how": "answered", "by": "platform"}))
    if held.typed is not None:
        out.append(_fact("terminal_input", {"at": held.typed}))
    return out


def over(m: Memory) -> bool:
    """Whether its turn is over, as what the model last answered says -- else the conversation's newest event (the home's
    `turn_over`)."""
    pending = [a for a in m.answers.values() if a["row"] is not None and (a["ended"] or m.turned <= a["row"])]
    if pending:                                     # (an answer that broke off as it streamed, a turn's call since: none)
        last = max(pending, key=lambda a: a["row"])
        why = last["stop"] if last["ended"] else STREAMING
        return False if why in GOES_ON else True if why in OVER else last["type"] == "agent_message"
    end = m.answer_end                           # an answer that ended after its newest call and after anything of
    if end and end["row"] >= m.call_row and end["row"] >= m.said_row_any:   # the user's or a tool's: as its stop
        return end["stop"] in OVER or end["stop"] not in GOES_ON                    # says, its reasoning stored before
    return m.conversation is None or m.conversation == "agent_message"      # its words no turn again


def last(m: Memory) -> Optional[float]:
    """Its latest activity: its newest call or answer; its newest event where it has neither (the home's `last`)."""
    return max(m.last_read or 0, m.answered or 0) or (None if m.reads else m.last_event)


def user_turn_last(m: Memory) -> Optional[float]:
    """Its latest activity in its newest turn with a message of the user's own in it (the home's `user_turn_last`, what
    the page's Finished is measured by): its newest turn's, where that is such a turn and did something, else what the
    newest such turn before it did last; None: none ever was (module doc). Never more than `last`, as the log says it:
    the home's record holds it to the home's own `last` besides (status.py's `with_state`)."""
    if users_turn(m.turn):
        got = turn_activity(m, m.turn)
        if got:
            return got
    return m.user_last


def turn_activity(m: Memory, turn: Dict[str, Any]) -> Optional[float]:
    """A turn's latest activity, as `last` counts it: its newest call or answer (`active`) -- its newest event only
    where the agent has neither a call nor an answer recorded (`at`): one whose calls `ag home merge` left behind is
    active as of its answer, not of its words stored after it."""
    return turn.get("active") or (None if m.reads or m.answered else turn.get("at"))


def _active(m: Memory, at: Optional[float]) -> None:
    """Its newest turn did something at `at` (a call of its, an answer)."""
    if m.turn and at is not None and at > (m.turn.get("active") or 0.0):
        m.turn = dict(m.turn, active=at)


def by_user(delivered: Dict[str, Any]) -> bool:
    """Whether a message delivered (a `delivered` record's payload, as tail.py reads it: its sender's `from` and
    `by_user`) is the user's own words all the same: an app's that sends what the user wrote (a Notes line sent to the
    agent) -- never another agent's, a coordinator agent's or a watch's, whatever they carry."""
    return delivered.get("from") == "app" and delivered.get("by_user") in (True, 1)


def users_turn(turn: Any) -> bool:
    """Whether a turn (Memory's `turn`) has a message of the user's own in it."""
    return bool(turn and turn.get("users"))


def said_key(words: str) -> str:
    """What a message's words (as `said` has them) are remembered by, to tell a message delivered from one of the
    user's: a digest, so a memory of fifty is small."""
    return hashlib.sha1(words.encode("utf-8", "replace")).hexdigest()[:16]


def _not_users(m: Memory, which: Callable[[Any, Any], bool]) -> None:
    """The messages of its newest turn `which` (of their row and key) names taken for no message of the user's own: a
    delivery's record of one, stored after it."""
    users = list(m.turn.get("users") or []) if m.turn else []
    kept = [u for u in users if not which(u[0], u[1])]
    if len(kept) != len(users):
        m.turn = dict(m.turn, users=kept)


def said(text: Any) -> str:
    """A message's words, as two are compared: its spaces as one, and a command run with `!` as the harness gives it
    ("!ls" the same as "! ls"; agent_records.py's `_said`)."""
    return " ".join(re.sub(r"^!\s*", "! ", str(text or "").strip()).split())[:TEXT_CHARS]


def _held_by(entry: Any, words: str, at: Optional[float]) -> bool:
    """Whether a message stored at `at` (its words `words`, as `said` has them) is the held one `entry`: the same words,
    stored no earlier than SENT_BEFORE before it was queued."""
    if not isinstance(entry, dict):
        return False
    held_one = cast(Dict[str, Any], entry)
    return said(held_one.get("words")) == words and held_one.get("at") is not None \
        and at is not None and at >= held_one["at"] - SENT_BEFORE


def held(m: Memory, h: Optional[HarnessInfo] = None) -> List[Dict[str, Any]]:
    """The messages its harness holds for its turn's end, and will send then ({words, at}): queued, neither sent nor
    taken out, not stored since -- nor queued before its session's process ended, where its harness's queue lives in
    its process (`queue_ends_with_process`: never sent, by that process or one after it)."""
    queue: List[Dict[str, Any]] = [cast(Dict[str, Any], q) if isinstance(q, dict) else {"words": str(q), "at": None}
                                   for q in m.queue.values()]
    ended = (m.session.get("ended") if m.session else None) or 0.0
    if h is not None and h.queue_ends_with_process and ended:
        queue = [q for q in queue if not (q["at"] is not None and q["at"] < ended)]
    return queue


def heard(m: Memory) -> Optional[float]:
    """When anything was last heard of its turn: its latest activity, a call's failure -- ag reads a call when it comes
    to it, which can be minutes after the call came in, and a failure follows that read -- or its newest message."""
    return max(last(m) or 0, m.failed or 0, m.said_at or 0) or None


def began(m: Memory) -> Optional[float]:
    """When its newest call began, as far as ag saw: its newest call, else event, or the newest message stored."""
    read = m.last_read if m.reads else m.last_event
    return max(read or 0, m.said_at or 0) or None


def failing(m: Memory) -> Optional[Dict[str, Any]]:
    """Its calls failing now (the home's `failing`): the run of failed calls at its newest -- or at the one before, a try
    under way since at the same event. {at, first, attempts, status, error, retrying}; None if they are not."""
    calls = list(reversed(m.calls))
    if not calls:
        return None
    retrying = not calls[0]["failed"]
    if retrying:
        if calls[0]["answered"] or len(calls) < 2 or not calls[1]["failed"] or calls[1]["event"] != calls[0]["event"] \
                or calls[1]["status"] == HUNG_UP:
            return None
        calls = calls[1:]
    run: List[Dict[str, Any]] = []
    for c in calls:
        if not c["failed"] or c["status"] == HUNG_UP or c["event"] != calls[0]["event"]:
            break
        run.append(c)
    if not run:
        return None
    return {"at": run[0]["failed_at"] or run[0]["at"], "first": run[-1]["failed_at"] or run[-1]["at"],
            "attempts": len(run), "status": run[0]["status"], "error": run[0]["error"], "retrying": retrying}


def give_up_after(failure: Dict[str, Any], followed: bool) -> float:
    return GIVE_UP_LONG if followed and failure["status"] is not None else GIVE_UP_SECONDS


def hung_up(m: Memory) -> Optional[float]:
    """When its newest call was hung up on (Esc) before its answer was through -- unless the user's message was stored
    since (a new call's: the harness hung up to send it); None if it was not."""
    newest = m.calls[-1] if m.calls else None
    if not (newest and newest["failed"] and newest["status"] == HUNG_UP):
        return None
    if m.said_row > (newest["failed_row"] or 0):
        return None
    return newest["failed_at"] or newest["at"]


def _moved_on(m: Memory, ask: Dict[str, Any]) -> bool:
    return ask.get("at") is not None and ask["at"] < m.opened


def asking(m: Memory, running: bool) -> Optional[Dict[str, Any]]:
    """What it waits on the user for (the home's `asking`): a RUNNING turn's ask not settled, the newest -- else a
    question it asked as its turn goes on, the oldest; an IDLE one's plan offered, the oldest."""
    open_asks = [a for a in m.asks.values() if not _moved_on(m, a)]
    if running:
        waits = [a for a in open_asks if a["call"] and not a["async"] and not str(a["call"]).startswith("plan:")]
        if waits:
            return dict(max(waits, key=lambda a: a["row"] or 0), wait=True)
        questions = [a for a in open_asks if a["kind"] == "question" and a["async"]]
        return dict(min(questions, key=lambda a: a["first"] or 0), wait=False) if questions else None
    plans = [a for a in open_asks if a["kind"] == "plan"]
    return dict(min(plans, key=lambda a: a["first"] or 0), wait=True, kind="plan", offer=True) if plans else None


def _status(m: Memory, now: float, outside: Optional[Outside] = None, info: Optional[Lookup] = None) -> Dict[str, Any]:
    seen_now = outside or Outside()
    out: Dict[str, Any] = {"stopped": None, "asking": None, "failing": None, "background": [], "due": None}
    why = Why()
    due: List[float] = []
    h = _info(info, m)
    waiting = held(m, h)
    cancelled_question = m.dismissed_question is not None and max(began(m) or 0, m.opened) <= m.dismissed_question
    turn_over = (over(m) or cancelled_question) and not waiting  # its harness goes on with a message held for its turn's end
    activity = heard(m)
    # 1. the turn
    if seen_now.alive is False:
        status = StatusCode.CLOSED                  # the process that made its calls, or held it, is gone
    elif turn_over:
        status = StatusCode.IDLE
    elif seen_now.alive is True:
        status = StatusCode.RUNNING                 # its process runs: no time limit
    elif activity is None or now - activity > STALE_SECONDS:
        status = StatusCode.IDLE                    # left unfinished this long: over
    else:
        status = StatusCode.RUNNING
        due.append(activity + STALE_SECONDS + LATER)
    # 2. how a running turn stopped
    cut = hung_up(m) if status == StatusCode.RUNNING else None
    if cut is not None:
        status, turn_over = StatusCode.IDLE, True
    trouble = failing(m) if status == StatusCode.RUNNING else None
    stop = m.stop if (status == StatusCode.RUNNING or cut is not None) else None
    if stop and (stop["at"] is None or stop["at"] < (began(m) or 0)):
        stop = None                                 # the turn before's
    if stop and stop["how"] == "over" and not (h and h.record_ends_turns):
        stop = None                                 # its calls say when a turn is over
    stopped = None
    if stop and stop["how"] == "error":
        status, stopped, turn_over = StatusCode.ERROR, "error", True
    elif stop:
        status, trouble, turn_over = StatusCode.IDLE, None, True
        stopped = "esc" if stop["how"] == "interrupted" else None
        if stop["how"] == "over":
            cut = None                                  # the harness completed this turn despite the disconnect
    elif trouble and not trouble["retrying"]:
        after = give_up_after(trouble, m.followed)
        if now - (trouble["at"] or now) > after:
            status, turn_over = StatusCode.ERROR, True   # no try since: given up
        else:
            due.append((trouble["at"] or now) + after + LATER)
    if cut is not None and stopped is None:
        stopped = "esc"
    if (stop and stop["how"] == "error" and stop["at"] is not None
            and stop["at"] == m.dismissed_errors.get("stop")) or (
        not stop and trouble and trouble["at"] == m.dismissed_errors.get("failure")
    ):
        if status == StatusCode.ERROR:
            status, stopped = StatusCode.IDLE, None
        stop, trouble = None, None
    # 3. what it asks
    ask = asking(m, status == StatusCode.RUNNING) if status in (StatusCode.RUNNING, StatusCode.IDLE) else None
    offer = None
    if ask and str(ask.get("call") or "").startswith("plan:"):
        offer, ask = ask, None                      # its plan proposed: asked where its terminal is the runtime's
    if ask:
        why.ask = ask
        if ask["wait"]:
            status = StatusCode.ASKING
    dialog = seen_now.dialog
    if dialog and status == StatusCode.RUNNING and not why.ask:
        why.ask, status = dict(dialog, wait=True, dialog=True), StatusCode.ASKING   # a dialog no hook reported
    # 4. the runtime's session
    session = m.session
    process = bool(session and session.get("process", session["status"] in WITH_PROCESS))
    if session:
        if offer and _terminal(session) and status == StatusCode.IDLE \
                and (session["since"] or 0) <= (offer.get("at") or 0) and not (m.typed and m.typed >= (offer.get("at") or 0)):
            why.ask, status = offer, StatusCode.ASKING
        sent = _sent_pending(m, session, now) if status != StatusCode.ASKING else None
        if session["status"] == "starting":
            status = StatusCode.STARTING
        elif session["status"] == "running" or seen_now.queued:
            status = StatusCode.RUNNING             # a headless turn, or messages wait in the runtime's queue for it
        elif sent is not None:
            status = StatusCode.RUNNING             # its terminal has a message from Chat its harness has not had
            due.append(sent + UNSEEN_SECONDS)
        elif status == StatusCode.CLOSED and session["kept"] and (last(m) or 0) <= session["kept"]:
            status = StatusCode.IDLE                # its process ended by the runtime's own end, kept: not closed
        elif session["ended"] and not session["kept"] and not process and seen_now.alive is not True \
                and (last(m) or 0) <= session["ended"]:
            status = StatusCode.CLOSED              # its process gone, seen ending, not used since
        elif status == StatusCode.RUNNING and session["ended"] and process \
                and max(last(m) or 0, m.said_at or 0) <= session["ended"] \
                and not (seen_now.alive and (seen_now.since or 0) < session["ended"]):
            status, stopped, turn_over = StatusCode.STOPPED, "closed", True   # its process ended mid-turn; a new one
            #                                                                    has had nothing (one open elsewhere
            #                                                                    since before may go on)
        elif status == StatusCode.IDLE and session["status"] == "failed" and (last(m) or 0) <= (session["at"] or 0):
            status = StatusCode.FAILED
    if dialog and dialog.get("menu") and not why.ask:
        why.ask, status = dict(dialog, wait=True, dialog=True), StatusCode.ASKING   # a menu as it starts: nothing goes
        #                                                                            on until it is answered
    # 5. background tasks
    tasks = _background(m, session, process, seen_now, status, now, due)
    out["background"] = [BackgroundTask(id=k, text=str(t.get("label") or t.get("kind") or "")) for k, t in tasks]
    if status == StatusCode.IDLE and any(t.get("waited_on") is not False for _, t in tasks):
        status = StatusCode.BACKGROUND              # (one left running once its work is done: idle, listed)
    if status == StatusCode.IDLE and stopped == "esc":
        status = StatusCode.STOPPED
    if trouble and status not in (StatusCode.ERROR, StatusCode.IDLE, StatusCode.STOPPED, StatusCode.CLOSED):
        out["failing"] = Failing(error=str(trouble["error"] or ""))
    elif status == StatusCode.ERROR:
        out["failing"] = Failing(error=str((stop.get("error") if stop else None)
                                           or (trouble.get("error") if trouble else None) or ""))
    out["status"], out["stopped"] = status, stopped
    if why.ask:
        a = why.ask
        kind = (AskKind.MENU.value if a.get("menu") else AskKind.PERMISSION.value) if a.get("dialog") else \
            a.get("kind") if a.get("kind") in {k.value for k in AskKind} else AskKind.QUESTION.value
        offered: List[Any] = a.get("options") or []
        options = [o if isinstance(o, str) else _label(o) for o in offered]
        out["asking"] = Ask(id=str(a.get("call") or a.get("id") or ""), kind=AskKind(kind),
                            text=a.get("text") or a.get("said") or a.get("title") or "",
                            options=[Option(id=str(i), label=label) for i, label in enumerate(options)])
    if status != StatusCode.CLOSED:
        notifications = [(key, task) for key, task in m.tasks.items()
                         if key.startswith("notification:browser:") and task["expires"] > now]
        why.tasks = tasks + notifications
        due.extend(task["expires"] for _, task in notifications)
    future = [d for d in due if d > now]
    out["due"] = min(future) if future else None
    out["held"] = waiting
    why.turn_over, why.cut, why.stop, why.trouble = turn_over, cut, stop, trouble
    out["why"] = why
    return out


def _terminal(session: Dict[str, Any]) -> bool:
    """Whether the runtime runs the session in a terminal: as its row says at a read, else as its facts do."""
    return bool(session.get("terminal", session["status"] == "terminal"))


def _sent_pending(m: Memory, session: Dict[str, Any], now: float) -> Optional[float]:
    """When the clock for a message sent from Chat to its terminal, not had by its harness, started (the platform's
    `_sent_pending` before it): sent after its latest activity, less than UNSEEN_SECONDS ago (or before its last answer typed
    from the page); None: none such."""
    if not _terminal(session) or not m.chat_at or m.chat_at <= (last(m) or 0):
        return None
    since = max(m.chat_at, m.answer_at or 0)
    return since if now - since < UNSEEN_SECONDS else None


def _background(m: Memory, session: Optional[Dict[str, Any]], process: bool, seen_now: Outside, status: StatusCode,
                now: float, due: List[float]) -> List[Tuple[str, Dict[str, Any]]]:
    """Its background tasks that still run, each with `active` (its last sign of life): none once it is closed or put
    away; those the process it has now started (the runtime's, else the one seen outside the log); where no process is
    known to have it, those with a sign of life lately."""
    if status == StatusCode.CLOSED or (session and session["kept"] and not process):
        return []
    since = session["since"] if process and session else seen_now.since
    known = process or seen_now.alive is True
    out: List[Tuple[str, Dict[str, Any]]] = []
    for key, t in m.tasks.items():
        if key.startswith("notification:browser:"):
            continue
        if since and t["started"] and t["started"] < since:
            continue                                # an earlier process's
        active = max((x for x in (t["started"], t["event_at"], t["written"]) if x), default=None)
        if not known:
            if active is None or now - active > STALE_SECONDS:
                continue
            due.append(active + STALE_SECONDS + LATER)
        out.append((key, dict(t, active=active)))
    return out


def _label(option: Any) -> str:
    """An option as its words: its label, given as an object ({label, ...}) or as itself."""
    return str(cast(Dict[str, Any], option).get("label") if isinstance(option, dict) else option)


def _seconds(value: Any) -> Optional[float]:
    """Seconds since the epoch, from a number or an ISO time (a row's `created_at`); None if neither."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    if isinstance(value, str) and value:
        try:
            stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
        return (stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)).timestamp()
    return None


def _time(value: Any) -> Optional[float]:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _clip(value: Any, chars: int) -> str:
    text = value if isinstance(value, str) else "" if value is None else str(value)
    return text if len(text) <= chars else text[:chars] + "…"
