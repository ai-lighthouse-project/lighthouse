"""The Lighthouse instances of the server, as the platform asks of them (DESIGN.md, step 43, I5b): which this instance is,
which the first, each up or not (`lighthouse_instances`: runtime's instances.py `now`), and what it asks of another
instance's platform, sent through the server's router (`route`: the agent service's router link; answered there by its
platform's call back `routed`)."""

from typing import Any, Callable

from lighthouse.agents.protocols.agent_api import LighthouseInstances, Version
from lighthouse.agents.service.handlers.parts import AgentParts


class InstancesCalls:
    parts: AgentParts
    _version: Callable[[], Version]

    def lighthouse_instances(self) -> LighthouseInstances:
        """(module doc) The instances of this home's server."""
        from lighthouse.agents.execution.runtime import instances
        from lighthouse.core import home as homes
        return instances.now(homes.HOME)            # type: ignore[return-value]

    def route(self, to: str, op: str, args: Any = {}, wait: float = 60.0) -> Any:  # noqa: B006 - read, never changed
        """(module doc) `op` of the instance `to`'s platform, through the server's router."""
        from lighthouse.agents.execution.runtime import instances
        return instances.route(to, op, dict(args or {}), wait)
