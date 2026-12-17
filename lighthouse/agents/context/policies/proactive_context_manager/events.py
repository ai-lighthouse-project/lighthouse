r"""The event types the proactive context manager registers: the standard ones (the interface's
lighthouse.agents.context.interface.event_types, from the agent layer's catalog, lighthouse/agents/model/standard_types.py),
in their order -- in a group running this policy the eight are ids 1 to 8. Here as they were before step 22 took them
out of this policy (a policy of one's own imports them from the interface, not from here), with two builders of the
outside types' events, whose payloads the standard types' table says:

    environment_update(type_id, subject, what, timestamp, source)   an ENVIRONMENT_UPDATE event
    context_stream(type_id, stream, author, text, timestamp)        a CONTEXT_STREAM event
"""

from typing import Any

from lighthouse.agents.context.interface import Event
from lighthouse.agents.context.interface.event_types import (AGENT_MESSAGE_TYPE, AGENT_REASONING_TYPE,  # noqa: F401
                                                          CALL_ID, CONTEXT_STREAM, CONTEXT_STREAM_TYPE, CONTEXT_TYPE,
                                                          ENVIRONMENT_UPDATE, ENVIRONMENT_UPDATE_TYPE, EVENT_TYPES,
                                                          TOOL_CALL_TYPE, TOOL_OUTPUT_TYPE, USER_MESSAGE_TYPE)


def environment_update(type_id: int, subject: str, what: str, timestamp: Any, source: str = "") -> Event:
    """An ENVIRONMENT_UPDATE event: payload {"subject", "what", "timestamp",
    "source"}; its id is the source, the subject and the timestamp."""
    return Event(type_id, {"subject": subject, "what": what, "timestamp": timestamp, "source": source},
                 id=f"environment_update:{source}:{subject}@{timestamp}", text=f"{subject}: {what}" if what else subject)


def context_stream(type_id: int, stream: str, author: str, text: str, timestamp: Any) -> Event:
    """A CONTEXT_STREAM event: payload {"stream", "author", "text",
    "timestamp"}; its id is the stream and the timestamp."""
    return Event(type_id, {"stream": stream, "author": author, "text": text, "timestamp": timestamp},
                 id=f"context_stream:{stream}:{timestamp}", text=f"{author} in {stream}: {text}")


__all__ = ["EVENT_TYPES", "ENVIRONMENT_UPDATE", "CONTEXT_STREAM", "ENVIRONMENT_UPDATE_TYPE", "CONTEXT_STREAM_TYPE",
           "environment_update", "context_stream"]
