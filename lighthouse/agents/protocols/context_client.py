"""context 2.1's clients and types: GENERATED from lighthouse/agents/protocols/context.json by `python -m
lighthouse.utils.rpc.generate` -- not edited by hand (`--check`, and its test, fail when it is stale).

    Handlers         what a server of it implements (a Protocol): each op a method, its arguments by name
    Client           its ops over client.py's Client (`connect(path, **options)`); AsyncClient over aio.py's
                     (`aconnect(path, **options)`, connected on its first call)
    ERRORS           its own errors' classes, by kind (rpc's own are rpc's)
"""

from typing import Any, Dict, Iterator, List, Optional, Protocol, Sequence, Type, Union, cast

try:
    from typing_extensions import NotRequired, TypedDict
except ImportError:                                  # (the standard library's, where it is not there)
    from typing import NotRequired, TypedDict

from lighthouse.utils import rpc
from lighthouse.utils.rpc import aio

INTERFACE = "context"
VERSION = "2.1"

#: A JSON number as it came, whole or not (json.dumps writes each as it is: 0 is not 0.0)
Number = Union[int, float]


#: properties by name: what the group's event types declare (the harness's `channel`, its `cwd`, ...); a request's are
#: on every event it inserts, and its read is made with them
Properties = Dict[str, Any]


class Event(TypedDict):
    """an event, as a caller sends it (the interface's doc)"""
    type: str
    """a name of the group's event types, or a new one"""
    payload: Any
    """stored and returned exactly as given"""
    id: NotRequired[Optional[str]]
    """stable: one sent again is a duplicate"""
    tokens: NotRequired[Optional[int]]
    """its cost, where the sender knows better than counting its text"""
    text: NotRequired[Optional[str]]
    """its readable text"""
    properties: NotRequired[Optional[Properties]]
    """its own, beside the request's (which win)"""


class Item(TypedDict):
    """an item of a context: a stored event, as it was sent (`id`, `payload`; its size as stored, `tokens`, whether that
    is the provider's count, `counted`, and under a basis `before_basis` or `opens_basis`), or the context manager's own
    (`type` "ag": `name`, `text`, `made_id`)"""
    type: str


class PreamblePart(TypedDict):
    """a part of what the harness sends besides its messages: its system prompt, its tool definitions"""
    name: str
    text: str


class Measured(TypedDict):
    """the provider's count of a read's context: the call's input tokens, cached ones included"""
    read_id: int
    tokens: int


class PropertyDecl(TypedDict):
    """a property an event type declares"""
    name: str
    required: NotRequired[bool]
    identifies: NotRequired[bool]
    """its values place a request in its lane: the harness's session"""


class EventTypeDecl(TypedDict):
    """an event type, as a caller declares it"""
    name: str
    properties: NotRequired[Optional[List[PropertyDecl]]]


class EventTypeOf(TypedDict):
    """an event type of the group, its id with it"""
    id: Optional[int]
    name: str
    properties: List[PropertyDecl]


class Read(TypedDict):
    """a context made for a call: what `rewrite`, `context`, `compaction` and `read` answer"""
    context: NotRequired[Optional[List[Item]]]
    """what the model gets, in order; null: the harness sends its own messages"""
    note: NotRequired[str]
    """what it came to, in words (the group's server.log has it too)"""
    read_id: NotRequired[Optional[int]]
    """the read logged (none read only): what `measured` and `counted` name"""
    tokens: NotRequired[Optional[int]]
    """the context's size by the policy's count"""
    budget: NotRequired[Optional[int]]
    """the size the policy keeps it under (null: none)"""
    sent_tokens: NotRequired[Optional[int]]
    """all the call sends by that count: every item, and the preamble"""
    basis: NotRequired[Any]
    """what it was built from (null: the history as it is)"""
    uncounted: NotRequired[Optional[List[str]]]
    """the ids of the events given that the provider has not counted yet"""
    inserted: NotRequired[List[int]]
    """the rows of the events it stored, and of those the harness had taken back and sends again: for a `withdraw`"""
    error: NotRequired[str]
    """why it failed (the log service down: nothing built); also how a hook's or a plugin's client that never raises
    says an rpc error"""
    error_kind: NotRequired[str]
    """that rpc error's kind (lost, timeout, unavailable, ...), where a client turned one into this answer"""


class Recorded(TypedDict):
    """whether a count was recorded"""
    recorded: NotRequired[bool]
    error: NotRequired[str]
    error_kind: NotRequired[str]


class Withdrawn(TypedDict):
    """how many events were withdrawn"""
    withdrawn: NotRequired[int]
    error: NotRequired[str]
    error_kind: NotRequired[str]


class Counted(TypedDict):
    """how many of each size were found"""
    events: NotRequired[int]
    made: NotRequired[int]
    preamble: NotRequired[int]
    error: NotRequired[str]
    error_kind: NotRequired[str]


class Inserted(TypedDict):
    """the events stored"""
    rows: NotRequired[List[Optional[int]]]
    """each event's row; null: stored already"""
    last: NotRequired[Optional[int]]
    """the row to respond to: the last event's, stored now or before"""
    kept: NotRequired[List[int]]
    """the rows of those the harness had taken back and sends again"""
    error: NotRequired[str]
    error_kind: NotRequired[str]


class Located(TypedDict):
    """an event's row"""
    row: NotRequired[Optional[int]]
    error: NotRequired[str]
    error_kind: NotRequired[str]


class Stored(TypedDict):
    """a stored event, as `latest` gives it"""
    id: Optional[str]
    payload: Any


class Latest(TypedDict):
    """the events last stored"""
    events: NotRequired[List[Stored]]
    error: NotRequired[str]
    error_kind: NotRequired[str]


class Types(TypedDict):
    """the group's event types"""
    event_types: NotRequired[List[EventTypeOf]]
    error: NotRequired[str]
    error_kind: NotRequired[str]


class TypeAdded(TypedDict):
    """an event type's id"""
    type_id: NotRequired[int]
    error: NotRequired[str]
    error_kind: NotRequired[str]


class Opened(TypedDict):
    """a group set up, and what it is"""
    group: NotRequired[str]
    properties: NotRequired[Properties]
    policy: NotRequired[str]
    pollers: NotRequired[Any]
    config: NotRequired[str]
    database: NotRequired[str]
    error: NotRequired[str]
    error_kind: NotRequired[str]


class Built(TypedDict):
    """what came of a build asked for, in the policy's words ({started}, {running}, {few}, {failed}, or {} for a policy
    that does not build)"""
    error: NotRequired[str]
    error_kind: NotRequired[str]


