"""The platform's own actions on a session, kept in its group as events of the session -- put in with ag's own code
in this process (lighthouse/core/log/writer.py: what `ag home insert` did), as naming.py keeps a name -- so what the
harness then did can be checked against what the reader did:

    chat_sent        text, cid: a message sent from Chat, once its harness has it -- typed into the session's
                     terminal, on its command line as it was launched, or given its agent run headless (DESIGN.md,
                     "Step 41": not when it is taken, held or queued) -- and the send's id; shown as pending until the
                     harness has stored it (agent_records.py's `typed`)
    answer_given     call, summary, expect: an answer to what the harness asks, typed into its terminal; what it
                     records is checked against `expect` (agent_records.py's `answer_of`)
    terminal_input   keys typed into the session's terminal from the page: the first after QUIET_SECONDS of none --
                     what the check that nothing was typed since a question was asked needs (sessions.py's `answer`)
    delivered        text, cid, sender: a message from another agent, or a watch's news, as it was typed (its envelope:
                     what the receiving model reads) and who it is from (model/sender.py's Sender) -- what Chat, `lighthouse
                     actors` and the policies know such a message by (DESIGN.md, "As built (22.4b)")
    chat_sending     cid, text, at (sender, another's): any of those, recorded BEFORE it is typed or queued -- waited
                     for, so the call that stores it finds it there and links it to its send (the context service's
                     `chat_stored`); {cid, failed} where it could not be sent, or was taken and never given

and, of what the harness asked, what its own record or calls would say once they could: a permission answered here
whose dialog the terminal then showed closed -- the tool it allowed may run long before its next call says so --
as `ask_settled` (call, how "answered", by "platform"; harness_kit's Facts), the same event its hook records then; and,
an agent run headless, what its driver says it asks that neither its record nor a hook records (codex's approvals):
`asked`, and `ask_settled` once answered or no longer asked (how "dropped").

Each has an id of its own, made when the action is taken, and its time (`at`). Each is put in in the background, in
the order taken (the writer's): the action is never held up for it, and a failure is a line in the platform's log,
never in the reader's way. Only a platform that serves a page keeps them (`ENABLED`, server.py's): a test's sessions
keep none.

    insert(group, events)            events put in, waited for (what keeps state in a group: groups.py's and
                                        folders.py's records, the runtime's facts) -> each one's row
    record(group, channel, events)   events of the actor's channel put in, not waited for (unless `wait`)

ON A COPY (a home whose data is a copy of a server's on another machine), for a session this instance runs on this
machine (agents/log.py's `local_records`), each is kept on this machine first (local_records.py), by what it records:
a fact of what already happened -- every `record`: a message given, keys typed, an answer, a question settled, one not
sent -- is written to its journal before `record` returns and committed here in the order taken, the server never
waited for; a record its action waits for -- `chat_sending`, a new session's membership (`start_record`) -- is
committed here before the action is taken, and NotSaved, in plain words, where it was not: then nothing is typed and
nothing started.
"""

import os
import sys
import threading
import time
import uuid
from typing import Any, Callable, Dict, List, Optional, Tuple, cast

from lighthouse.core.log import writer
from lighthouse.agents import log as agent_log
from lighthouse.agents.organization import members as store_groups
from lighthouse.core import home
from lighthouse.agents.model import event_types
from lighthouse.agents.model.agent import Answered, GroupId

CHAT_SENT, ANSWER_GIVEN, TERMINAL_INPUT = event_types.CHAT_SENT, event_types.ANSWER_GIVEN, event_types.TERMINAL_INPUT
DELIVERED, CHAT_SENDING = event_types.DELIVERED, event_types.CHAT_SENDING
ASK_SETTLED = event_types.ASK_SETTLED     # a harness's fact (Facts), kept here for a permission answered here
ASKED = event_types.ASKED                 # a harness's fact, kept here for what a headless agent asks unrecorded
ACTIONS = (CHAT_SENT, ANSWER_GIVEN, TERMINAL_INPUT, DELIVERED)
QUIET_SECONDS = 2.0             # keys typed after this long with none: another terminal_input
ENABLED = False                 # whether the actions are kept: by an agent service that follows ag (`keep`)
NotSaved = agent_log.NotSaved                 # a record an action waited for, not committed on this machine
NO_DATABASE = writer.NO_LOG                   # before a new group's first call made its database: tried again
NEW_GROUP_SECONDS = 30.0                   # for this long,
AGAIN_SECONDS = 2.0                           # this often

