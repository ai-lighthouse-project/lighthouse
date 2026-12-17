"""For tests only: the agent side behind the AgentAPI a platform holds -- a LocalAgentAPI, or the one a Loopback
reaches through JSON (lighthouse/agents/protocols/loopback.py). No module of the application reaches it
(tests/test_layers.py): the application has AgentAPI's calls alone. Over the socket the agent side runs in the daemon's
process: a test that reaches it there is skipped.

    local(api)      the LocalAgentAPI
    parts(api)      its parts (parts.py): its sessions, hub, coordination, the agents kept between reads, ...
    version(api)    its hub's count of changes: how far its `rings` have gone
"""

import unittest
from typing import Any

from lighthouse.agents.service.handlers import AgentParts, LocalAgentAPI

IN_THE_DAEMON = ("it reaches the agent side's own objects, which run in the agent layer's daemon, in another process, "
                 "with LIGHTHOUSE_AGENT_API=socket")


def local(api: Any) -> LocalAgentAPI:
    """The LocalAgentAPI behind `api`. Over the socket (lighthouse/agents/service/client.py) there is none in this
    process: the test reaching it is skipped (IN_THE_DAEMON)."""
    from lighthouse.agents.service.client import SocketAgentAPI
    if isinstance(api, SocketAgentAPI):
        raise unittest.SkipTest(IN_THE_DAEMON)
    return api.__dict__.get("_local", api)


def parts(api: Any) -> AgentParts:
    return local(api).parts


def version(api: Any) -> int:
    """Over the socket: the daemon's, asked of it."""
    from lighthouse.agents.service.client import SocketAgentAPI
    if isinstance(api, SocketAgentAPI):
        return api._daemon("version")  # pyright: ignore[reportPrivateUsage] - a test's look inside the client
    return local(api)._version()  # pyright: ignore[reportPrivateUsage] - and inside the agent side