class Gap(TypedDict):
    """the read a cut-off call is logged as"""
    read_id: NotRequired[Optional[int]]
    error: NotRequired[str]
    error_kind: NotRequired[str]


class Completed(TypedDict):
    """the context model's answer to one prompt: its text ("" for none), the model it ran on, and why it gave none ("":
    it answered)"""
    text: NotRequired[str]
    model: NotRequired[str]
    error: NotRequired[str]
    error_kind: NotRequired[str]


class Stopped(TypedDict):
    """whether a read ran in the session's lane, and was told"""
    stopped: NotRequired[bool]
    error: NotRequired[str]
    error_kind: NotRequired[str]


class Change(TypedDict):
    """one change of the context side's databases, told after it committed -- that something was written, never what: a
    follower reads that from the databases"""
    v: NotRequired[int]
    group: NotRequired[Optional[str]]
    what: str
    """read, counts, open, build, tasks, boundary, events, llm, or a policy's own"""
    properties: NotRequired[Properties]
    row: NotRequired[Optional[int]]
    at: NotRequired[Number]


class Task(TypedDict):
    """a task the policy segmented an agent's history into"""
    channel: NotRequired[str]
    index: int
    name: Optional[str]
    description: Optional[str]
    first_row: Optional[int]
    last_row: Optional[int]
    tokens: Optional[int]
    started: NotRequired[Optional[Number]]
    """(reads) when its first event was stored"""
    ended: NotRequired[Optional[Number]]
    """(reads) when its last was"""


class Build(TypedDict):
    """a build of an agent's history"""
    build_id: NotRequired[int]
    status: NotRequired[Optional[str]]
    reason: NotRequired[Optional[str]]
    started: NotRequired[Optional[Number]]
    finished: NotRequired[Optional[Number]]
    through_row: NotRequired[Optional[int]]
    error: NotRequired[Optional[str]]
    since: NotRequired[int]
    """(tasks) its agent's user messages after the last row its builds went through"""


class Tasks(TypedDict):
    """what the policy made of a group's history"""
    tasks: List[Task]
    builds: Dict[str, Build]
    """each agent's latest build of its own, by channel, with its user messages since"""


class ReadOf(TypedDict):
    """one read of an agent's, as the read log keeps it"""
    read_id: int
    at: Optional[Number]
    row_id: Optional[int]
    basis: Any
    est_tokens: Optional[int]
    real_tokens: Optional[int]
    limit_tokens: Optional[int]
    recorded_tokens: Optional[int]
    sent_tokens: Optional[int]
    """the context side's count of all it returned, by the sizes stored now"""
    preamble_tokens: Optional[int]
    """the harness's preamble the call stated; null: none recorded"""
    tasks: int
    """the tasks begun by then"""
    rebuild: bool
    """its context came from another build than the read before"""


class Check(TypedDict):
    """a boundary check: whether an event began a new task"""
    row_id: int
    asked: Optional[Number]
    decided: Optional[Number]
    new_task: Optional[bool]
    why: Optional[str]


class Reads(TypedDict):
    """an agent's model calls, as the context side keeps them"""
    reads: List[ReadOf]
    tasks: List[Task]
    builds: List[Build]
    checks: List[Check]
    usage: Dict[str, Any]
    """every item every read sent, added up by kind and name: {tokens, entries: [{group, name, items, tokens}],
    not_counted}"""
    error: NotRequired[str]


class ReadItem(TypedDict):
    """an item of a read's context, in order"""
    position: Optional[int]
    group: str
    name: str
    tokens: int
    row_id: Optional[int]
    made_id: Optional[int]
    at: Optional[Number]
    text: str


class ReadItems(TypedDict):
    """what one read put in the context"""
    read_id: int
    found: bool
    """whether the read log has it"""
    cut: Optional[int]
    """where the build the read was made from cut the history"""
    at: Optional[Number]
    basis: Any
    real_tokens: Optional[int]
    items: List[ReadItem]
    preamble: List[ReadItem]
    """the harness's preamble the call stated"""
    error: NotRequired[str]


ERRORS: Dict[str, Type[rpc.Error]] = {}


