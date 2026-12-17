"""An event (DESIGN.md, "Step 20c": the domain): one row of the log, read -- its row, its type's name, when it was
stored, the agent it belongs to (its `channel`), its payload, its readable text and the properties it carries -- and a
new one to insert (NewEvent: its type by name, the store mapping it to the log's type id). The log is core's; the
agent layer's store reads it (lighthouse/agents/log.py, the reducer's tail), and the policy interface keeps its
own shapes (ag_interface's Event, its type by id, and Row: the store translates). Standard library only."""

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Dict, Mapping, Optional

from .agent import AgentId
from .plain import new_dict


#: An event's properties where it carries none (or none a reader asked for): one, never changed, shared.
NO_PROPERTIES: Mapping[str, Any] = MappingProxyType({})


def _no_properties() -> Mapping[str, Any]:
    """NO_PROPERTIES, as Event's default: by a factory, as Python 3.11's dataclasses refuse an unhashable default (a
    mapping proxy is hashable from 3.12 on only)."""
    return NO_PROPERTIES


@dataclass(slots=True)
class Event:
    """Read, never changed by its readers. Not frozen: a frozen dataclass sets each field by object.__setattr__ as it is
    made, three times a dict's cost, and a read of the log makes a million (the reducer's replay of a home)."""
    row: Optional[int]                         # its row in the log (None: an event not of the log -- the clock's tick,
                                               # a fact a read gives the reducer)
    type: str                                  # its type's name (event_types.py's)
    at: Optional[float]                        # when it was stored (seconds)
    agent: Optional[AgentId]                   # its channel: None, every agent of its group's
    payload: Any = None
    text: Optional[str] = None                 # its readable words, as its writer gave them
    properties: Mapping[str, Any] = field(default_factory=_no_properties)   # the rest it carries: cwd, kind, action,
                                                                            # read_id, ... (NO_PROPERTIES: none)


@dataclass(frozen=True)
class NewEvent:
    type: str                                  # its type's name
    payload: Any
    id: Optional[str] = None                   # what makes it the same event stored again (None: a new one each time)
    agent: Optional[AgentId] = None            # its channel
    text: Optional[str] = None
    tokens: Optional[int] = None
    properties: Dict[str, Any] = field(default_factory=new_dict)
