"""What ties a process to an agent the agent layer runs, in its environment: for a program of the application's that
starts a process of its own from inside an agent's shell (`lighthouse restart`), to leave out.

    ACTOR_VAR, PLATFORM_VAR    who the agent is (the id the agent layer started it under) and where the platform that
                                delivers its messages listens: set in every agent's (`lighthouse actors` and `agapps` read them)
    RUN_TOKEN_VAR              its run's token (step 32.2b), which every call made for it carries
    without_agent(environ)      an environment less what ties it to an agent

Standard library only, but for `without_agent`, which asks the runtime.
"""

from typing import Dict, Optional

from lighthouse.agents.model.agent import ACTOR_VAR, PLATFORM_VAR, RUN_TOKEN_VAR


def without_agent(environ: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """`environ` (None: this process's) less what ties it to an agent: its harness's session variables, an API pointed
    at a hook server ag started (as the runtime makes an agent's: sessions.py's `agent_env`, which also names the home
    ag's), and ACTOR_VAR, PLATFORM_VAR and RUN_TOKEN_VAR."""
    from lighthouse.agents.execution.runtime import sessions          # the runtime's: asked here, this module standard library only
    env = sessions.agent_env(environ)
    for name in (ACTOR_VAR, PLATFORM_VAR, RUN_TOKEN_VAR):
        env.pop(name, None)
    return env
