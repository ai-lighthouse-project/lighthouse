"""What the agent service holds of the agent layer's parts, handed to LocalAgentAPI (DESIGN.md, "Step 22: the agent
layer by its parts"; "As built (22.4a)"): the handlers reach each part through these -- execution, organization and
knowledge by their interfaces (protocols/execution.py, organization.py, knowledge.py), the objects the service made of
them as it wired them (the hub, the state follower, the agents kept between reads, ...) as themselves. None of those is
made here but the parts' interfaces, which are the same for every agent side (`runtime`, `organization`,
`knowledge`)."""

import threading
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Callable, Optional, cast

from lighthouse.agents.knowledge.part import KNOWN
from lighthouse.agents.model.ask import Asked
from lighthouse.agents.model.ports import Application, NoApplication
from lighthouse.agents.organization.part import ORGANIZED
from lighthouse.agents.protocols.execution import Execution, Runtime
from lighthouse.agents.protocols.knowledge import Knowledge
from lighthouse.agents.protocols.organization import Organization
from lighthouse.agents.execution.runtime.part import RUNTIME

if TYPE_CHECKING:
    from lighthouse.agents.service.actors import Coordination
    from lighthouse.agents.knowledge.state.follow import Follower
    from lighthouse.agents.knowledge.feed import ContextFollower, Fallback, LogFollower
    from lighthouse.agents.knowledge.agents.home import Given, Kept


@dataclass
class AgentParts:
    sessions: Optional[Execution]                   # the agents run here: execution's (the runtime's registry,
    #                                                 runtime/registry.py's Sessions); None: the agent layer alone (its
    #                                                 log), whose calls of agents fail
    hub: Any                                        # the view's feed (knowledge/feed.py's Hub); None: as `sessions`
    coordination: Optional["Coordination"] = None   # coordination (service/actors.py)
    known: Optional["Kept"] = None                  # the home's agents kept between reads (knowledge/agents/home.py)
    calls: Any = None                               # the Server's call log (`_Calls`)
    dialog: Optional[Callable[[str], Optional[Asked]]] = None   # what a session's terminal asks now; None: agents.py's
    live_updates: bool = False                      # following ag's notifications (a served platform)
    listener: Optional["ContextFollower"] = None    # the context side's feed followed, once watching (lifecycle.py)
    log_follower: Optional["LogFollower"] = None    # the log service's feed followed, once watching (lifecycle.py)
    fallback: Optional["Fallback"] = None           # the files compared, once watching
    follower: Optional["Follower"] = None           # the reducer's follower, once watching: what each
    #                                                 read of the home takes its agents' states from
    session_sync_stop: Optional[threading.Event] = None
    registration_pending: Optional[threading.Event] = None
    local_records: Any = None           # a copy's own local sessions' records (execution/runtime/local_records.py)
    keeps_actions: bool = False                     # the reader's actions kept in the gatherers while this serves
    keeps_index: bool = False                       # the home's index kept in agent.db while this serves (home_index.py)
    #: the application's side (model/ports.py's Application), handed in by `build`: what coordination and groups read of
    #: the application's records and tell it of changes of groups; none given, the agent layer alone. The
    #: application's own answers and takes the wire's types: kept as ports.py's ApplicationPort, the domain's
    application: Application = field(default_factory=NoApplication)
    #: the parts' interfaces: what execution knows of no one agent (runtime/part.py), organization's operations
    #: (organization/part.py) and knowledge's reads (knowledge/part.py)
    # Recent sessions this service created before scoped history could read their placement.
    _new_sessions: dict[str, str] = field(default_factory=lambda: {}, init=False, repr=False)
    _new_sessions_lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)

    def remember_creation(self, agent: str, group: str) -> None:
        with self._new_sessions_lock:
            self._new_sessions[agent] = group
            if len(self._new_sessions) > 256:
                self._new_sessions.pop(next(iter(self._new_sessions)))

    def created_here(self, agent: str, group: str) -> bool:
        with self._new_sessions_lock:
            return self._new_sessions.get(agent) == group

    def forget_creation(self, agent: str) -> None:
        with self._new_sessions_lock:
            self._new_sessions.pop(agent, None)
    runtime: Runtime = RUNTIME
    organization: Organization = ORGANIZED
    knowledge: Knowledge = KNOWN

    def given(self) -> "Given":
        """What a read of the home is given of the other parts now (knowledge/agents/home.py's Given): the state
        follower, once watching; the application's titles of groups; and each coordinator agent's name after its scope
        (organization's `scope_names`); (step 43, I3) where other instances' agents run, and whether those are up."""
        from lighthouse.agents.execution.runtime import instances, session_sync
        from lighthouse.agents.knowledge.agents.home import Given
        from lighthouse.core import home
        return Given(follower=self.follower, titles=self.application.group_titles,
                     coordinator_names=self.organization.scope_names, places=instances.places, places_for=instances.places,
                     not_kept=lambda: session_sync.not_kept(home.HOME))

    @property
    def execution(self) -> Execution:
        """`sessions`, typed: the agents run here. The agent layer alone has none, and a call of agents fails as it
        always did (None has no such attribute)."""
        return cast(Execution, self.sessions)

    def __post_init__(self) -> None:
        from lighthouse.agents.service.handlers.ports import ApplicationPort
        if not isinstance(self.application, (ApplicationPort, NoApplication)):
            self.application = ApplicationPort(self.application)
