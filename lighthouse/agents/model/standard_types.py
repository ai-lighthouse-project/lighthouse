r"""The standard event types (DESIGN.md, "Step 22": out of the built-in policy, into the event catalog): the types every
harness's adaptor and the context sources emit, declared with the properties they carry -- what a policy registers
to take the events the agent layer sends it, whichever policy it is. The policy interface re-exports them
(lighthouse.agents.context.interface.event_types), so a policy of one's own imports them from there and nothing of the
built-in one. Standard library only.

| type | its events |
|---|---|
| `user_message` | A request from the user; opens a turn. |
| `agent_message` | The model's answer. |
| `tool_call`, `tool_output` | A request to run a tool, and its result (paired by their CALL_ID property). |
| `context` | Text the harness puts in front of the model (instructions, injected context, compaction summaries). Kept verbatim. |
| `agent_reasoning` | The model's own reasoning: sent back as it was, never read or counted. |
| `environment_update` | Something in the environment changed. Payload: `subject` (what changed, named as the agent would name it), `what` (a sentence saying what happened), `timestamp`, `source`. |
| `context_stream` | A message from a stream the user is part of (a chat channel, a ticket). Payload: `stream`, `author`, `text`, `timestamp`. |

The names are the catalog's (event_types.py): the first five and `agent_reasoning` the conversation's (CONVERSATION),
the two outside types what an agent is told (TOLD), which a context source makes. EVENT_TYPES lists them in the order
a policy registers them: in a group's database the eight are ids 1 to 8, in this order (reasoning last, so the others
kept their ids when it came) -- never reorder it.

The properties they declare:

    CHANNEL_PROPERTY   `channel`, identifying: the agent an event belongs to; the same id in two channels is two
                       events. Optional: an event without one (a context source's, a history loaded without one)
                       belongs to every channel of its group
    CWD_PROPERTY       `cwd`: where the agent works -- or the folder a context source watched -- so a notice about a
                       file reaches a read in the same folder
    SOURCE_PROPERTY    the context source an event came from (its name), on the two outside types. Stored under the
                       name `poller` (the catalog's POLLER), as every database has it: the column is `p_poller`
"""

from typing import Tuple

from .event_types import (AGENT_MESSAGE, AGENT_REASONING, CHANNEL, CONTEXT, CONTEXT_STREAM, CWD, ENVIRONMENT_UPDATE,
                          POLLER, TOOL_CALL, TOOL_OUTPUT, USER_MESSAGE)
from .type_declaration import EventType, Property

CHANNEL_PROPERTY = Property(CHANNEL, identifies=True)      # the same id in two channels: two events
CWD_PROPERTY = Property(CWD)
SOURCE_PROPERTY = Property(POLLER)                          # (its stored name, `poller`, kept: a column of every database)

# The conversation's, each in a channel and a working directory.
USER_MESSAGE_TYPE = EventType(USER_MESSAGE, (CHANNEL_PROPERTY, CWD_PROPERTY))
AGENT_MESSAGE_TYPE = EventType(AGENT_MESSAGE, (CHANNEL_PROPERTY, CWD_PROPERTY))
TOOL_CALL_TYPE = EventType(TOOL_CALL, (CHANNEL_PROPERTY, CWD_PROPERTY))
TOOL_OUTPUT_TYPE = EventType(TOOL_OUTPUT, (CHANNEL_PROPERTY, CWD_PROPERTY))
CONTEXT_TYPE = EventType(CONTEXT, (CHANNEL_PROPERTY, CWD_PROPERTY))
AGENT_REASONING_TYPE = EventType(AGENT_REASONING, (CHANNEL_PROPERTY, CWD_PROPERTY))

# What happens OUTSIDE the conversation (the catalog's TOLD): ENVIRONMENT_UPDATE, something in the agent's environment
# changed (a file on disk, a service, a build); CONTEXT_STREAM, a message from a stream the user is part of (a chat
# channel, a ticket, a feed) that may say what a request leaves unsaid. Neither is conversation: a policy decides when
# one is worth telling the model.
ENVIRONMENT_UPDATE_TYPE = EventType(ENVIRONMENT_UPDATE, (CHANNEL_PROPERTY, SOURCE_PROPERTY, CWD_PROPERTY))
CONTEXT_STREAM_TYPE = EventType(CONTEXT_STREAM, (CHANNEL_PROPERTY, SOURCE_PROPERTY))

#: The eight, in the order a policy registers them (their ids 1 to 8 in a group's database).
EVENT_TYPES: Tuple[EventType, ...] = (USER_MESSAGE_TYPE, AGENT_MESSAGE_TYPE, TOOL_CALL_TYPE, TOOL_OUTPUT_TYPE,
                                      CONTEXT_TYPE, ENVIRONMENT_UPDATE_TYPE, CONTEXT_STREAM_TYPE, AGENT_REASONING_TYPE)
