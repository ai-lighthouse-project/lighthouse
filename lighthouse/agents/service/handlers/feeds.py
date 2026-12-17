"""Feeds: `state` and `changes` from the agent layer's `state` (DESIGN.md, "AgentAPI";
lighthouse/agents/knowledge/state/follow.py's Follower): an agent's state, and the agents changed after a version, each
with the version it changed at.

While the platform serves, the follower started with it (service/process.py's `start_watching`: the parts' `follower`)
answers, kept up by the hub's rings -- the one the home's statuses are read from; otherwise one made for this API reads
the log up to now at each call (no snapshot kept: what runs with no platform, its calls of the log alone). `new_events`
and `output` are still to come.
"""

from typing import Any, Dict, Iterator, List, Optional

from lighthouse.agents.execution.harnesses import registry
from lighthouse.agents.protocols.agent_api import AgentNow, Change
from lighthouse.agents.knowledge.feed import group_key
from lighthouse.agents.knowledge.state.follow import Follower

from lighthouse.agents.service.handlers.parts import AgentParts


class FeedsCalls:
    parts: AgentParts

    def state(self, agent: str) -> AgentNow:
        return self.parts.knowledge.state(self._follower(), agent)

    def changes(self, since: Optional[int] = None) -> List[Change]:
        return self.parts.knowledge.changes(self._follower(), since)

    def live_replies(self, agent: str, group: str) -> Iterator[Dict[str, Any]]:
        """Follow an agent's transient reply text."""
        hub = self.parts.hub
        return hub.live_replies.follow(group_key(group), agent) if hub is not None else iter(())

    def _follower(self) -> Follower:
        """The follower: the platform's, else this API's own (the view catches it up)."""
        follower = self.parts.follower
        if follower is None:
            follower = self.__dict__.setdefault("_own_follower", Follower(keep=False, info=registry.info))
        return follower
