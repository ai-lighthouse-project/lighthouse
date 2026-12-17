"""The group's messages: what the policy adds to an agent's context besides the conversation's own rows -- the group
guide, the history sections, the requests made in parallel, file-change notices, messages from a stream, notes of a
change of groups and left-out notes. Each is a made item, named by its kind and stored so the read log shows what was
sent (`make_message`); its words come from prompts.py.

The names are stored with every made item, and the platform's views read some of them (History: the guide's, the
parallel requests'), so they stay as they are -- the guide's "gatherer_guide" too, the group's name before step 21,
which the interface names for every policy's guide (actor_guide.py's GUIDE). A
message from a stream and a file-change notice are named by the event types they show (CONTEXT_STREAM,
ENVIRONMENT_UPDATE); the history sections by their own (read/sections.py)."""

from typing import Any, Tuple

from lighthouse.agents.context.interface.actor_guide import GUIDE  # noqa: F401 - the guide every context opens with
from lighthouse.agents.context.policies.toolkit.properties import channel_filter

PARALLEL_REQUEST = "parallel_request"   # a request the user made to another session
PARALLEL_BEFORE = "parallel_before"     # with no build: the other sessions' requests before this one began, as one block
LEFT_OUT = "left_out"                   # agent steps stubbed to keep the context within max_context_tokens
GROUP_CHANGE = "group_change"           # the message saying a change of groups changed what a session is shown
APP_MESSAGE = "app_message"             # (1.16) an app's message of kept "line" and its turn, over: its line and answer


def make_message(conn, fmt, tokenizer, channel_id, text: str, name: str, source: str) -> Tuple[int, Any, int]:
    """(made_id, item, tokens) of `text` shown to the channel as a developer message named `name` -- `fmt`'s section
    (the policy's `format`) -- stored as a made item, so the read log shows what was sent; `source` says what it was
    made from."""
    item = fmt.make_section(text, name)
    made_id = conn.make_item(item, tokenizer, properties=channel_filter(channel_id), name=name, source=source)
    return made_id, item, conn.made_items([made_id])[made_id][2]
