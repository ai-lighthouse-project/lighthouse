"""The contract between the context manager and a policy.

The manager (lighthouse/agents/context/manager.py) owns the group's database: it creates
it, records events and their types, asks the group's context sources, and logs every
read. A POLICY decides what the context is. It imports this package and nothing of the
manager: everything it works with is given to it --

    at construction      whichever of format, llm, options, tokenizer and jobs
                         its constructor names (the home offers those five)
    on each call         the group's store (`GathererStore`, store.py): the
                         shared tables' operations, and a sqlite3 connection's
                         methods for the policy's own tables
    set by the manager   `tokenizer`, when not given, and `gatherers`, which opens
                         a group's store outside a read

A policy learns about events from their TYPES, by id. It defines the types
it expects (`Policy.event_types`, its contract with the adaptors and context
sources: the standard ones are event_types.py's EVENT_TYPES), groups the
names it works from, and resolves them to the group's type ids with
`TypeIds`; it loads rows by those ids (`store.rows(type_ids=...)`)
and reads an event's text with `event_text` (the caller's text, else the
payload as JSON). It never
writes `events` or the read log. Whatever else it needs to keep lives in
tables it creates in `init` and operates on in its own module.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, FrozenSet, List, Optional, Tuple

import sys
from .event import EventType


#: Why a build is asked for (`Policy.request_build`): the harness compacted its own history; or a reader, from
#: outside any call, wants the analysis brought up to date.
COMPACTION, READER = "compaction", "reader"


@dataclass(frozen=True)
class Read:
    """One read call: which group, the read's properties, and the event it
    responds to.

    Attributes:
        gatherer_id: the group, as the caller named it (the name kept: the contract's).
        properties: the read's properties, by name (event.py): which events
            it is for, in the policy's own terms (e.g. its `channel`). A
            property it does not give is unset.
        row_id: the event this read responds to -- the row id `insert`
            returned for it; normally the last event before the model call.
        limit: the harness's own limit for this call, in its provider's tokens -- where it
            compacts by itself, or where its model's window ends -- or None when it states none.
        fixed_tokens: the size of what the harness sends besides its messages with this call (its
            system prompt, its tools: its preamble), counted as the events are; 0 when it states none.
            The model gets it with every context, so the context's limits count it too.
        stopped: whether the harness has given up on the call by now -- its user stopped it (Esc)
            while the read was under way, so nothing will be sent. A read that waits for work of
            its own in the background (a build) asks it as often as it likes, and once it is True
            stops waiting and returns what it has. Always False when the harness says nothing.
    """
    gatherer_id: str
    properties: Dict[str, Any]
    row_id: int
    limit: Optional[int] = None
    fixed_tokens: int = 0
    stopped: Callable[[], bool] = field(default=lambda: False, compare=False, repr=False)


@dataclass
class Context:
    """What a policy returns for a read.

    Attributes:
        items: the payloads to send, in order.
        refs: where each item came from, one `Ref` (store.py) per item
            (a stored row, or a made item), in the same order; what the
            manager logs in `_read_items`.
        basis: what the context was built from, in the policy's own terms
            (e.g. a build id), or None; logged in `_reads.basis`.
        tokens: the context's size by the policy's own count, or None;
            logged in `_reads.est_tokens`, beside the size the provider
            reports for it later (`real_tokens`).
        budget: the size the policy keeps the context under, counted as
            `tokens` is and compared with `real_tokens` too, or None: a
            harness that can count the context exactly before sending it
            checks it against this.
    """
    items: list = field(default_factory=list)
    refs: list = field(default_factory=list)
    basis: Optional[str] = None
    tokens: Optional[int] = None
    budget: Optional[int] = None


class TypeIds:
    """A group's event types, resolved for a policy: which id each name has.
    Loaded from the store's `event_types` (`TypeIds.load(store)`); one small
    query, done at each entry point, so a type added while the group runs
    is seen by the next read or build."""

    def __init__(self, types: List[EventType]):
        self.types = list(types)
        self.by_id: Dict[int, EventType] = {t.id: t for t in types}
        self.by_name: Dict[str, int] = {t.name: t.id for t in types}

    @classmethod
    def load(cls, store) -> "TypeIds":
        return cls(store.event_types())

    def of(self, *names: str) -> FrozenSet[int]:
        """The ids of the types named; a name the group does not have has
        none."""
        return frozenset(self.by_name[n] for n in names if n in self.by_name)

    def name(self, type_id: int) -> Optional[str]:
        t = self.by_id.get(type_id)
        return t.name if t else None


class Policy(ABC):
    r"""One way of building an agent's context from the group's database.

    A policy imports nothing of the rest of Lighthouse but this interface (and, if it likes, the
    policies' toolkit): everything it works with is handed to it.

    **Construction.** The constructor takes whichever of these keyword arguments it names
    (or all of them, with `**kwargs`):

    | argument | what it is |
    |---|---|
    | `format` | Makes the policy's own messages: `format.make_section(text, name)` returns an `ag` message, `{"type": "ag", "name", "text"}`, which each harness shows its own way. |
    | `llm` | The LLM client set in `[context.model]`; its model is `llm.model`. |
    | `options` | A dict: the catalog entry's `options`, then the group's `[options]`. |
    | `tokenizer` | Counts tokens: `tokenizer.count(text)`. Also set as `self.tokenizer` when not taken. |
    | `jobs` | Starts background work: `jobs.start(group, properties, "build", job_id)` calls `policy.build(group, properties, job_id)` in a worker process, with the same policy built from the home. The job opens the group's store with `self.gatherers.open(group)` (the manager sets `gatherers`). A job that raises is logged; whatever its failure should leave behind (a claim released, a result recorded), the job records itself before raising. |

    **Reading.** `read(store, read)` is called before every model call. `read.properties` holds
    the call's `channel` and `cwd`, and `read.row_id` the event it responds to (normally the
    last one the harness sent). It returns a `Context`: the items to send, in order (stored
    payloads, and `ag` messages), with a `Ref` for each saying where it came from, for the read
    log. The `store` is the group's database (`GathererStore`, in store.py), and answers the
    SQLite connection's own methods (`execute`, `commit`) for tables the policy creates in `init`.

    **What every agent is told.** A context carries what the agent layer tells every agent of the
    other agents -- the other actors of its group and `lighthouse actors`, coordinator agents, what to
    do when its work conflicts with another's (actor_guide.py's `ACTOR_GUIDE`, the same text for
    every agent). The built-in policy has it at the end of its own guide, the first item after the
    harness's own set-up; a policy of one's own puts it where it likes, as an `ag` message kept as
    a made item named `GUIDE` (what the History view shows as the guide). Left out, the agent
    knows nothing of the others.

    **A sketch.** A policy that sends the guide, the channel's whole conversation and, before the
    latest request, the user's latest requests to other agents in the same group:

    ```python
    # ~/.lighthouse/plugins/other_requests.py
    from lighthouse.agents.context.interface import Context, Policy, Ref, TypeIds, event_text
    from lighthouse.agents.context.interface.actor_guide import ACTOR_GUIDE, GUIDE
    from lighthouse.agents.context.interface.event_types import EVENT_TYPES

    CONVERSATION = ("user_message", "agent_message", "tool_call", "tool_output", "context", "agent_reasoning")


    class OtherRequests(Policy):
        name = "other_requests"
        event_types = EVENT_TYPES            # the standard types: what the adaptors and context sources emit

        def __init__(self, format, options=None):
            self.format = format
            self.show = int((options or {}).get("show", 5))

        def read(self, store, read):
            channel = read.properties.get("channel")
            types = TypeIds.load(store)
            mine = store.rows(type_ids=types.of(*CONVERSATION), match={"channel": channel})
            items = [r.payload for r in mine]
            refs = [Ref(row_id=r.row_id) for r in mine]

            requests = types.of("user_message")
            latest = max((i for i, r in enumerate(mine) if r.type.id in requests), default=None)
            others = store.rows(type_ids=requests, differ={"channel": channel})[-self.show:]
            if others and latest is not None:
                text = "Meanwhile, the user asked other agents:\n" + "\n".join(f"- {event_text(r)}" for r in others)
                note = self.format.make_section(text, "other_requests")
                made = store.make_item(note, self.tokenizer, properties={"channel": channel}, name="other_requests")
                items.insert(latest, note)                       # just before the latest request
                refs.insert(latest, Ref(made_id=made))
            guide = self.format.make_section(ACTOR_GUIDE, GUIDE)     # what every agent is told of the others
            items.insert(0, guide)
            made = store.make_item(guide, self.tokenizer, properties={"channel": channel}, name=GUIDE)
            refs.insert(0, Ref(made_id=made))
            return Context(items, refs)
    ```

    Registered in config.toml, and used by a group:

    ```toml
    [context.policies.other_requests]
    file = "other_requests.py"
    class = "OtherRequests"
    options = { show = 3 }
    ```

    ```sh
    lighthouse --group team --policy other_requests codex
    ```

    **Keep in mind.**

    - Return payloads exactly as stored: the adaptor turns them back into the harness's
      messages. Keep a tool call with its output, since most model APIs reject one without the
      other.
    - A policy accepts only the event types it declares. To take a new kind of event (say, test
      results), add its type to `event_types` and have a context source output it; no other policy
      is affected.
    - `read` runs before every model call, so keep it fast. Put LLM calls and other slow work in
      a background job (`jobs.start`), and use its result on a later read. A policy that builds in
      the background this way can also be asked to build now (`request_build`).
    - The policies' building blocks are in `lighthouse/agents/context/policies/toolkit/`: grouping events into turns
      and tasks, segmentation, summarization, the new-task check, ranking, and rendering to a
      token budget. A new policy can compose them.

    A working policy: `ProactiveContextManager`, in `lighthouse/agents/context/policies/proactive_context_manager/`.
    """

    #: What the registry and the read log call it.
    name: str = ""

    #: The event types this policy expects to be inserted: its side of the
    #: contract. Name and properties. Registered, in this order, when a group's
    #: database is first opened, before any the caller adds (the standard ones:
    #: event_types.py's EVENT_TYPES).
    event_types: Tuple[EventType, ...] = ()

    #: The records of the agent layer's this policy reads besides (by their names in its catalog,
    #: lighthouse.agents.context.interface.event_types: GROUP, ROLE, ...): what it relies on the agent layer to write. Its
    #: declaration only -- none is registered for it. Default: none.
    reads: Tuple[str, ...] = ()

    #: What the manager gives it, when its constructor was not given them:
    #: the tokenizer events are counted with, and `Gatherers` (store.py), which
    #: opens a group's store for work outside a read. Set by the manager.
    tokenizer = None
    gatherers = None
    #: `Jobs` (store.py), which starts background work; None = none is started.
    jobs = None

    def log(self, line: str) -> None:
        """A line for whoever runs it (the context server's log, a background
        worker's): stderr."""
        print(f"[policy {self.name}] {line}", file=sys.stderr, flush=True)

    def init(self, store) -> None:
        """Create whatever the policy keeps in the group's database beyond
        the shared tables. Idempotent; the manager calls it whenever it
        first opens a group's database in a process. Default: nothing."""

    @abstractmethod
    def read(self, store, read: Read) -> Context:
        """The context to send in response to `read`, from the group's
        database. May write made items and the policy's own tables, and may
        start or wait for background work. Never records the read: the
        manager does that with what is returned.

        Args:
            store: the group's `GathererStore` (store.py).
            read: the read call: group, properties, and the event responded to.
        """

    def request_build(self, store, read: Read, why: str, *, wait: bool = False, min_messages: int = 0) -> dict:
        """Build now, asked from outside a read: the harness compacted its history, or a reader wants the analysis
        brought up to date. `why` says which:

        - COMPACTION: the harness compacted its own history; what it sends next starts from a summary.
        - READER: someone reading the group from outside any call (the platform's History view) wants the
          policy's analysis brought up to date, once `read.properties` names at least `min_messages` user
          messages it has not analysed.

        What a build is, and what each `why` means for it, is the policy's. With `wait`, return once the build
        settles, or the harness gives up on the call (`read.stopped`). Returns what came of it, in the policy's
        words; its "status", when waited for. Default: nothing, for a policy that does not build -- {}."""
        return {}

    def bulk_loaded(self, store, gatherer_id: str, properties: Dict[str, Any]) -> Any:
        """Called after the manager stored a whole recorded history at once
        (`Manager.bulk_load`). A policy that can prepare its context from it
        in one go does so here; what it returns is what `bulk_load` returns.
        Default: nothing."""
        return None