class Handlers(Protocol):
    """What a server of context implements: each op, its arguments by name."""

    def rewrite(self, group: str, events: Optional[Sequence[Any]] = None, properties: Optional[Properties] = None,
                cwd: Optional[str] = None, measured: Optional[Any] = None, limit: Optional[Any] = None,
                preamble: Optional[Any] = None, process: Optional[Any] = None, run: Optional[Any] = None,
                latest_types: Optional[Any] = None) -> Read:
        """One model call: the events inserted, then the context read in response to the last -- or, a call that brings
        no event (all it sends restates what is stored: the call after it compacted mid-turn), to the conversation's
        newest stored event of `latest_types`. `measured`, an earlier read's count, is recorded first; `limit` is the
        harness's own limit for the call (where it compacts, or its window ends), in its provider's tokens, which the
        policy keeps under; `preamble` what the harness sends besides its messages, `process` ({pid, started}) the
        harness's process that made the call and `run` its run as its launcher named it, all kept with the read. A
        harness that counts the context exactly before sending it, and finds it over `budget`, reports that count
        (`measured`) and asks again. Never fails: a failure anywhere answers a null context."""
        ...

    def context(self, group: str, events: Optional[Sequence[Any]] = None, properties: Optional[Properties] = None,
                cwd: Optional[str] = None, limit: Optional[Any] = None, preamble: Optional[Any] = None,
                latest_types: Optional[Any] = None) -> Read:
        """A rewrite's context, read only: the events inserted, then the context the next call would get is made, and
        nothing else changes -- nothing polled, no read logged, no build or check started (what the policy writes as it
        reads goes to copies of the tables it writes). For a side call (a prompt suggestion) that sees the context
        without being one."""
        ...

    def compaction(self, group: str, events: Optional[Sequence[Any]] = None, properties: Optional[Properties] = None,
                   cwd: Optional[str] = None, limit: Optional[Any] = None, preamble: Optional[Any] = None,
                   latest_types: Optional[Any] = None) -> Read:
        """The harness is compacting its own history (Claude Code's /compact): the events inserted, the policy builds --
        a build that closes the running task and is adopted at the next read whatever its size -- and waits for it,
        until the harness hangs up; the context answered read only, for the compaction call."""
        ...

    def read(self, group: str, row: int, properties: Optional[Properties] = None, cwd: Optional[str] = None,
             limit: Optional[Any] = None, process: Optional[Any] = None, run: Optional[Any] = None) -> Read:
        """The context in response to the event of row `row`, read and logged."""
        ...

    def measured(self, group: str, read_id: int, tokens: int) -> Recorded:
        """The provider's count of read `read_id`'s context: the call's input tokens, cached ones included, reported
        after the call (or counted exactly before it)."""
        ...

    def withdraw(self, group: str, rows: Sequence[int], properties: Optional[Properties] = None,
                 read_id: Optional[int] = None) -> Withdrawn:
        """The harness took these events back (a call's `inserted`): it hung up on the call before the answer came, and
        does not send them again. Kept, but in no read and not in `latest`, until the harness sends one again (`insert`
        keeps it)."""
        ...

    def counted(self, group: str, properties: Optional[Properties] = None, counts: Optional[Any] = None,
                made: Optional[Any] = None, preamble_counts: Optional[Any] = None, left_out: Optional[Any] = None
                ) -> Counted:
        """Sizes the model's provider counted after the fact (a harness that can ask it), in place of the tokenizer's:
        of the events with these ids (and properties), the made items, the preamble parts; and what the harness left out
        of a read's context before sending it, taken off the read's sent_tokens. What is not a whole number of tokens is
        left out."""
        ...

    def insert(self, group: str, events: Sequence[Any], properties: Optional[Properties] = None,
               lane: Optional[str] = None) -> Inserted:
        """Events stored as they are, each its row (null: stored already), the one to respond to (`last`), and the rows
        of those the harness had taken back and sends again (`kept`). `lane` "records": records no read depends on (a
        hook's of what it saw), in a lane of their own beside the session's."""
        ...

    def insert_expected(self, group: str, event: Any, expect: Any, properties: Optional[Properties] = None,
                        lane: Optional[str] = None) -> Inserted:
        """One event stored as `insert` stores it, but only while what its caller checked still holds here (`expect`:
        {conversation, history, scope, listed, group}): the conversation -- its identifying properties, as the request's
        and the event's own name them; this history itself (a copy made anew, or its history made again, is another);
        this copy's membership as the history holds it (its scope, and the conversation listed where the caller found it
        listed); and the group its conversation is in (its latest `group` record's; with none, the group asked; null:
        not asked -- its session is gone). Checked once the request runs, after its lane's wait, in the transaction that
        stores it: refused ({expectation: which}), nothing written, where one does not hold, and wherever this history
        cannot check it (the home's data no copy here, or its conversations not told apart yet). A precondition its
        caller asks for: it grants nothing. For an authorized discard, event=null and expect.discard set its durable
        barrier; afterwards only a session_discarded with that receipt id can pass the barrier. The caller obtains
        explicit server deletion evidence before sending that event. With event=null and expect.cancel_discard=true the
        matching barrier is lifted after the server confirms it rejected the discard. `lane` as `insert`'s."""
        ...

    def locate(self, group: str, event_id: str, properties: Optional[Properties] = None) -> Located:
        """The row of the event `event_id` with these properties."""
        ...

    def latest(self, group: str, n: int, properties: Optional[Properties] = None, types: Optional[Any] = None,
               counted: Optional[Any] = None) -> Latest:
        """The `n` events last stored with exactly these identifying properties (of `types` alone, when given: the
        harness's conversation, not what its hook records besides), oldest first: where a harness that sends its whole
        history again, and gives its events ids of its own making, picks it up (the claude adaptor's Continuity). With
        `counted`, `n` counts those types alone, and every event of `types` since the oldest of them comes too (the
        harness's own notes); a `counted` that names no type is refused (Invalid: it would count nothing, and read the
        channel's whole history). Read only: no group set up for it."""
        ...

    def init(self, group: str, event_types: Optional[Sequence[Any]] = None) -> Types:
        """The group set up, these event types added: its event types."""
        ...

    def event_types(self, group: str) -> Types:
        """The group's event types."""
        ...

    def add_event_type(self, group: str, name: str, properties: Optional[Sequence[Any]] = None) -> TypeAdded:
        """An event type added to the group (one it has: its properties added): its id."""
        ...

    def open(self, group: str, properties: Optional[Properties] = None) -> Opened:
        """The group set up ahead of its calls: its policy, pollers and paths."""
        ...

    def build(self, group: str, properties: Optional[Properties] = None, min_messages: Optional[Any] = None) -> Built:
        """A build a reader asked for (the policy's `request_build`): started in the background, not waited for -- once
        the agent has `min_messages` user messages since its last."""
        ...

    def gap(self, group: str, properties: Optional[Properties] = None, at: Optional[Any] = None,
            process: Optional[Any] = None, run: Optional[Any] = None, lost: Optional[Any] = None) -> Gap:
        """A call whose read was cut off -- the service, or the worker answering it, gone under it; the harness's own
        messages sent -- logged in the read log, as its client says once it can."""
        ...

    def complete(self, group: str, prompt: str, system: str = "", purpose: str = "complete", effort: str = "",
                 seconds: float = 900, properties: Optional[Properties] = None, job: Optional[str] = None) -> Completed:
        """The context model ([context.model]) asked once, as a policy asks it -- the agent service's history jobs: a
        summary, a skill, a memory -- as a job of the service's own, through the supervisor (its output in the home's
        logs/jobs/context-complete.log), and waited for: its answer. `properties` (an agent's `channel`) and `job` (the
        caller's name for it) are what the call is put to, named on its record in the call log. Stopped, the job with
        it, when its client hangs up or cancels, or once its `seconds` and a minute more are over (`error` "stopped").
        Beside the lanes: a call of minutes holds up no read."""
        ...

    def hung_up(self, group: str, properties: Optional[Properties] = None) -> Stopped:
        """The harness hung up on the call its session's read is for (its user stopped it: Esc): that read, if one runs
        in the session's lane now, stops waiting for work of its own in the background and answers with what it has --
        the answer still comes, its `inserted` with it. Answered at once, beside the lanes; a read that has not begun is
        not touched (the harness says it again while it waits). A client that hangs up on a read, or cancels it, stops
        it the same way."""
        ...

    def follow(self, hub: str = "home") -> Iterator[Change]:
        """The context side's change feed (lighthouse/agents/context/feed.py): each change told, after it committed, as
        it comes -- a read logged, its counts, a session claimed (execution's claims tell it:
        lighthouse/agents/execution/runtime/claims.py), the policy's builds, tasks and boundary checks, a context
        source's events, the context model's calls. A change lost (the service starting again) delays an update and
        never makes one wrong. Every follower and every change of a hub go to one worker (the hub is the header's key).
        """
        ...

    def changed(self, what: str, group: Optional[str] = None, properties: Optional[Properties] = None,
                row: Optional[int] = None, at: Optional[float] = None, v: int = 1, hub: str = "home") -> None:
        """One change told to the hub's followers (`follow`): what any process that writes the context side's databases
        says, after it committed -- and execution's claims, a session's holder changed ("open"). Answered by nothing."""
        ...

    def tasks(self, group: str, agent: Optional[str] = None, agents: Optional[Sequence[str]] = None) -> Tasks:
        """What the policy made of a group's history: the tasks it segmented each agent's history into -- by agent and
        index -- and each agent's latest build of its own, with its user messages since (a join is no build of its own).
        Of `agent` alone, with one; else of `agents` (the group's, as the caller knows them), and with neither of every
        channel kept. None of either for a group with nothing stored."""
        ...

    def reads(self, group: str, agent: str) -> Reads:
        """An agent's model calls, as the read log keeps them: each read's sizes -- the context side's count of what it
        sent (`sent_tokens`), the harness's preamble, its count at the call (`recorded_tokens`), the policy's
        (`est_tokens`), the provider's (`real_tokens`) -- and whether it was a rebuild; the agent's tasks, builds and
        boundary checks; every token it was sent, by kind."""
        ...

    def read_items(self, group: str, read_id: int) -> ReadItems:
        """What read `read_id` put in the context, item by item in the order the model got them -- the agent's own
        events, verbatim (RECENT since the cut of the read's build, KEPT before it) and the context manager's own --
        each one's group, name, size (the manager's count) and whole text; and the harness's preamble the call stated.
        """
        ...


