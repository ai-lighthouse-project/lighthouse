"""How a type of event is declared (DESIGN.md, "Step 22": the event catalog's, with the standard types): its name and
the properties its events carry, each required or not, identifying or not. The context side stores events by these
declarations, and its policy interface re-exports both classes (lighthouse.agents.context.interface: `EventType`,
`Property`, where a policy has always found them). What an identifying property means is said there
(lighthouse/agents/context/interface/event.py). Standard library only.

    Property        a named value events of a type may carry
    EventType       a kind of event: its name, its properties, and once registered its id
    PROPERTY_NAME   what a property's name may be: it names a column (`p_<name>`)
"""

import re
from dataclasses import dataclass, field
from typing import Optional, Tuple

#: What a property's name may be: it names a column (`p_<name>`).
PROPERTY_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


@dataclass(frozen=True)
class Property:
    """A named value events of a type may carry.

    Attributes:
        name: letters, digits and `_`, not starting with a digit.
        required: an event of the type must carry it (a value, not None).
        identifies: part of what makes an event the same event, with its id (see
            lighthouse/agents/context/interface/event.py); a property that only describes an event does not.
    """
    name: str
    required: bool = False
    identifies: bool = False


@dataclass(frozen=True)
class EventType:
    """A kind of event, known by its name; once registered, by its id too.

    Attributes:
        name: what identifies the type within a group: registering a name
            twice is the same type. Any non-empty string; the harness side
            normally derives it from the agent's item.
        properties: the `Property`s its events may carry; none by default.
        id: the group's id for the type, set on the types `event_types`
            returns and by `add_event_type`; None on a definition not yet
            registered. Not part of equality: a definition equals the
            registered type it became.
    """
    name: str
    properties: Tuple[Property, ...] = ()
    id: Optional[int] = field(default=None, compare=False)
