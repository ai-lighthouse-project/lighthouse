"""The agent side's life in the platform's process, and what the Server's home read and streams still take of it
whole (DESIGN.md, "Transitional calls"): all transitional, gone once the agent layer has its own process (stage 7) and
pages are sent patches (stage 6). Each answers what JSON holds: nothing live -- the hub, a lock -- crosses.

    rings(since)             the changes rung on the agent layer's hub after a version, then each as it comes: what the
                             application's own hub, which its streams and apps wait on, is rung with (rings.py)
    start_watching()         ag followed: its notifications, the fallback check, an older group's tables, `state`
                             (lighthouse/agents/knowledge/state/follow.py: what the home's statuses are read from), the
                             first read -- the parts made and started by the agent service (service/process.py's
                             `start_watching`)
    serve_at(url)            where agents' `lighthouse actors` reach the platform
    listening()              how the home's changes are known, as the platform says when it starts
    shutdown()               everything of the agent side stopped, its feeds ended (service/process.py's `shutdown`)
    home_agents()            every group and its agents, as the home lists them (given the follower and the
                             application's titles of groups: LocalAgentAPI's `_given`), read with no change of groups
                             half made; then names queued for agents' terminals typed where a turn is over
    start_options()          what a new agent can start with: permission modes, terminals, harnesses; (step 35) the
                             group what starts at the list's top gets
    snapshot()               the agents' part of the home as a page shows it without a server
"""

from typing import Any, Callable, Dict, Iterator, Optional

from lighthouse.agents.model import status as status_words
from lighthouse.agents.knowledge import feed

from lighthouse.agents.protocols.agent_api import Ring, Version
from lighthouse.agents.service.handlers.parts import AgentParts


class LifecycleCalls:
    parts: AgentParts
    _given: Callable[[], Any]                               # LocalAgentAPI's

    def rings(self, since: Optional[Version] = None) -> Iterator[Ring]:
        """The agent layer's hub's changes after version `since` (None: from now on), each as it comes, until it shuts
        down (rings.py's `RingsHub.rings`). Over parts with no hub of rings -- the log's calls alone -- none ever."""
        rings = getattr(self.parts.hub, "rings", None)
        return rings(since) if rings is not None else iter(())

    def start_watching(self) -> None:
        """ag followed, where live (service/process.py's `start_watching`: the parts it starts are made there)."""
        from lighthouse.agents.service import process as service
        service.start_watching(self.parts)

    def serve_at(self, url: str) -> None:
        self.parts.runtime.serve_at(url)

    def listening(self) -> str:
        listener, follower = self.parts.listener, getattr(self.parts, "log_follower", None)
        if follower is not None and follower.ok:
            return "the log service's feed and the context side's"
        if listener is not None:
            return "the context side's feed"
        return f"a check of the files every {feed.FALLBACK_SECONDS:g}s"

    def shutdown(self) -> None:
        """Everything of the agent side stopped, its feeds ended (service/process.py's `shutdown`)."""
        from lighthouse.agents.service import process as service
        service.shutdown(self.parts)

    def home_agents(self) -> Dict[str, Any]:
        """Every group and its agents (knowledge's home read), read with no change of groups half made (organization's
        `settled`); then a name held for an agent's terminal typed there, once its turn is over (`_renames_due`)."""
        with self.parts.organization.settled():
            home = self.parts.knowledge.agents(self.parts.sessions, self.parts.known, self._given())
        self._renames_due(home)
        return home

    def _renames_due(self, home: Dict[str, Any]) -> None:
        """Names queued for agents' terminals typed where a turn is over, of the agents the home lists."""
        started = self.parts.sessions
        if started is not None and started.renames:
            started.rename_due(agent["channel"] for group in home["gatherers"] for agent in group["agents"]
                               if agent.get("turn_over") and agent.get("status") not in (status_words.ASKING, status_words.RUNNING))

    def start_options(self) -> Dict[str, Any]:
        """What a new agent can start with: permission modes, whether a terminal can be opened, the harnesses, and the
        one it starts on where it names none (execution's; step 25); and (step 35) the group what starts at the list's
        top gets, [start] group as written ("." one per terminal session)."""
        from lighthouse.agents.knowledge.agents.agents import harness_info
        from lighthouse.agents.model.agent import DEFAULT_HARNESS
        from lighthouse.core import home
        runtime = self.parts.runtime
        runs = runtime.available()
        return {"harness_info": harness_info(), "harness_default": DEFAULT_HARNESS,
                "permission_modes": list(runtime.PERMISSION_MODES), "terminals": runtime.TERMINALS,
                "harnesses": runs, "merged": home.merged(), "start_harness": runtime.start_harness() if runs else "",
                "start_group": runtime.start_group()}

    def snapshot(self) -> Optional[Dict[str, Any]]:
        """The agents' part of a page with no server (knowledge's home.py `snapshot`), of the agents the runtime's
        table has (execution's `stored`)."""
        return self.parts.knowledge.snapshot(self.parts.runtime.stored(), self._given())