class Client:
    """context's ops, typed, over rpc.Client."""

    def __init__(self, link: rpc.Client) -> None:
        self.rpc = link

    def rewrite(self, group: str, events: Optional[Sequence[Any]] = None, properties: Optional[Properties] = None,
                cwd: Optional[str] = None, measured: Optional[Any] = None, limit: Optional[Any] = None,
                preamble: Optional[Any] = None, process: Optional[Any] = None, run: Optional[Any] = None,
                latest_types: Optional[Any] = None, *, timeout: Optional[float] = None) -> Read:
        """One model call: the events inserted, then the context read in response to the last -- or, a call that brings
        no event (all it sends restates what is stored: the call after it compacted mid-turn), to the conversation's
        newest stored event of `latest_types`. `measured`, an earlier read's count, is recorded first; `limit` is the
        harness's own limit for the call (where it compacts, or its window ends), in its provider's tokens, which the
        policy keeps under; `preamble` what the harness sends besides its messages, `process` ({pid, started}) the
        harness's process that made the call and `run` its run as its launcher named it, all kept with the read. A
        harness that counts the context exactly before sending it, and finds it over `budget`, reports that count
        (`measured`) and asks again. Never fails: a failure anywhere answers a null context."""
        return cast(Read, self.rpc.call("rewrite", {"group": group, "events": events, "properties": properties, "cwd": cwd, "measured": measured, "limit": limit, "preamble": preamble, "process": process, "run": run, "latest_types": latest_types},
                                                   key=group, timeout=timeout))

    def context(self, group: str, events: Optional[Sequence[Any]] = None, properties: Optional[Properties] = None,
                cwd: Optional[str] = None, limit: Optional[Any] = None, preamble: Optional[Any] = None,
                latest_types: Optional[Any] = None, *, timeout: Optional[float] = None) -> Read:
        """A rewrite's context, read only: the events inserted, then the context the next call would get is made, and
        nothing else changes -- nothing polled, no read logged, no build or check started (what the policy writes as it
        reads goes to copies of the tables it writes). For a side call (a prompt suggestion) that sees the context
        without being one."""
        return cast(Read, self.rpc.call("context", {"group": group, "events": events, "properties": properties, "cwd": cwd, "limit": limit, "preamble": preamble, "latest_types": latest_types},
                                                   key=group, timeout=timeout))

    def compaction(self, group: str, events: Optional[Sequence[Any]] = None, properties: Optional[Properties] = None,
                   cwd: Optional[str] = None, limit: Optional[Any] = None, preamble: Optional[Any] = None,
                   latest_types: Optional[Any] = None, *, timeout: Optional[float] = None) -> Read:
        """The harness is compacting its own history (Claude Code's /compact): the events inserted, the policy builds --
        a build that closes the running task and is adopted at the next read whatever its size -- and waits for it,
        until the harness hangs up; the context answered read only, for the compaction call."""
        return cast(Read, self.rpc.call("compaction", {"group": group, "events": events, "properties": properties, "cwd": cwd, "limit": limit, "preamble": preamble, "latest_types": latest_types},
                                                      key=group, timeout=timeout))

    def read(self, group: str, row: int, properties: Optional[Properties] = None, cwd: Optional[str] = None,
             limit: Optional[Any] = None, process: Optional[Any] = None, run: Optional[Any] = None, *,
             timeout: Optional[float] = None) -> Read:
        """The context in response to the event of row `row`, read and logged."""
        return cast(Read, self.rpc.call("read", {"group": group, "row": row, "properties": properties, "cwd": cwd, "limit": limit, "process": process, "run": run},
                                                key=group, timeout=timeout))

    def measured(self, group: str, read_id: int, tokens: int, *, timeout: Optional[float] = None) -> Recorded:
        """The provider's count of read `read_id`'s context: the call's input tokens, cached ones included, reported
        after the call (or counted exactly before it)."""
        return cast(Recorded, self.rpc.call("measured", {"group": group, "read_id": read_id, "tokens": tokens},
                                                        key=group, timeout=timeout))

    def withdraw(self, group: str, rows: Sequence[int], properties: Optional[Properties] = None,
                 read_id: Optional[int] = None, *, timeout: Optional[float] = None) -> Withdrawn:
        """The harness took these events back (a call's `inserted`): it hung up on the call before the answer came, and
        does not send them again. Kept, but in no read and not in `latest`, until the harness sends one again (`insert`
        keeps it)."""
        return cast(Withdrawn, self.rpc.call("withdraw", {"group": group, "rows": rows, "properties": properties, "read_id": read_id},
                                                         key=group, timeout=timeout))

    def counted(self, group: str, properties: Optional[Properties] = None, counts: Optional[Any] = None,
                made: Optional[Any] = None, preamble_counts: Optional[Any] = None, left_out: Optional[Any] = None, *,
                timeout: Optional[float] = None) -> Counted:
        """Sizes the model's provider counted after the fact (a harness that can ask it), in place of the tokenizer's:
        of the events with these ids (and properties), the made items, the preamble parts; and what the harness left out
        of a read's context before sending it, taken off the read's sent_tokens. What is not a whole number of tokens is
        left out."""
        return cast(Counted, self.rpc.call("counted", {"group": group, "properties": properties, "counts": counts, "made": made, "preamble_counts": preamble_counts, "left_out": left_out},
                                                      key=group, timeout=timeout))

    def insert(self, group: str, events: Sequence[Any], properties: Optional[Properties] = None,
               lane: Optional[str] = None, *, timeout: Optional[float] = None) -> Inserted:
        """Events stored as they are, each its row (null: stored already), the one to respond to (`last`), and the rows
        of those the harness had taken back and sends again (`kept`). `lane` "records": records no read depends on (a
        hook's of what it saw), in a lane of their own beside the session's."""
        return cast(Inserted, self.rpc.call("insert", {"group": group, "events": events, "properties": properties, "lane": lane},
                                                      key=group, timeout=timeout))

    def insert_expected(self, group: str, event: Any, expect: Any, properties: Optional[Properties] = None,
                        lane: Optional[str] = None, *, timeout: Optional[float] = None) -> Inserted:
        """One event stored as `insert` stores it, but only while what its caller checked still holds here (`expect`:
        {conversation, history, scope, listed, group}): the conversation -- its identifying properties, as the request's
        and the event's own name them; this history itself (a copy made anew, or its history made again, is another);
        this copy's membership as the history holds it (its scope, and the conversation listed where the caller found it
        listed); and the group its conversation is in (its latest `group` record's; with none, the group asked; null:
        not asked -- its session is gone). Checked once the request runs, after its lane's wait, in the transaction that
        stores it: refused ({expectation: which}), nothing written, where one does not hold, and wherever this history
        cannot check it (the home's data no copy here, or its conversations not told apart yet). A precondition its
        caller asks for: it grants nothing. For an authorized discard, event=null and expect.discard set its durable
        barrier; afterwards only a session_discarded with that receipt id can pass the barrier. The caller obtains
        explicit server deletion evidence before sending that event. With event=null and expect.cancel_discard=true the
        matching barrier is lifted after the server confirms it rejected the discard. `lane` as `insert`'s."""
        return cast(Inserted, self.rpc.call("insert_expected", {"group": group, "event": event, "expect": expect, "properties": properties, "lane": lane},
                                                               key=group, timeout=timeout))

    def locate(self, group: str, event_id: str, properties: Optional[Properties] = None, *,
               timeout: Optional[float] = None) -> Located:
        """The row of the event `event_id` with these properties."""
        return cast(Located, self.rpc.call("locate", {"group": group, "event_id": event_id, "properties": properties},
                                                     key=group, timeout=timeout))

    def latest(self, group: str, n: int, properties: Optional[Properties] = None, types: Optional[Any] = None,
               counted: Optional[Any] = None, *, timeout: Optional[float] = None) -> Latest:
        """The `n` events last stored with exactly these identifying properties (of `types` alone, when given: the
        harness's conversation, not what its hook records besides), oldest first: where a harness that sends its whole
        history again, and gives its events ids of its own making, picks it up (the claude adaptor's Continuity). With
        `counted`, `n` counts those types alone, and every event of `types` since the oldest of them comes too (the
        harness's own notes); a `counted` that names no type is refused (Invalid: it would count nothing, and read the
        channel's whole history). Read only: no group set up for it."""
        return cast(Latest, self.rpc.call("latest", {"group": group, "n": n, "properties": properties, "types": types, "counted": counted},
                                                    key=group, timeout=timeout))

    def init(self, group: str, event_types: Optional[Sequence[Any]] = None, *, timeout: Optional[float] = None
             ) -> Types:
        """The group set up, these event types added: its event types."""
        return cast(Types, self.rpc.call("init", {"group": group, "event_types": event_types}, key=group,
                                                 timeout=timeout))

    def event_types(self, group: str, *, timeout: Optional[float] = None) -> Types:
        """The group's event types."""
        return cast(Types, self.rpc.call("event_types", {"group": group}, key=group, timeout=timeout))

    def add_event_type(self, group: str, name: str, properties: Optional[Sequence[Any]] = None, *,
                       timeout: Optional[float] = None) -> TypeAdded:
        """An event type added to the group (one it has: its properties added): its id."""
        return cast(TypeAdded, self.rpc.call("add_event_type", {"group": group, "name": name, "properties": properties},
                                                               key=group, timeout=timeout))

    def open(self, group: str, properties: Optional[Properties] = None, *, timeout: Optional[float] = None) -> Opened:
        """The group set up ahead of its calls: its policy, pollers and paths."""
        return cast(Opened, self.rpc.call("open", {"group": group, "properties": properties}, key=group, timeout=timeout
                                                  ))

    def build(self, group: str, properties: Optional[Properties] = None, min_messages: Optional[Any] = None, *,
              timeout: Optional[float] = None) -> Built:
        """A build a reader asked for (the policy's `request_build`): started in the background, not waited for -- once
        the agent has `min_messages` user messages since its last."""
        return cast(Built, self.rpc.call("build", {"group": group, "properties": properties, "min_messages": min_messages},
                                                  key=group, timeout=timeout))

    def gap(self, group: str, properties: Optional[Properties] = None, at: Optional[Any] = None,
            process: Optional[Any] = None, run: Optional[Any] = None, lost: Optional[Any] = None, *,
            timeout: Optional[float] = None) -> Gap:
        """A call whose read was cut off -- the service, or the worker answering it, gone under it; the harness's own
        messages sent -- logged in the read log, as its client says once it can."""
        return cast(Gap, self.rpc.call("gap", {"group": group, "properties": properties, "at": at, "process": process, "run": run, "lost": lost},
                                              key=group, timeout=timeout))

    def complete(self, group: str, prompt: str, system: str = "", purpose: str = "complete", effort: str = "",
                 seconds: float = 900, properties: Optional[Properties] = None, job: Optional[str] = None, *,
                 timeout: Optional[float] = None) -> Completed:
        """The context model ([context.model]) asked once, as a policy asks it -- the agent service's history jobs: a
        summary, a skill, a memory -- as a job of the service's own, through the supervisor (its output in the home's
        logs/jobs/context-complete.log), and waited for: its answer. `properties` (an agent's `channel`) and `job` (the
        caller's name for it) are what the call is put to, named on its record in the call log. Stopped, the job with
        it, when its client hangs up or cancels, or once its `seconds` and a minute more are over (`error` "stopped").
        Beside the lanes: a call of minutes holds up no read."""
        return cast(Completed, self.rpc.call("complete", {"group": group, "prompt": prompt, "system": system, "purpose": purpose, "effort": effort, "seconds": seconds, "properties": properties, "job": job},
                                                         key=group, timeout=timeout))

    def hung_up(self, group: str, properties: Optional[Properties] = None, *, timeout: Optional[float] = None
                ) -> Stopped:
        """The harness hung up on the call its session's read is for (its user stopped it: Esc): that read, if one runs
        in the session's lane now, stops waiting for work of its own in the background and answers with what it has --
        the answer still comes, its `inserted` with it. Answered at once, beside the lanes; a read that has not begun is
        not touched (the harness says it again while it waits). A client that hangs up on a read, or cancels it, stops
        it the same way."""
        return cast(Stopped, self.rpc.call("hung_up", {"group": group, "properties": properties}, key=group,
                                                      timeout=timeout))

    def follow(self, hub: str = "home", *, timeout: Optional[float] = None) -> rpc.Feed[Change]:
        """The context side's change feed (lighthouse/agents/context/feed.py): each change told, after it committed, as
        it comes -- a read logged, its counts, a session claimed (execution's claims tell it:
        lighthouse/agents/execution/runtime/claims.py), the policy's builds, tasks and boundary checks, a context
        source's events, the context model's calls. A change lost (the service starting again) delays an update and
        never makes one wrong. Every follower and every change of a hub go to one worker (the hub is the header's key).
        """
        return self.rpc.feed("follow", {"hub": hub}, key=hub, timeout=timeout)

    def changed(self, what: str, group: Optional[str] = None, properties: Optional[Properties] = None,
                row: Optional[int] = None, at: Optional[float] = None, v: int = 1, hub: str = "home") -> None:
        """One change told to the hub's followers (`follow`): what any process that writes the context side's databases
        says, after it committed -- and execution's claims, a session's holder changed ("open"). Answered by nothing."""
        self.rpc.tell("changed", {"what": what, "group": group, "properties": properties, "row": row, "at": at, "v": v, "hub": hub},
                                 key=hub)

    def tasks(self, group: str, agent: Optional[str] = None, agents: Optional[Sequence[str]] = None, *,
              timeout: Optional[float] = None) -> Tasks:
        """What the policy made of a group's history: the tasks it segmented each agent's history into -- by agent and
        index -- and each agent's latest build of its own, with its user messages since (a join is no build of its own).
        Of `agent` alone, with one; else of `agents` (the group's, as the caller knows them), and with neither of every
        channel kept. None of either for a group with nothing stored."""
        return cast(Tasks, self.rpc.call("tasks", {"group": group, "agent": agent, "agents": agents}, key=group,
                                                  timeout=timeout))

    def reads(self, group: str, agent: str, *, timeout: Optional[float] = None) -> Reads:
        """An agent's model calls, as the read log keeps them: each read's sizes -- the context side's count of what it
        sent (`sent_tokens`), the harness's preamble, its count at the call (`recorded_tokens`), the policy's
        (`est_tokens`), the provider's (`real_tokens`) -- and whether it was a rebuild; the agent's tasks, builds and
        boundary checks; every token it was sent, by kind."""
        return cast(Reads, self.rpc.call("reads", {"group": group, "agent": agent}, key=group, timeout=timeout))

    def read_items(self, group: str, read_id: int, *, timeout: Optional[float] = None) -> ReadItems:
        """What read `read_id` put in the context, item by item in the order the model got them -- the agent's own
        events, verbatim (RECENT since the cut of the read's build, KEPT before it) and the context manager's own --
        each one's group, name, size (the manager's count) and whole text; and the harness's preamble the call stated.
        """
        return cast(ReadItems, self.rpc.call("read_items", {"group": group, "read_id": read_id}, key=group,
                                                           timeout=timeout))


