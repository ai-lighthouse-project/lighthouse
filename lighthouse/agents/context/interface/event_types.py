"""The event types and properties the agent layer writes and reads, as a policy names them: the agent layer's catalog
(lighthouse/agents/model/event_types.py), re-exported -- the conversation's types (USER_MESSAGE, ... CONVERSATION), what
an agent is told (TOLD), the records (RECORDS: read for what they say, never as the conversation) and the properties
(CHANNEL, CWD, POLLER, ACTION, ...). A policy registers the types it accepts (`Policy.event_types`, by these names) and
declares the records of the agent layer's it reads besides (`Policy.reads`: GROUP, ROLE, ...); a `group` record's
group of one is ALONE + its channel (the agent layer's model's).

And the STANDARD event types, declared (lighthouse/agents/model/standard_types.py): the eight the adaptors and the context
sources emit, in the order a policy registers them (EVENT_TYPES; each as USER_MESSAGE_TYPE, ...), and the properties
they carry (CHANNEL_PROPERTY, identifying; CWD_PROPERTY; SOURCE_PROPERTY, stored as `poller`) -- what a policy of one's
own registers to take what the built-in one takes, importing nothing of it."""

from lighthouse.agents.model.event_types import *  # noqa: F401,F403
from lighthouse.agents.model.event_types import (CONVERSATION, TOLD, HOOK_RECORDS, HARNESS_FACTS, RUNTIME_FACTS,  # noqa: F401
                                              RUNTIME_ACTIONS, COORDINATION, PLATFORM_RECORDS, APP_RECORDS, RECORDS,
                                              EVENT_PROPERTIES, PROPERTIES, is_record)
from lighthouse.agents.model.group import ALONE  # noqa: F401 - a `group` record's group of one: `self:<its channel>`
from lighthouse.agents.model.message_types import (PERSISTENT_MESSAGE, PROGRESS_UPDATE,  # noqa: F401 - an agent
                                                kept, said_in, unmarked)  # message's type, its marker taken off; a
                                                # chat_say call's type and words; what a turn keeps (message_types.py)
from lighthouse.agents.model.standard_types import (AGENT_MESSAGE_TYPE, AGENT_REASONING_TYPE, CHANNEL_PROPERTY,  # noqa: F401
                                                 CONTEXT_STREAM_TYPE, CONTEXT_TYPE, CWD_PROPERTY, ENVIRONMENT_UPDATE_TYPE,
                                                 EVENT_TYPES, SOURCE_PROPERTY, TOOL_CALL_TYPE, TOOL_OUTPUT_TYPE,
                                                 USER_MESSAGE_TYPE)
