"""The platform's side and its launch contributions, as the agent layer's domain takes them (DESIGN.md, "Step 20c": the
view and api/local map the domain to and from the wire). The application gives and takes AgentAPI's wire types
(protocols/agent_api.py, generated: App, AppInstance, AppAgent, the changes of groups, Contributions, ToolServer); the agent
layer's parts take and give the model's of the same names (model/ports.py) -- mapped here as they cross, in this
process and over the agent layer's socket alike (service/process.py's `build` wraps what it is given).

    ApplicationPort(application)     the application's side (model/ports.py's Application): what it answers made the
                                     domain's, what it is told (a change of groups) the wire's
    ContributionsPort(provider)      the launch contributions' provider (model/ports.py's ContributionsProvider): what it
                                     gives made the domain's, the tool server it is asked of the wire's
"""

from typing import Any, Dict, List, Optional

from lighthouse.agents.protocols import agent_api as wire
from lighthouse.agents.model import ports
from lighthouse.agents.model.plain import plain, typed
from lighthouse.agents.model.agent import GroupId


def _as(kind: Any, value: Any) -> Any:
    """`value` -- the wire's, or already the domain's -- as `kind`."""
    return typed(kind, plain(value))


class ApplicationPort:
    """The application's side, its records the domain's (module doc)."""

    def __init__(self, application: Any):
        self.application = application

    def group_titles(self) -> Dict[str, str]:
        return self.application.group_titles()

    def give_title(self, group: GroupId, title: str) -> None:
        self.application.give_title(group, title)

    def saved(self, group: GroupId) -> Dict[str, str]:
        return self.application.saved(group)

    def save(self, group: GroupId, agent: str) -> None:
        self.application.save(group, agent)

    def unsave(self, group: GroupId, agent: str) -> None:
        self.application.unsave(group, agent)

    def tasks(self, group: GroupId) -> Dict[str, Any]:
        return self.application.tasks(group)

    def marks(self, group: GroupId) -> Dict[str, Dict[str, Any]]:
        return self.application.marks(group)

    def touched(self, group: GroupId) -> List[str]:
        return [str(c) for c in self.application.touched(group) or ()]

    def place(self, asker: str, place: Optional[str], group: Optional[GroupId], *,
              subagent: bool = False) -> Optional[Dict[str, Any]]:
        if subagent:                                  # (named only where it is one: an application of before takes none)
            return self.application.place(asker, place, group, subagent=True)
        return self.application.place(asker, place, group)

    def placed(self, asker: str, agent: str, group: GroupId, then: Any) -> Optional[Dict[str, Any]]:
        return self.application.placed(asker, agent, group, then)

    def app_agents(self) -> Dict[str, Dict[str, Any]]:
        return {agent: dict(app) for agent, app in self.application.app_agents().items()}

    def runs_apps(self) -> bool:
        return self.application.runs_apps()

    def apps(self) -> Dict[str, ports.App]:
        return {name: _as(ports.App, app) for name, app in self.application.apps().items()}

    def app_instances(self, group: GroupId) -> List[ports.AppInstance]:
        return [_as(ports.AppInstance, i) for i in self.application.app_instances(group)]

    def start_app_agent(self, app: str, group: GroupId, cwd: str, harness: str, model: Optional[str],
                        name: Optional[str]) -> ports.AppAgent:
        return _as(ports.AppAgent, self.application.start_app_agent(app, group, cwd, harness, model, name))

    def groups_changed(self, change: ports.GroupChange) -> None:
        self.application.groups_changed(_as(wire.GroupChange, change))

    def agent_discarded(self, group: GroupId, agent: str) -> None:
        self.application.agent_discarded(group, agent)

    def agent_closed(self, group: GroupId, agent: str) -> None:
        self.application.agent_closed(group, agent)

    def routed(self, frm: str, op: str, args: Any) -> Any:
        return self.application.routed(frm, op, args)

    def instances_changed(self) -> None:
        self.application.instances_changed()


class ContributionsPort:
    """The launch contributions' provider, what it gives the domain's (module doc)."""

    def __init__(self, provider: Any):
        self.provider = provider

    def launch(self, session: Dict[str, Any]) -> ports.Contributions:
        return _as(ports.Contributions, self.provider.launch(session))

    def listed(self, session: Dict[str, Any], server: ports.ToolServer) -> Optional[float]:
        return self.provider.listed(session, _as(wire.ToolServer, server))