class AsyncClient:
    """context's ops, typed, over aio.AsyncClient (connected on its first call)."""

    def __init__(self, link: aio.AsyncClient) -> None:
        self.rpc = link

    async def rewrite(self, group: str, events: Optional[Sequence[Any]] = None, properties: Optional[Properties] = None,
                      cwd: Optional[str] = None, measured: Optional[Any] = None, limit: Optional[Any] = None,
                      preamble: Optional[Any] = None, process: Optional[Any] = None, run: Optional[Any] = None,
                      latest_types: Optional[Any] = None, *, timeout: Optional[float] = None) -> Read:
        """One model call: the events inserted, then the context read in response to the last -- or, a call that brings
        no event (all it sends restates what is stored: the call after it compacted mid-turn), to the conversation's
        newest stored event of `latest_types`. `measured`, an earlier read's count, is recorded first; `limit` is the
        harness's own limit for the call (where it compacts, or its window ends), in its provider's tokens, which the
        policy keeps under; `preamble` what the harness sends besides its messages, `process` ({pid, started}) the
        harness's process that made the call and `run` its run as its launcher named it, all kept with the read. A
        harness that counts the context exactly before sending it, and finds it over `budget`, reports that count
        (`measured`) and asks again. Never fails: a failure anywhere answers a null context."""
        return cast(Read, await self.rpc.call("rewrite", {"group": group, "events": events, "properties": properties, "cwd": cwd, "measured": measured, "limit": limit, "preamble": preamble, "process": process, "run": run, "latest_types": latest_types},
                                                         key=group, timeout=timeout))

    async def context(self, group: str, events: Optional[Sequence[Any]] = None, properties: Optional[Properties] = None,
                      cwd: Optional[str] = None, limit: Optional[Any] = None, preamble: Optional[Any] = None,
                      latest_types: Optional[Any] = None, *, timeout: Optional[float] = None) -> Read:
        """A rewrite's context, read only: the events inserted, then the context the next call would get is made, and
        nothing else changes -- nothing polled, no read logged, no build or check started (what the policy writes as it
        reads goes to copies of the tables it writes). For a side call (a prompt suggestion) that sees the context
        without being one."""
        return cast(Read, await self.rpc.call("context", {"group": group, "events": events, "properties": properties, "cwd": cwd, "limit": limit, "preamble": preamble, "latest_types": latest_types},
                                                         key=group, timeout=timeout))

    async def compaction(self, group: str, events: Optional[Sequence[Any]] = None,
                         properties: Optional[Properties] = None, cwd: Optional[str] = None,
                         limit: Optional[Any] = None, preamble: Optional[Any] = None,
                         latest_types: Optional[Any] = None, *, timeout: Optional[float] = None) -> Read:
        """The harness is compacting its own history (Claude Code's /compact): the events inserted, the policy builds --
        a build that closes the running task and is adopted at the next read whatever its size -- and waits for it,
        until the harness hangs up; the context answered read only, for the compaction call."""
        return cast(Read, await self.rpc.call("compaction", {"group": group, "events": events, "properties": properties, "cwd": cwd, "limit": limit, "preamble": preamble, "latest_types": latest_types},
                                                            key=group, timeout=timeout))

    async def read(self, group: str, row: int, properties: Optional[Properties] = None, cwd: Optional[str] = None,
                   limit: Optional[Any] = None, process: Optional[Any] = None, run: Optional[Any] = None, *,
                   timeout: Optional[float] = None) -> Read:
        """The context in response to the event of row `row`, read and logged."""
        return cast(Read, await self.rpc.call("read", {"group": group, "row": row, "properties": properties, "cwd": cwd, "limit": limit, "process": process, "run": run},
                                                      key=group, timeout=timeout))

    async def measured(self, group: str, read_id: int, tokens: int, *, timeout: Optional[float] = None) -> Recorded:
        """The provider's count of read `read_id`'s context: the call's input tokens, cached ones included, reported
        after the call (or counted exactly before it)."""
        return cast(Recorded, await self.rpc.call("measured", {"group": group, "read_id": read_id, "tokens": tokens},
                                                              key=group, timeout=timeout))

    async def withdraw(self, group: str, rows: Sequence[int], properties: Optional[Properties] = None,
                       read_id: Optional[int] = None, *, timeout: Optional[float] = None) -> Withdrawn:
        """The harness took these events back (a call's `inserted`): it hung up on the call before the answer came, and
        does not send them again. Kept, but in no read and not in `latest`, until the harness sends one again (`insert`
        keeps it)."""
        return cast(Withdrawn, await self.rpc.call("withdraw", {"group": group, "rows": rows, "properties": properties, "read_id": read_id},
                                                               key=group, timeout=timeout))

    async def counted(self, group: str, properties: Optional[Properties] = None, counts: Optional[Any] = None,
                      made: Optional[Any] = None, preamble_counts: Optional[Any] = None, left_out: Optional[Any] = None,
                      *, timeout: Optional[float] = None) -> Counted:
        """Sizes the model's provider counted after the fact (a harness that can ask it), in place of the tokenizer's:
        of the events with these ids (and properties), the made items, the preamble parts; and what the harness left out
        of a read's context before sending it, taken off the read's sent_tokens. What is not a whole number of tokens is
        left out."""
        return cast(Counted, await self.rpc.call("counted", {"group": group, "properties": properties, "counts": counts, "made": made, "preamble_counts": preamble_counts, "left_out": left_out},
                                                            key=group, timeout=timeout))

    async def insert(self, group: str, events: Sequence[Any], properties: Optional[Properties] = None,
                     lane: Optional[str] = None, *, timeout: Optional[float] = None) -> Inserted:
        """Events stored as they are, each its row (null: stored already), the one to respond to (`last`), and the rows
        of those the harness had taken back and sends again (`kept`). `lane` "records": records no read depends on (a
        hook's of what it saw), in a lane of their own beside the session's."""
        return cast(Inserted, await self.rpc.call("insert", {"group": group, "events": events, "properties": properties, "lane": lane},
                                                            key=group, timeout=timeout))

    async def insert_expected(self, group: str, event: Any, expect: Any, properties: Optional[Properties] = None,
                              lane: Optional[str] = None, *, timeout: Optional[float] = None) -> Inserted:
        """One event stored as `insert` stores it, but only while what its caller checked still holds here (`expect`:
        {conversation, history, scope, listed, group}): the conversation -- its identifying properties, as the request's
        and the event's own name them; this history itself (a copy made anew, or its history made again, is another);
        this copy's membership as the history holds it (its scope, and the conversation listed where the caller found it
        listed); and the group its conversation is in (its latest `group` record's; with none, the group asked; null:
        not asked -- its session is gone). Checked once the request runs, after its lane's wait, in the transaction that
        stores it: refused ({expectation: which}), nothing written, where one does not hold, and wherever this history
        cannot check it (the home's data no copy here, or its conversations not told apart yet). A precondition its
        caller asks for: it grants nothing. For an authorized discard, event=null and expect.discard set its durable
        barrier; afterwards only a session_discarded with that receipt id can pass the barrier. The caller obtains
        explicit server deletion evidence before sending that event. With event=null and expect.cancel_discard=true the
        matching barrier is lifted after the server confirms it rejected the discard. `lane` as `insert`'s."""
        return cast(Inserted, await self.rpc.call("insert_expected", {"group": group, "event": event, "expect": expect, "properties": properties, "lane": lane},
                                                                     key=group, timeout=timeout))

    async def locate(self, group: str, event_id: str, properties: Optional[Properties] = None, *,
                     timeout: Optional[float] = None) -> Located:
        """The row of the event `event_id` with these properties."""
        return cast(Located, await self.rpc.call("locate", {"group": group, "event_id": event_id, "properties": properties},
                                                           key=group, timeout=timeout))

    async def latest(self, group: str, n: int, properties: Optional[Properties] = None, types: Optional[Any] = None,
                     counted: Optional[Any] = None, *, timeout: Optional[float] = None) -> Latest:
        """The `n` events last stored with exactly these identifying properties (of `types` alone, when given: the
        harness's conversation, not what its hook records besides), oldest first: where a harness that sends its whole
        history again, and gives its events ids of its own making, picks it up (the claude adaptor's Continuity). With
        `counted`, `n` counts those types alone, and every event of `types` since the oldest of them comes too (the
        harness's own notes); a `counted` that names no type is refused (Invalid: it would count nothing, and read the
        channel's whole history). Read only: no group set up for it."""
        return cast(Latest, await self.rpc.call("latest", {"group": group, "n": n, "properties": properties, "types": types, "counted": counted},
                                                          key=group, timeout=timeout))

    async def init(self, group: str, event_types: Optional[Sequence[Any]] = None, *, timeout: Optional[float] = None
                   ) -> Types:
        """The group set up, these event types added: its event types."""
        return cast(Types, await self.rpc.call("init", {"group": group, "event_types": event_types}, key=group,
                                                       timeout=timeout))

    async def event_types(self, group: str, *, timeout: Optional[float] = None) -> Types:
        """The group's event types."""
        return cast(Types, await self.rpc.call("event_types", {"group": group}, key=group, timeout=timeout))

    async def add_event_type(self, group: str, name: str, properties: Optional[Sequence[Any]] = None, *,
                             timeout: Optional[float] = None) -> TypeAdded:
        """An event type added to the group (one it has: its properties added): its id."""
        return cast(TypeAdded, await self.rpc.call("add_event_type", {"group": group, "name": name, "properties": properties},
                                                                     key=group, timeout=timeout))

    async def open(self, group: str, properties: Optional[Properties] = None, *, timeout: Optional[float] = None
                   ) -> Opened:
        """The group set up ahead of its calls: its policy, pollers and paths."""
        return cast(Opened, await self.rpc.call("open", {"group": group, "properties": properties}, key=group,
                                                        timeout=timeout))

    async def build(self, group: str, properties: Optional[Properties] = None, min_messages: Optional[Any] = None, *,
                    timeout: Optional[float] = None) -> Built:
        """A build a reader asked for (the policy's `request_build`): started in the background, not waited for -- once
        the agent has `min_messages` user messages since its last."""
        return cast(Built, await self.rpc.call("build", {"group": group, "properties": properties, "min_messages": min_messages},
                                                        key=group, timeout=timeout))

    async def gap(self, group: str, properties: Optional[Properties] = None, at: Optional[Any] = None,
                  process: Optional[Any] = None, run: Optional[Any] = None, lost: Optional[Any] = None, *,
                  timeout: Optional[float] = None) -> Gap:
        """A call whose read was cut off -- the service, or the worker answering it, gone under it; the harness's own
        messages sent -- logged in the read log, as its client says once it can."""
        return cast(Gap, await self.rpc.call("gap", {"group": group, "properties": properties, "at": at, "process": process, "run": run, "lost": lost},
                                                    key=group, timeout=timeout))

    async def complete(self, group: str, prompt: str, system: str = "", purpose: str = "complete", effort: str = "",
                       seconds: float = 900, properties: Optional[Properties] = None, job: Optional[str] = None, *,
                       timeout: Optional[float] = None) -> Completed:
        """The context model ([context.model]) asked once, as a policy asks it -- the agent service's history jobs: a
        summary, a skill, a memory -- as a job of the service's own, through the supervisor (its output in the home's
        logs/jobs/context-complete.log), and waited for: its answer. `properties` (an agent's `channel`) and `job` (the
        caller's name for it) are what the call is put to, named on its record in the call log. Stopped, the job with
        it, when its client hangs up or cancels, or once its `seconds` and a minute more are over (`error` "stopped").
        Beside the lanes: a call of minutes holds up no read."""
        return cast(Completed, await self.rpc.call("complete", {"group": group, "prompt": prompt, "system": system, "purpose": purpose, "effort": effort, "seconds": seconds, "properties": properties, "job": job},
                                                               key=group, timeout=timeout))

    async def hung_up(self, group: str, properties: Optional[Properties] = None, *, timeout: Optional[float] = None
                      ) -> Stopped:
        """The harness hung up on the call its session's read is for (its user stopped it: Esc): that read, if one runs
        in the session's lane now, stops waiting for work of its own in the background and answers with what it has --
        the answer still comes, its `inserted` with it. Answered at once, beside the lanes; a read that has not begun is
        not touched (the harness says it again while it waits). A client that hangs up on a read, or cancels it, stops
        it the same way."""
        return cast(Stopped, await self.rpc.call("hung_up", {"group": group, "properties": properties}, key=group,
                                                            timeout=timeout))

    async def follow(self, hub: str = "home", *, timeout: Optional[float] = None) -> aio.AsyncFeed:
        """The context side's change feed (lighthouse/agents/context/feed.py): each change told, after it committed, as
        it comes -- a read logged, its counts, a session claimed (execution's claims tell it:
        lighthouse/agents/execution/runtime/claims.py), the policy's builds, tasks and boundary checks, a context
        source's events, the context model's calls. A change lost (the service starting again) delays an update and
        never makes one wrong. Every follower and every change of a hub go to one worker (the hub is the header's key).
        """
        return await self.rpc.feed("follow", {"hub": hub}, key=hub, timeout=timeout)

    async def changed(self, what: str, group: Optional[str] = None, properties: Optional[Properties] = None,
                      row: Optional[int] = None, at: Optional[float] = None, v: int = 1, hub: str = "home") -> None:
        """One change told to the hub's followers (`follow`): what any process that writes the context side's databases
        says, after it committed -- and execution's claims, a session's holder changed ("open"). Answered by nothing."""
        await self.rpc.tell("changed", {"what": what, "group": group, "properties": properties, "row": row, "at": at, "v": v, "hub": hub},
                                       key=hub)

    async def tasks(self, group: str, agent: Optional[str] = None, agents: Optional[Sequence[str]] = None, *,
                    timeout: Optional[float] = None) -> Tasks:
        """What the policy made of a group's history: the tasks it segmented each agent's history into -- by agent and
        index -- and each agent's latest build of its own, with its user messages since (a join is no build of its own).
        Of `agent` alone, with one; else of `agents` (the group's, as the caller knows them), and with neither of every
        channel kept. None of either for a group with nothing stored."""
        return cast(Tasks, await self.rpc.call("tasks", {"group": group, "agent": agent, "agents": agents}, key=group,
                                                        timeout=timeout))

    async def reads(self, group: str, agent: str, *, timeout: Optional[float] = None) -> Reads:
        """An agent's model calls, as the read log keeps them: each read's sizes -- the context side's count of what it
        sent (`sent_tokens`), the harness's preamble, its count at the call (`recorded_tokens`), the policy's
        (`est_tokens`), the provider's (`real_tokens`) -- and whether it was a rebuild; the agent's tasks, builds and
        boundary checks; every token it was sent, by kind."""
        return cast(Reads, await self.rpc.call("reads", {"group": group, "agent": agent}, key=group, timeout=timeout))

    async def read_items(self, group: str, read_id: int, *, timeout: Optional[float] = None) -> ReadItems:
        """What read `read_id` put in the context, item by item in the order the model got them -- the agent's own
        events, verbatim (RECENT since the cut of the read's build, KEPT before it) and the context manager's own --
        each one's group, name, size (the manager's count) and whole text; and the harness's preamble the call stated.
        """
        return cast(ReadItems, await self.rpc.call("read_items", {"group": group, "read_id": read_id}, key=group,
                                                                 timeout=timeout))


def connect(path: str, **options: Any) -> Client:
    """A Client of the context server at `path`, connected (client.py's options)."""
    return Client(rpc.connect(path, interface=INTERFACE, version=VERSION, errors=ERRORS, **options))


def aconnect(path: str, **options: Any) -> AsyncClient:
    """An AsyncClient of the context server at `path`, connected on its first call (aio.py's options)."""
    return AsyncClient(aio.AsyncClient(path, interface=INTERFACE, version=VERSION, errors=ERRORS, **options))
