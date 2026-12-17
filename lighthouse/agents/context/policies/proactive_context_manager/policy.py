"""The proactive context manager: earlier history as sections built in the
background, aware of what happens outside the conversation and of the
requests the user makes to the session's other channels.

Every context opens, after the harness's own set-up, with the GROUP GUIDE (prompts.py's GROUP_GUIDE, the config's
`gatherer_guide`, `read/sections.guide`): what the policy adds to the context -- the sections, the parallel requests,
notices, stream messages, left-out notes -- then what every agent is told of the other agents (the interface's
ACTOR_GUIDE, which every policy gives), and where the full history is. On every read, with or without a build;
one made item, the same while its text is.

Its entry points, each a method of the class below, and who calls each when:

| entry point | called by | when | done by |
|---|---|---|---|
| `init(store)` | the manager | it first opens a group's database in a process | tables.py's `create` |
| `read(store, read)` | the manager: every model call's read (and, read only, a side call's: `context_only`, its `jobs` None) | before every model call | read/assembly.py's `read_context` |
| `request_build(store, read, why, ...)` | the manager: `compacted` (COMPACTION, waited for), `requested` (READER: the History view) | the harness compacted its own history; a reader wants the analysis brought up to date | build/jobs.py's `start_requested_build` |
| `bulk_loaded(store, gatherer_id, properties)` | `Manager.bulk_load` | a whole recorded history stored at once | a build of it, now (build/builds.py's `build_job`) |
| `build(gatherer_id, properties, build_id)` | the background worker, by its name (`jobs.start(..., "build", ...)`) | a build a read, a check or a request claimed | build/builds.py's `build_job` |
| `check(gatherer_id, properties, row_id)` | the background worker, by its name (`jobs.start(..., "check", ...)`) | a user message a read asks about: does it start a new task? | build/builds.py's `check_job` |

The parts are classes this one is made of (mixins), each a module of the package; their methods run on the policy and
share what it holds, which nothing else touches:

| attribute | what it is | set by |
|---|---|---|
| `config` | the ProactiveContextManagerConfig in force: the group's, or for one read or build the one a harness's limit makes (`use_limit`, limits.py) | the constructor; `use_limit` while a read or a build runs |
| `max_given` | the group set max_context_tokens: no harness's limit wins | the constructor |
| `drift` | how far the provider counted over the policy on the channel's last call (limits.py) | each read and each build |
| `format`, `llm`, `tokenizer`, `jobs` | what the home gives it (`jobs` None: no background work) | the constructor (the manager sets `tokenizer` when not given) |
| `gatherers` | opens a group's store outside a read (the interface's `Gatherers`) | the manager |
| `type_groups` | how it groups the event types (the config's) | -- |
| `last_tokens` | the last read's own size, as its Context's `tokens` | each read |

A policy object is made for each request the server answers, and for each job the worker runs: no other thread
reads its config meanwhile.

The package:

    policy.py       this: the entry points
    config.py       ProactiveContextManagerConfig: what can be tuned, and the config from options
    prompts.py      every text the agent reads (what every agent is told of the others besides: the interface's)
    tables.py       its tables (tasks, cleaned_messages, _builds, _boundaries) and their operations
    limits.py       counting tokens as the provider does, and the harness's own limit
    events.py       the event types it registers: the standard ones (the interface's), and the outside types' builders
    read/           one read: assembly.py, adoption.py, left_out.py, sections.py, visibility.py, parallel.py,
                    external_events.py, messages.py
    build/          what it builds in the background: builds.py (what, and when), jobs.py (running them)
"""

from typing import Any, Dict, Optional

from lighthouse.agents.context.interface import LLM, Format, Tokenizer
from lighthouse.agents.context.interface.event_types import DELIVERED, EVENT_TYPES, GROUP, ROLE
from lighthouse.agents.context.interface.policy import Context, Policy, Read
from lighthouse.agents.context.policies.toolkit.properties import channel_of
from lighthouse.agents.context.policies.toolkit.type_groups import TypeGroups
from . import tables
from .config import ProactiveContextManagerConfig
from .read.assembly import Assembly


class ProactiveContextManager(Assembly, Policy):
    """The policy: its parts' methods (read/assembly.py's `Assembly` takes in every other part), then `Policy`'s
    defaults for whatever no part defines (hence `Policy` last). Its entry points are listed here, each handing over
    to the part that does it (the module's table)."""

    name = "proactive_context_manager"
    event_types = EVENT_TYPES           # the standard types (the interface's event_types), their order their ids
    reads = (GROUP, ROLE, DELIVERED)    # the agent layer's records of each agent's group and role, and of the messages
    #                                     it delivered from other agents (read/visibility.py)

    def __init__(self, format: Format, llm: LLM, config: Optional[ProactiveContextManagerConfig] = None,
                 tokenizer: Optional[Tokenizer] = None, jobs=None, options: Optional[dict] = None):
        self.tokenizer = tokenizer                  # None: the manager's
        self.jobs = jobs                            # Jobs (lighthouse.agents.context.interface.store); None: no background work
        self.format = format
        self.llm = llm
        self.config = config or ProactiveContextManagerConfig.from_options(options, llm)
        # a max_context_tokens of the group's own (or a whole config) wins over a harness's limit
        self.max_given = config is not None or "max_context_tokens" in (options or {})
        self._limited: Dict[int, ProactiveContextManagerConfig] = {}
        self.drift = 1.0                            # get_provider_count's, set for each read and each build

    @property
    def type_groups(self) -> TypeGroups:
        return self.config.type_groups

    # ---- the entry points (the module's table)

    def init(self, conn) -> None:
        """`tasks`, `cleaned_messages`, `_builds` and `_boundaries` (tables.py), if absent."""
        tables.create(conn)

    def read(self, conn, read: Read) -> Context:
        """The context for the channel's next model call (read/assembly.py's `read_context`)."""
        return self.read_context(conn, read)

    def request_build(self, conn, read: Read, why: str, *, wait: bool = False, min_messages: int = 0) -> dict:
        """A build asked for from outside a read: COMPACTION or READER (build/jobs.py's `start_requested_build`)."""
        return self.start_requested_build(conn, read, why, wait=wait, min_messages=min_messages)

    def bulk_loaded(self, conn, gatherer_id: str, properties) -> Any:
        """A whole recorded history, stored at once: built now, in this process (`build_job`, on a new build)."""
        return self.build_job(gatherer_id, properties, tables.create_build(conn, channel_of(properties)))

    def build(self, gatherer_id: str, properties, build_id: int) -> Optional[dict]:
        """The worker's job `build`: the claimed build `build_id` (build/builds.py's `build_job`)."""
        return self.build_job(gatherer_id, properties, build_id)

    def check(self, gatherer_id: str, properties, row_id: int) -> bool:
        """The worker's job `check`: does the user message `row_id` start a new task (build/builds.py's
        `check_job`)?"""
        return self.check_job(gatherer_id, properties, row_id)