_typed: Dict[Tuple[str, str], float] = {}     # (group, channel) -> when keys were last typed there
_lock = threading.Lock()


def keep(on: bool) -> bool:
    """The actions kept from now on (`on`), or not -> whether they were: the agent service's switch, as it starts
    following ag and as it stops (service/process.py's `start_watching`, `shutdown`). The runtime's facts with them
    (facts.py)."""
    global ENABLED
    was, ENABLED = ENABLED, bool(on)  # pyright: ignore[reportConstantRedefinition] - a switch, as the module says
    return was


def new_event(kind: str, /, **payload: Any) -> Dict[str, Any]:
    """An event of type `kind` holding `payload` (with when: `at`) -- a payload's own "kind" (an ask's) its own."""
    return {"type": kind, "id": f"{kind}:{uuid.uuid4().hex}", "payload": {"at": time.time(), **payload}}


def runs_under(group: GroupId) -> str:
    """The home gatherer that handles log writes for this group."""
    return store_groups.runs_under(group)


def insert(group: GroupId, events: List[Dict[str, Any]]) -> List[Optional[int]]:
    """`events` put in in one insert, waited for, whether or not a page is served -- each in the channel its own
    `properties` name ({"channel": ...}; none: no channel's), under the group ag runs the group's writes under -> each
    one's row (None: stored already). RuntimeError if ag did not take them, in its words: what keeps state in the
    group (folders.py's records) needs to know."""
    try:
        return writer.insert(home.lighthouse(), runs_under(group), events)
    except (writer.NoLog, writer.NotWritten, ValueError) as exc:
        raise RuntimeError(str(exc)) from None


def start_record(group: GroupId, event: Dict[str, Any]) -> None:
    """A new session's membership (`event`, in its own channel), committed before its first turn: NotSaved (a
    RuntimeError) where a copy's own local session's was not committed on this machine -- nothing is started then."""
    own: Any = event.get("properties")
    channel: Any = cast(Dict[str, Any], own).get("channel") if isinstance(own, dict) else None
    local = agent_log.local_records(channel if isinstance(channel, str) else None)
    if local is not None:
        local.before(group, channel, [event], followup=True)
        return
    if home.copied(home.HOME):
        store_groups.start_record(group, event)
    else:
        insert(group, [event])


def record(group: Optional[GroupId], channel: Optional[str], events: List[Dict[str, Any]], wait: bool = False) -> None:
    """`events` put in the actor's channel, in the background, in their place in the order (`wait`: before returning).
    A new group's, before its first call made its database: tried again, AGAIN_SECONDS apart, for
    NEW_GROUP_SECONDS, while its home is there; any other failure a line in the log."""
    if not ENABLED or not group or not channel or not events:
        return
    local = agent_log.local_records(channel)
    if local is not None:                 # a copy's own local session: what happened, in this machine's journal now
        local.after(group, channel, events)
        return
    end, root, lighthouse = time.time() + NEW_GROUP_SECONDS, home.HOME, home.lighthouse()

    def failed(error: Optional[BaseException]) -> bool:
        """Whether to try again: a new gatherer's, still in time, its home still there. Said in the log, the rest."""
        if error is None:
            return False
        if isinstance(error, writer.NoLog) and time.time() < end and os.path.isdir(root):
            return True
        print(f"platform: {', '.join(e['type'] for e in events)} not kept for {channel}: {error}", file=sys.stderr,
              flush=True)
        return False

    def then(rows: List[Optional[int]], error: Optional[BaseException]) -> None:
        if failed(error):
            _later(ask)

    def ask() -> None:
        try:
            writer.put(lighthouse, lambda: store_groups.runs_under(group), events, {"channel": channel}, then=then)
        except ValueError as exc:
            failed(exc)

    if not wait:
        ask()
        return
    while True:
        try:
            writer.insert(lighthouse, store_groups.runs_under(group), events, {"channel": channel})
            return
        except (writer.NoLog, writer.NotWritten, ValueError) as exc:
            if not failed(exc):
                return
            time.sleep(AGAIN_SECONDS)


def _later(fn: Callable[[], None]) -> None:
    """`fn` run AGAIN_SECONDS from now, on a timer's thread: the writer's never held up for it."""
    timer = threading.Timer(AGAIN_SECONDS, fn)
    timer.daemon = True
    timer.start()


