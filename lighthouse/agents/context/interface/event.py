r"""What a context manager is given: events, each of a registered type.

Everything a group stores is an **event**: a user message, the model's answer, a tool
call, a tool's output, a file change. An event carries an opaque JSON *payload*, which the
store keeps and returns exactly as given, and has an *event type*. It may also carry an
*id* (so a re-sent event is stored once), a *text* (what the policy reads of it, without the
harness's metadata), and a token cost.

Event types are the contract between the parts that make events and the policy that reads
them. A policy declares the types it accepts (`Policy.event_types`); a harness's adaptor and a
context source each declare the types they output, and a launch checks those against the
policy's, refusing to run otherwise (lighthouse/agents/execution/harnesses/launching.py).

An event type also declares **properties**: named values its events carry beside the
payload, each required or not, and identifying or not. The store keeps one column per
property, refuses an event that lacks a required one or carries one its type does not
declare, and filters by them when a policy asks. An event is known by its id together
with its *identifying* properties: one with the same id and the same identifying
properties as a stored one is that event, re-sent, and is not stored again -- whatever its
other properties say (the stored event keeps the values it came with). A property is
identifying in a group when any of its types declares it so. The standard ones
(lighthouse.agents.context.interface.event_types: CHANNEL_PROPERTY, CWD_PROPERTY, SOURCE_PROPERTY):

- `channel` (identifying): the session an event belongs to. The harness side sets it on
  every event and on every read. An event without a channel (such as a context source's) is
  visible from every channel. The same id in two channels is two events.
- `cwd`: the agent's working directory, set from the request, and by a context source to the
  directory it watched. It describes where an event happened: a session whose directory
  changes re-sends its history under the new one, and that history is not stored again.
- `poller`: which of the group's context sources an event came from (its name).

Adaptors and context sources declare which properties they set, and the launch also checks
those against the policy's event types. `Property` and `EventType` are the agent layer's
(lighthouse/agents/model/type_declaration.py, beside the standard types), re-exported here.
"""

from dataclasses import dataclass, field
from typing import Any, Dict, Optional

from lighthouse.agents.model.type_declaration import PROPERTY_NAME, EventType, Property  # noqa: F401 - the contract's


@dataclass
class Event:
    """One thing that happened, as the agent saw it.

    Attributes:
        type_id: the id of its event type in the group (`EventType.id`).
        payload: the item itself, opaque and JSON-serializable. Stored and
            returned by `read` exactly as given.
        id: the caller's stable id for the event, if it has one. Two events
            with the same id and the same identifying properties are the same
            event (`Property.identifies`).
            None: every insert is a new event, known only by the row id
            `insert` returns.
        tokens: what the event costs in the model's context, if the caller
            knows better than a tokenizer would (e.g. an opaque blob). None:
            the implementation counts its text -- or, without one, its
            payload as JSON.
        properties: its properties' values, by name: each one its type
            declares (`EventType.properties`), a string or a number. A
            property left out, or None, is unset.
        text: its readable text, if the caller gives one: what a policy
            shows and counts of it. None: its payload as JSON.
    """
    type_id: int
    payload: Any
    id: Optional[str] = None
    tokens: Optional[int] = None
    properties: Dict[str, Any] = field(default_factory=dict)
    text: Optional[str] = None
