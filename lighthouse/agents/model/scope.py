"""A coordinator's scope (DESIGN.md, "Groups and scopes"): whom a coordinator agent coordinates -- every group, some
groups, some agents -- and a coordinator agent whose scope covers an agent. The store keeps each coordinator agent's
(lighthouse/agents/organization/kept_scopes.py); coordination orders them by inclusion (organization/scopes.py). Standard
library only."""

from dataclasses import dataclass, field
from typing import List

from .agent import AgentId
from .plain import Base, new_list


@dataclass
class Scope(Base):
    """Whom a coordinator agent coordinates (DESIGN.md, "Groups and scopes"): an agent is COVERED by it if `all` is set
    and the agent is in one of the home's groups (an agent on its own, its group of one, is in none), or its group is
    one of `groups`, or it is one of `agents` (by its id, or the one it was started under). `label` is the application's
    name for it, which agents are told: what a coordinator agent's messages say it is over. The agent layer orders
    scopes by inclusion alone (organization/scopes.py); what they stand for -- folders, groups of groups -- is the
    application's. None covering anything (`empty`): a coordinator agent over nothing."""
    all: bool = False
    groups: List[str] = field(default_factory=new_list)
    agents: List[AgentId] = field(default_factory=new_list)
    label: str = ""

    def empty(self) -> bool:
        return not self.all and not self.groups and not self.agents


@dataclass
class Covering(Base):
    """A coordinator agent whose scope covers an agent (`covering`): its id and its scope, its label what `lighthouse actors`
    shows."""
    coordinator: AgentId
    scope: Scope


COORDINATOR_NAME = "Coordinator agent"   # a coordinator agent's name while it has no scope (organization's `names`)
