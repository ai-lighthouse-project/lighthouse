"""A group (DESIGN.md, "Step 20c": the domain): the agents that share context. Each agent is in one group; an agent on its
own is a group of one, `self:<its id>` (ALONE). A group's members are the log's `group` records (the store's groups.py:
each agent's latest), which groups exist the store's answer (groups.py's `group_names`), and a group's title the user's
words for it, the platform's. Standard library only.

    Group          a group as the agent layer knows it: its name (its id: what its records, its settings and the log
                   name it by) and whether it is an agent's own, of one
    ALONE          the prefix of a group of one's name
    alone(name)    whether a group's name is a group of one's
    of_one(agent)  the name of an agent's group of one
"""

from dataclasses import dataclass
from typing import Optional

ALONE = "self:"                 # an agent on its own: its group of one, `self:<its id>`


def alone(name: Optional[str]) -> bool:
    """Whether `name` is a group of one's (`self:<an agent's id>`)."""
    return str(name or "").startswith(ALONE)


def of_one(agent: str) -> str:
    """The name of the agent `agent`'s group of one."""
    return ALONE + agent


@dataclass(frozen=True)
class Group:
    name: str                   # its id: what its records, its settings and the log name it by

    @property
    def alone(self) -> bool:
        """Whether it is an agent's own, a group of one."""
        return alone(self.name)
