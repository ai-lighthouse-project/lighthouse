"""AgentAPI's handlers (DESIGN.md, "Step 22: the agent layer by its parts": the agent service's, by area; api/local/
until step 22.4a): each call answered of the parts the agent service holds -- execution, organization and knowledge
through their interfaces (parts.py's AgentParts: protocols/execution.py, organization.py, knowledge.py), and what the
service made of them as it wired them (the hub, the state follower, coordination). The agent service serves them
(process.py's `_call`); in this process, a test's platform or a host made alone.

    LocalAgentAPI(parts)    parts: what the agent side holds (parts.py)
    build(...)              the agent side in this process, made and wired (service/process.py's `build`)
    alone()                 one over none of a server's parts: the log's reads alone

One module per area of AgentAPI, each a class LocalAgentAPI is made of, so areas move onto it side by side (DESIGN.md,
stage 2). A command answers the hub's version once it is done: the change it made has been rung by then, so the
`changes` feed has it at that version or before.
"""

from typing import Optional

from lighthouse.agents.model.ports import Application, ContributionsProvider

from lighthouse.agents.service.handlers.actors import ActorsCalls
from lighthouse.agents.service.handlers.agents import AgentsCalls
from lighthouse.agents.service.handlers.app_events import AppEventsCalls
from lighthouse.agents.service.handlers.events import EventsCalls
from lighthouse.agents.service.handlers.feeds import FeedsCalls
from lighthouse.agents.service.handlers.history import HistoryCalls
from lighthouse.agents.service.handlers.instances import InstancesCalls
from lighthouse.agents.service.handlers.lifecycle import LifecycleCalls
from lighthouse.agents.service.handlers.organization import OrganizationCalls
from lighthouse.agents.service.handlers.parts import AgentParts
from lighthouse.agents.service.handlers.settings import SettingsCalls
from lighthouse.agents.service.handlers.subagents import SubagentCalls
from lighthouse.agents.service.handlers.watching import WatchingCalls
from lighthouse.agents.service.handlers.terminal import TerminalCalls


class LocalAgentAPI(AgentsCalls, ActorsCalls, SubagentCalls, WatchingCalls, TerminalCalls, OrganizationCalls,
                    HistoryCalls, EventsCalls, AppEventsCalls, SettingsCalls, FeedsCalls, LifecycleCalls,
                    InstancesCalls):
    """AgentAPI over today's code (module doc)."""

    def __init__(self, parts: AgentParts):
        self.parts = parts

    def _given(self):
        """What a read of the home is given of the other parts now (parts.py's `given`)."""
        return self.parts.given()

    def _version(self) -> int:
        """The version the `changes` feed is at: the hub's count of changes rung (0 over parts with no hub: what runs
        without the platform's server, its calls of the log alone)."""
        return self.parts.hub.version if self.parts.hub is not None else 0


def build(live_updates: bool, contributions: Optional[ContributionsProvider] = None,
          application: Optional[Application] = None) -> "LocalAgentAPI":
    """The agent side in this process, made and wired by the agent service (lighthouse/agents/service/process.py's `build`:
    the one place its parts are made): `contributions`, what it gives each agent at launch (contributions.py);
    `application`, its side, which coordination reads and tells of changes of groups (application.py)."""
    from lighthouse.agents.service import process as service
    return service.build(live_updates, contributions, application)


def alone() -> "LocalAgentAPI":
    """AgentAPI over none of a server's parts: what reads agents with no server -- a page written with its data in it
    (`lighthouse --out`), an app host made alone -- by the calls of the log alone."""
    return LocalAgentAPI(AgentParts(sessions=None, hub=None))


__all__ = ["AgentParts", "LocalAgentAPI", "alone", "build"]
