"""Apps' events: app_events (DESIGN.md, "AgentAPI"): the reads the apps' host made of a group's database (store.py's
`gatherer`), each event as it is stored -- its `at` as ag keeps it (an ISO time), as the apps read it. Their writes are
the platform's own, to the log service (application_layer/server/events_log.py: AgentAPI's `insert` gone, step 19),
as are the home's paths it asked here (`has_log`, `merged`: core's home.py `log_db`).

The apps' other transitional calls (DESIGN.md, "Transitional calls"), what the application layer's apps read and do of
agents until the stage that removes them:

    runs_under(group)             the group ag runs a group's writes under (stage 3)
    has_calls(agent, group=)      whether the agent has made a model call (stage 4)
    group_names()                 the home's groups (stage 3)
    writers(directories, since)   the agents that changed files under the directories since then (stage 6)
"""

from typing import Any, Callable, Dict, List, Optional, Sequence

from lighthouse.agents.protocols.agent_api import AgentId, AppEvent, Version
from lighthouse.agents.model.agent import GroupId

from lighthouse.agents.service.handlers.parts import AgentParts



class AppEventsCalls:
    parts: AgentParts
    _version: Callable[[], Version]

    # -- AgentAPI ------------------------------------------------------------------------------------------------------

    def app_events(self, group: GroupId, types: Sequence[str], *, after: int = 0, agent: Optional[AgentId] = None,
                   agents: Optional[Sequence[AgentId]] = None, properties: Optional[Dict[str, str]] = None,
                   limit: Optional[int] = None) -> List[AppEvent]:
        """The group's events of `types`, each with every property ag keeps beside it (the view's
        events.app_events)."""
        return self.parts.knowledge.app_events(group, types, after=after, agent=agent, agents=agents,
                                               properties=properties, limit=limit)

    # -- transitional (module doc) -------------------------------------------------------------------------------------

    def runs_under(self, group: GroupId) -> str:
        """The group ag runs a write of `group`'s under (the view's agents.runs_under)."""
        return self.parts.organization.runs_under(group)

    def has_calls(self, agent: AgentId, *, group: GroupId) -> bool:
        """Whether the agent has made a model call (the view's agents.has_calls)."""
        return self.parts.runtime.has_calls(group, agent)

    def group_names(self) -> List[str]:
        """The home's groups, by name (the view's agents.group_names)."""
        return self.parts.organization.group_names()

    def writers(self, directories: Sequence[str], since: float) -> Dict[str, List[Dict[str, Any]]]:
        """The agents that changed a file under any of the directories since `since` (seconds), by the file's path from
        its directory: [{gatherer, channel, at, how}], each agent's latest change, the latest first (files.py's
        `writers`)."""
        return self.parts.knowledge.writers(list(directories), since)

