"""What a coordinator agent is told on every run, besides its harness's own instructions (DESIGN.md, "Step 22": the
agent service's coordinator.md): the file coordinator.md beside this module -- or the home's own copy of it
(<home>/agents/coordinator.md: core's home.py `coordinator_instructions_file`), read anew for each run, so a change to
it is what the next run is told -- its scope's words filled in (organization's scopes.py `told`). The runtime is handed
`instructions` where the agent layer is wired (process.py's `build`), and gives them on the agent's harness's own
instructions, whatever its group's context policy. A coordinator agent made so while it ran (AgentAPI's `set_role`: a
lead, over its subagents' folder -- its role record says `lead`, organization's roles.py) is told none: nothing at
launch changes for it, and what it is to do it was told as it was made one (DESIGN.md, "Step 26"). What every agent is
told of the others besides -- a coordinator agent too -- is the model's (model/actor_guide.py), which every policy puts
in its contexts.

    instructions(group, channel)    the text ("" for a lead); CoordinationError where neither file can be read
"""

import os
from typing import Optional

from lighthouse.agents.model.agent import GroupId
from lighthouse.agents.organization import roles, scopes
from lighthouse.agents.organization.errors import CoordinationError
from lighthouse.core import home as own

INSTRUCTIONS_FILE = "coordinator.md"     # what the coordinator agent is told (`instructions`), beside this module
INSTRUCTIONS = os.path.join(os.path.dirname(os.path.abspath(__file__)), INSTRUCTIONS_FILE)


def instructions(group: GroupId, channel: Optional[str] = None) -> str:
    """What the coordinator agent of the session `channel` in `group` is told, on every run (module doc). In it, its
    scope's words, as scopes.py's `told` names them: `{over}`, `{over_long}`, `{reads}`, `{across}`, `{paths}`,
    `{id}` and `{gatherer}`. "" for a coordinator agent made so while it ran (module doc)."""
    if channel and roles.led(group, channel):
        return ""
    fill = scopes.told(group, channel)
    for path in (own.coordinator_instructions_file(), INSTRUCTIONS):
        try:
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
        except OSError:
            continue
        for k, v in fill.items():
            text = text.replace(k, v)
        return text
    raise CoordinationError(f"no instructions for the coordinator agent: {INSTRUCTIONS} is missing")
