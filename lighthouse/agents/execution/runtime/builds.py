"""An agent's history built again, asked (AgentAPI's `build`): the context code's `build` -- the group's policy run, its
LLM calls and plugins, the agent named as its channel property -- of the home's context service, where the agent service
ensured one (lighthouse/agents/context/service.py: under the supervisor; its socket named in this process's environment),
else as `ag home build` in a process of its own: an ordinary build, in the policy's background job, adopted at the
agent's next user message -- once it has BUILD_MESSAGES user messages since its last.

    build(group, agent)   what ag says came of it: {started}, {running}, {few}, {failed} or {}; BuildError: no agent
                          named, ag not reached
"""

import json
import os
import subprocess
from typing import Any, Dict

from lighthouse.agents.execution.runtime import sessions
from lighthouse.agents.model.agent import GroupId
from lighthouse.core import home

# (In the runtime since step 20c's phase 6, as jobs.py's context model asked once: the context part imports none of the
# runtime -- step 21's rule -- which reads its settings of the context's settings package.)

#: The user messages an agent needs since its last build before one is made: fewer, and they and their answers stay
#: its running task as they are.
BUILD_MESSAGES = 10


class BuildError(ValueError):
    """A build not asked: why."""


def build(group: GroupId, agent: str) -> Dict[str, Any]:
    if not agent:
        raise BuildError("which actor's history to build")
    path = os.environ.get(home.CONTEXT_ENV)
    if path and path == home.context_socket(home.LIGHTHOUSE):     # (this home's: a test's own home never another's)
        from lighthouse.agents.protocols import context_client
        from lighthouse.utils import rpc
        try:
            client = context_client.connect(path, timeout=60.0, connect_wait=2.0, reconnect=False)
            try:
                return dict(client.build(group=group, properties={"channel": agent}, min_messages=BUILD_MESSAGES))
            finally:
                client.rpc.close()
        except (rpc.Lost, rpc.Mismatch, rpc.Unavailable) as exc:
            raise BuildError(f"could not ask the context service: {exc.message or exc.kind}") from None
        except rpc.Error as exc:                    # (its own answer: no database for the group, ...)
            raise BuildError(exc.message or exc.kind) from None
    try:
        done = subprocess.run([*sessions.home_command(), "build", group, "--properties",
                               json.dumps({"channel": agent}), "--min-messages", str(BUILD_MESSAGES)],
                              env=sessions.agent_env(), capture_output=True,
                              text=True, timeout=60, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError, sessions.SessionError) as exc:
        raise BuildError(f"could not run ag: {exc}") from None
    try:
        return json.loads(done.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        raise BuildError((done.stderr or done.stdout).strip()[-300:] or f"ag home build exited {done.returncode}") from None
