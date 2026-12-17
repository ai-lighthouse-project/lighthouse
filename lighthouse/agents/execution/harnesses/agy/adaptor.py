"""Antigravity's adaptor: its Gemini API contents as the context manager's events (`to_events`), and the context back
as contents (`to_messages`).

Antigravity's request contents as the context manager's events -- the policy-specific half of the antigravity
harness, with `to_messages` (the way back, below).

    events = to_events(contents)            # what the hook's routing sends in a `rewrite`

An event is `{"type", "id", "payload", "tokens"?, "text"?}` (lighthouse/agents/protocols/context.json): one per part, its payload the
part as a content of its own (`{"role", "parts": [part]}`, as agy sends them back); what it is, Antigravity's rules
say (lighthouse/agents/execution/harnesses/agy/: a Part of a Kind), and the event type each Kind becomes, the adaptor
(`HarnessAdaptor.event_types`); its id is the function call's own (a response's: `<id>:result`), else a hash of its
content; its text what the model reads of it (`text_of`).

Nothing of the context manager is imported here.

The context manager's answer as Antigravity's contents -- the policy-specific half of the antigravity harness, with
`to_events` (the way in, above).

    contents = to_messages(answer["context"])     # what agy's model gets as `contents`

The context is the events the policy kept, as they were sent, and the context manager's own messages, `{"type":
"ag", "name", "text"}` (lighthouse/agents/protocols/context.json). An event comes back as its payload, a content of one part; an `ag`
message as a content in the user's role, in the wrapper agy puts its own system messages in -- the Gemini API has no
system message but the one at the top, and a note moved there would lose its place. Nothing of the context manager is
imported here.
"""

import hashlib
import json
from typing import Dict, List
from lighthouse.agents.execution.harnesses import Kind
from lighthouse.agents.execution.harnesses.agy.transcript import part_of, text_of
from lighthouse.agents.execution.model_calls.adaptor import part_properties
from typing import Optional
from lighthouse.agents.execution.model_calls.adaptor import CHANNEL, AG, CWD, HarnessAdaptor


from lighthouse.agents.model.event_types import (AGENT_MESSAGE, AGENT_REASONING, CONTEXT,  # noqa: E402
                                              CONVERSATION, TOOL_CALL, TOOL_OUTPUT, USER_MESSAGE)
from lighthouse.agents.execution.harnesses import registry
#: Every event type to_events makes, and nothing else: the conversation's (the agent layer's catalog).
OUTPUTS = CONVERSATION
#: Which event type each Kind of a piece becomes (the adaptor's `event_types`), as codex's: any other Kind -- agy's
#: own system messages -- CONTEXT.
EVENT_TYPES = {Kind.USER: USER_MESSAGE, Kind.USER_COMMAND: USER_MESSAGE, Kind.MID_TURN: USER_MESSAGE,
               Kind.ASK_REPLY: USER_MESSAGE, Kind.AGENT: AGENT_MESSAGE, Kind.REASONING: AGENT_REASONING,
               Kind.TOOL_CALL: TOOL_CALL, Kind.TOOL_RESULT: TOOL_OUTPUT}

HARNESS = registry.harness("antigravity")   # the registry's, one a process (DESIGN.md, "Step 20c")


def item_id(item) -> str:
    """A stable id for a content of one part: its function call's id (`<id>:result` for the response to it -- they
    share it), else `sha256:<hash of the content's JSON, keys sorted>`: two identical parts are then one."""
    p = part_of(item)
    for key, suffix in (("functionCall", ""), ("functionResponse", ":result")):
        found = p.get(key).get("id") if isinstance(p.get(key), dict) else None
        if isinstance(found, str) and found:
            return found + suffix
    raw = json.dumps(item, sort_keys=True, ensure_ascii=False)
    return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


def to_events(contents: list, event_types: Dict[str, str] = EVENT_TYPES) -> List[dict]:
    """The events agy's contents are, one per part, in order. `event_types`: which event type each Kind becomes
    (HarnessAdaptor's). The summary a compacted history opens with is left out, as codex's: it summarises the
    context the group gave agy for its compaction, and the group holds that history itself."""
    items = HARNESS.items(contents)
    out = []
    for item, part in zip(items, HARNESS.read(items)):
        if part.kind == Kind.COMPACTION_SUMMARY:
            continue
        event = {"type": event_types.get(part.kind, CONTEXT), "id": item_id(item), "payload": item}
        text = text_of(item)
        if text is not None:
            event["text"] = text
        found = part_properties(part)
        if found:
            event["properties"] = found
        out.append(event)
    return out


AG = "ag"
SYSTEM_MESSAGE = ("The following is a <SYSTEM_MESSAGE> not actually sent by the user. It is provided by the system "
                  "as important information to pay attention to.\n\n<SYSTEM_MESSAGE>\n{}\n</SYSTEM_MESSAGE>")


def ag_message(text: str) -> dict:
    """The context manager's text as a content: a user-role SYSTEM_MESSAGE, as agy sends its own."""
    return {"role": "user", "parts": [{"text": SYSTEM_MESSAGE.format(text)}]}


def to_messages(context: list, contents: Optional[list] = None) -> list:
    """The context as agy's contents: each event's payload as it was sent, each `ag` message as `ag_message` makes it.
    (`contents`, this call's, are not needed: each part comes back whole.)"""
    out = []
    for entry in context:
        if not isinstance(entry, dict):
            continue
        if entry.get("type") == AG:
            out.append(ag_message(str(entry.get("text") or "")))
        elif "payload" in entry:
            out.append(entry["payload"])
    return out


class AntigravityAdaptor(HarnessAdaptor):
    name = "antigravity"
    harness = HARNESS
    outputs = OUTPUTS
    event_types = EVENT_TYPES
    other = CONTEXT
    accepts = OUTPUTS + (AG,)
    properties = (CHANNEL, CWD)

    def to_events(self, messages: list):
        return to_events(messages, self.event_types)

    def to_messages(self, context: list, messages: list):
        return to_messages(context, messages)