def chat_sent(group: GroupId, channel: str, text: str, at: Optional[float] = None, cid: Optional[str] = None) -> None:
    """`at`: when it was sent, where that was before now (as the platform took it, before typing it; a new codex
    session's, kept until it had its thread). `cid`: the send's id (sessions.py's `send`)."""
    record(group, channel, [new_event(CHAT_SENT, text=text, **({"at": at} if at is not None else {}),
                                      **({"cid": cid} if cid else {}))])


def chat_sending(group: GroupId, channel: str, text: str, at: float, cid: str,
                 sender: Optional[Dict[str, Any]] = None) -> None:
    """A message about to be typed into the session's terminal or queued for it (module doc): put in at once, before
    it is -- so the call that stores it, however soon, finds it -- but tried once: a group with no database yet (its
    first call makes it), or a log that did not take it, gets it in the background, as the rest are. `sender`: who it
    is from, another's (as `delivered` has it): what an agent service that never said it gave it says of it after
    (runner.py's `_lost_since`). A copy's own local session's (module doc, ON A COPY): committed on this machine
    before anything is typed, or NotSaved -- the message is not sent then, and never kept to be recorded later."""
    if not ENABLED or not group or not channel:
        return
    events = [new_event(CHAT_SENDING, text=text, at=at, cid=cid, **({"sender": sender} if sender is not None else {}))]
    local = agent_log.local_records(channel)
    if local is not None:
        local.before(group, channel, events, followup=True)
        return
    try:
        if home.copied(home.HOME):
            from lighthouse.agents.log import insert_local
            insert_local(store_groups.runs_under(group), events, {"channel": channel})
        else:
            writer.insert(home.lighthouse(), store_groups.runs_under(group), events, {"channel": channel})
    except (RuntimeError, writer.NoLog, writer.NotWritten, ValueError):
        record(group, channel, events)


def chat_not_sent(group: GroupId, channel: str, cid: str, why: Optional[str] = None) -> None:
    """The message `chat_sending` named could not be sent (the registry's `send` raised): never linked to one stored.
    `why`: what came of it, in Chat's words -- kept with the record, so it can be said again after a restart
    (the runner's `stored_unsent`)."""
    record(group, channel, [new_event(CHAT_SENDING, cid=cid, failed=True, **({"why": why} if why else {}))])


def delivered(group: GroupId, channel: str, text: str, sender: Dict[str, Any], at: Optional[float] = None,
              cid: Optional[str] = None) -> None:
    """A message from another agent, or a watch's news, delivered to the session: `text` as typed (its envelope),
    `sender` who it is from (model/sender.py), `at` and `cid` its send's (as `chat_sent` has them)."""
    record(group, channel, [new_event(DELIVERED, text=text, sender=sender, **({"at": at} if at is not None else {}),
                                      **({"cid": cid} if cid else {}))])


def answer_given(group: GroupId, channel: str, sent: Answered) -> None:
    """`sent`: the answer as the registry's `answer` gives it."""
    record(group, channel, [new_event(ANSWER_GIVEN, call=sent.call, summary=sent.summary, expect=sent.expect)])


def ask_settled(group: Optional[GroupId], channel: str, call: Optional[str], summary: Optional[str] = None,
                how: str = "answered") -> None:
    """A permission (`call`, its ask's key) answered here, its dialog seen closed -- or, a headless agent's, answered,
    or no longer asked (`how` "dropped") -- no longer asked."""
    record(group, channel, [new_event(ASK_SETTLED, call=call, how=how, result=None, by="platform",
                                   summary=summary)])


def asked(group: Optional[GroupId], channel: str, data: Dict[str, Any]) -> None:
    """What a headless agent asks that nothing else records (its driver's Ask's `asked`): {call (its key), kind, ...}."""
    record(group, channel, [new_event(ASKED, **data)])


def terminal_input(group: Optional[GroupId], channel: str, now: Optional[float] = None) -> None:
    """Keys typed into the session's terminal: recorded once QUIET_SECONDS passed with none."""
    now = time.time() if now is None else now
    with _lock:
        last, _typed[(group or "", channel)] = _typed.get((group or "", channel)), now
    if last is None or now - last >= QUIET_SECONDS:
        record(group, channel, [new_event(TERMINAL_INPUT)])
