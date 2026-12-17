"""An agent's role (DESIGN.md, "Step 20c", "Attachments: the platform's"): the agent layer's own -- a coordinator -- or
none. An app's own agent (DocWriter's, Paper news's picker) is no role of the agent layer's: the platform's app host
records whom an instance was started for (lighthouse/platform/src/apps/own_agents.ts), beside whom it may use. Standard
library only."""

from typing import Optional

from .agent import Role

ROLES = tuple(Role)          # the agent layer's own roles


def parse(said: Optional[str]) -> Optional[Role]:
    """A role as AgentAPI says it (StartSpec's `role`) -> the agent layer's: COORDINATOR, or None for none. ValueError for
    any other -- an app's attachment among them, which is the platform's to keep."""
    if not said:
        return None
    if said in ROLES:
        return Role(said)
    raise ValueError(f"role {said!r}: {', '.join(ROLES)}, or none (an app's own agent is the platform's to record)")


def kept(said: Optional[str]) -> Optional[Role]:
    """A role as a row keeps it, read: COORDINATOR, or None for any other -- a row from before attachments were the
    platform's kept an app's as JSON there, which is no role of the agent layer's (the platform reads it: its
    folders/kept.py's `app_agents`)."""
    return Role(said) if said in ROLES else None
