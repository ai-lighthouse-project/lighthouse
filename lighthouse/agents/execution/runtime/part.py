"""The runtime as the agent service holds it (DESIGN.md, "As built (22.4a)"): protocols/execution.py's Runtime -- what
execution knows of no one agent, and does for the other parts -- over the runtime's modules: each of its calls (and HARNESSES, PERMISSION_MODES, TERMINALS) the name of a runtime module
its table names (CALLS), looked up as it is asked for -- called just as the module's own (a test that patches one
patches it here too); `tell_name` this module's own. The agents it runs are the registry's (registry.py's Sessions:
protocols/execution.py's Execution). tests/test_agent_parts.py holds the table to the Protocol.

    RUNTIME    the one the agent service is handed (service/process.py's `build`)
    tell_name(harness, channel, name, cwd)   the name given in the harness's own store
"""

import sys
from types import ModuleType
from typing import Any, Dict, Optional, Tuple, cast

from lighthouse.agents.execution import harnesses
from lighthouse.agents.model.agent import HarnessName
from lighthouse.agents.protocols.execution import Runtime
from lighthouse.agents.execution.runtime import actions, agents, builds, config, jobs, launch, saves, session_sync, sessions


def tell_name(harness: Optional[HarnessName], channel: str, name: str, cwd: Optional[str] = None) -> str:
    """The name given in the harness's own store (harness_kit's `rename`): Claude Code's record of the session, codex's
    state -- where its list of sessions to resume, and its next run, read it -> what was done, in a few words. Raises
    harnesses.RenameError where it was not (no rules for the harness, its record not found, it refused the name).
    (Organization's names.py `in_store` until step 22.4a: `name` as names.py keeps it.)"""
    h = harnesses.get(harness)
    if h is None:
        raise harnesses.RenameError(f"renaming isn't supported for {harness or 'this harness'}")
    return h.rename(channel, name, env=sessions.agent_env(), cwd=cwd)     # its own record, where it keeps one


class Runtimes:
    """protocols/execution.py's Runtime (module doc)."""

    CALLS: Dict[str, Tuple[ModuleType, str]] = {
        "HARNESSES": (sessions, "HARNESSES"), "PERMISSION_MODES": (sessions, "PERMISSION_MODES"),
        "TERMINALS": (sessions, "TERMINALS"),
        "stored": (sessions, "stored"), "row": (agents, "get"), "available": (sessions, "available"),
        "start_harness": (sessions, "start_harness"), "start_group": (sessions, "start_group"),
        "flush_group": (session_sync, "flush_group"),
        "first_group": (sessions, "first_group"),
        "models": (sessions, "models"), "has_calls": (sessions, "has_calls"), "new_group": (sessions, "new_group"),
        "agent_env": (sessions, "agent_env"), "tell_name": (sys.modules[__name__], "tell_name"),
        "record": (actions, "record"), "serve_at": (launch, "serve_at"), "build": (builds, "build"),
        "complete": (jobs, "complete"), "job": (jobs, "job"), "stop_job": (jobs, "stop_job"), "save": (saves, "save"),
        "read_settings": (config, "read"), "save_settings": (config, "save_text"),
        "set_defaults": (config, "set_defaults"), "set_model": (config, "set_model"),
    }

    def __getattr__(self, name: str) -> Any:
        try:
            module, attribute = self.CALLS[name]
        except KeyError:
            raise AttributeError(f"the runtime has no call {name!r}") from None
        return getattr(module, attribute)


RUNTIME = cast(Runtime, Runtimes())
