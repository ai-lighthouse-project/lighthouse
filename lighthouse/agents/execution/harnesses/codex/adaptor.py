"""codex's adaptor: its Responses API input items as the context manager's
events (`to_events`), and the context back as input items (`to_messages`).

codex's request items as the context manager's events -- the policy-
specific half of the codex harness, with `to_messages` (the way back, below).

    events = to_events(items)            # what the hook's routing sends in a `rewrite`

An event is `{"type", "id", "payload", "tokens"?, "text"?}` (lighthouse/agents/protocols/context.json):
the item is the payload, as it is; what it is, codex's rules say (lighthouse/agents/execution/harnesses/codex/:
a Part of a Kind), and the event type each Kind becomes, the adaptor
(`HarnessAdaptor.event_types`: the standard five, and `agent_reasoning`); its id
is codex's own, else a hash of its content; its text is what the model reads of
it (`text_of`): a message's words, a tool call's name and arguments, a tool's
output -- not codex's ids, turn metadata, status or wrappers, which the API never
shows the model. A reasoning item costs 0 tokens and has no text: its content is
an encrypted blob, sent back to the model as it is, but nothing to read or count.

After codex compacts its history, it starts its input again: its preamble re-sent
under new ids, the user messages it kept, and its summary (an encrypted
`compaction` item; compacted on codex's own side, with a provider other than
OpenAI's, a user message opening with lighthouse.agents.execution.harnesses.codex.transcript.LOCAL_SUMMARY), then what
comes after. None of that up to the summary is an event: the group holds the
history the summary stands for, and built in its place (the hook's `compaction`).
Nor is the compaction call's own trigger (a `compaction_trigger`, or the prompt
its input ends with, as lighthouse.agents.execution.harnesses.codex.transcript.compaction_split finds it).

Nothing of the context manager is imported here.

The context manager's answer as codex's input items -- the policy-
specific half of the codex harness, with `to_events` (the way in, above).

    items = to_messages(answer["context"], items)   # what codex's model gets as `input`

The context is the events the policy kept, as they were sent, and the
context manager's own messages, `{"type": "ag", "name", "text"}`
(lighthouse/agents/protocols/context.json). An event comes back as its payload, as it was
sent; an `ag` message as a developer message (or, with LIGHTHOUSE_CODEX_ROLE=user,
a user message marked <contextual_information>). Nothing of the context manager
is imported here.
"""

import hashlib
import json
from typing import Dict, List
from lighthouse.agents.execution.harnesses import Kind
from lighthouse.agents.execution.harnesses.codex import transcript as rules_transcript
from lighthouse.agents.execution.model_calls.adaptor import part_properties
# the rules, as this module had them
from lighthouse.agents.execution.harnesses.codex.transcript import (COMPACTED, PREAMBLE_MARKERS, TRIGGER,  # noqa: F401
                                                       is_harness_context, text_of)
import os
from typing import Optional
from lighthouse.agents.execution.model_calls.adaptor import CHANNEL, AG, CWD, HarnessAdaptor


from lighthouse.agents.model.harness_history import CONTINUE, PORTABLE
from lighthouse.agents.model.event_types import (AGENT_MESSAGE, AGENT_REASONING, CONTEXT,  # noqa: E402
                                              CONVERSATION, TOOL_CALL, TOOL_OUTPUT, USER_MESSAGE)
from lighthouse.agents.execution.harnesses import registry
#: Every event type to_events makes, and nothing else: the conversation's (the agent layer's catalog).
OUTPUTS = CONVERSATION
#: Which event type each Kind of a piece becomes (the adaptor's `event_types`): the user's words (typed commands, a
#: message sent mid-turn, answers to what the harness asked as it worked) a user message; the model's words, reasoning
#: and calls, and the tools' results, their own; any other Kind -- the harness's own notes, a skill's instructions, a
#: subagent's report -- CONTEXT, carried as it is and never conversation.
EVENT_TYPES = {Kind.USER: USER_MESSAGE, Kind.USER_COMMAND: USER_MESSAGE, Kind.MID_TURN: USER_MESSAGE,
               Kind.ASK_REPLY: USER_MESSAGE, Kind.AGENT: AGENT_MESSAGE, Kind.REASONING: AGENT_REASONING,
               Kind.TOOL_CALL: TOOL_CALL, Kind.TOOL_RESULT: TOOL_OUTPUT}

HARNESS = registry.harness("codex")   # the registry's, one a process (DESIGN.md, "Step 20c")
#: Codex item type -> event type name, as the rules' Kinds become them. None = a message: the item's `role` decides
#: (ROLE_TYPES).
CODEX_TYPES = {kind: (None if k is None else EVENT_TYPES.get(k, CONTEXT)) for kind, k in rules_transcript.ITEM_KINDS.items()}
#: A message's role -> its event type.
ROLE_TYPES = {role: EVENT_TYPES.get(k, CONTEXT) for role, k in rules_transcript.ROLES.items()}


def classify(item, event_types: Dict[str, str] = EVENT_TYPES) -> str:
    """The name of a codex item's event type: its Kind's (`lighthouse.agents.execution.harnesses.codex.transcript.kind_of`). Never raises: anything it does
    not know is CONTEXT -- carried as it is, never conversation, and always one of the types the adaptor declares."""
    return event_types.get(rules_transcript.kind_of(item), CONTEXT)


def item_id(item) -> str:
    """A stable id for a codex item: codex's own `id`, else one derived from
    the item's content.

    Codex keeps an item's `id` on every re-send, but some items (tool
    definitions, compaction summaries, older threads) arrive without one.
    `sha256:<hash of the item's JSON, keys sorted>` keeps them to one copy --
    at the cost that two identical id-less items are one."""
    value = item.get("id") if isinstance(item, dict) else None
    if isinstance(value, str) and value:
        return value
    raw = json.dumps(item, sort_keys=True, ensure_ascii=False)
    return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


def event(item, kind: str = None, part=None) -> dict:
    """The event a codex item is (of type `kind`; None: `classify`'s), with its text when it has one (`text_of`); with
    its `part` (the rules' reading of it), what they read as its properties (`part_properties`). A reasoning item costs
    0 tokens: its `encrypted_content` is an opaque blob of roughly constant size whatever the reasoning was, which says
    nothing of what it costs."""
    out = {"type": kind or classify(item), "id": item_id(item), "payload": item}
    text = text_of(item)
    if out["type"] == USER_MESSAGE and text == CONTINUE:
        out["type"] = CONTEXT
    if text is not None:
        out["text"] = text
    if isinstance(item, dict) and item.get("type") == "reasoning":
        out["tokens"] = 0
    found = part_properties(part) if part is not None else {}
    if found:
        out["properties"] = found
    return out


def after_compaction(items: list) -> list:
    """The items after codex's summary of its compacted history (`COMPACTED`) -- the last one, if any is there -- with no
    compaction trigger: what is new since; all of them when it compacted nothing."""
    return [items[i] for i in rules_transcript.after_compaction(items)[1]]


def to_events(items: list, event_types: Dict[str, str] = EVENT_TYPES) -> List[dict]:
    """The events codex's request items are, in order: those after its summary of a compacted history
    (COMPACTION_REPEAT, the summary itself, and its trigger left out). `event_types`: which event type each Kind
    becomes (HarnessAdaptor's)."""
    items = HARNESS.items(items)
    parts = HARNESS.read(items)
    keep = rules_transcript.after_compaction(items)[1]
    prefix_len = len(native_preamble(items))
    events = []
    for i in keep:
        e = event(items[i], event_types.get(parts[i].kind, CONTEXT), parts[i])
        if isinstance(items[i], dict) and items[i].get("role") in ("developer", "system"):
            e.setdefault("properties", {})["native_preamble"] = "yes" if i < prefix_len else "no"
        events.append(e)
    return events


AG = "ag"

# The role the context manager's messages are sent in: developer (the default), or user -- for an
# endpoint that moves developer messages out of the history (into a top-level system instruction), so
# a notice loses its place. A user message stays in place, marked as context, not the user's words.
ROLE_ENV = "LIGHTHOUSE_CODEX_ROLE"
USER_MARKER = ("<contextual_information>", "</contextual_information>")


def ag_message(text: str) -> dict:
    """The context manager's text as an input item: a developer message, or -- with LIGHTHOUSE_CODEX_ROLE=user
    -- a user message with the text inside <contextual_information></contextual_information>."""
    if os.environ.get(ROLE_ENV, "developer").strip().lower() == "user":
        return {"type": "message", "role": "user",
                "content": [{"type": "input_text", "text": f"{USER_MARKER[0]}\n{text}\n{USER_MARKER[1]}"}]}
    return {"type": "message", "role": "developer", "content": [{"type": "input_text", "text": text}]}


# Native developer message sources in Codex's recorded 0.174 requests.
SETUP_KINDS = frozenset(("model.base_instructions", "generic.developer_instructions", "host_skills.instructions",
                         "permissions.instructions", "tools.deferred_namespaces", "multi_agent.role_instructions",
                         "multi_agent.mode_instructions"))


def native_preamble(items: list) -> list:
    """The tool declarations and instructions Codex places before the conversation."""
    prefix = []
    for item in items:
        if not isinstance(item, dict):
            break
        if item.get("type") != "additional_tools" and not (
                item.get("type", "message") == "message" and item.get("role") in ("developer", "system")):
            break
        prefix.append(item)
    return prefix


def to_messages(context: list, items: Optional[list] = None) -> list:
    """Render the selected history after this request's native configuration. A harness switch
    can remove the previous session's preamble after the policy has already selected its rows."""
    switched = bool(context and isinstance(context[0], dict) and context[0].get("after_harness_switch"))
    if switched and len(context) == 1 and "payload" not in context[0] and context[0].get("type") == CONTEXT:
        return list(items or [])  # an empty selection after a switch: pass the native request through
    prefix = native_preamble(items or []) if switched else []
    prefix_ids = {item_id(item) for item in prefix}
    historical_instructions = {item_id(item) for item in (items or [])[len(prefix):]
                               if isinstance(item, dict) and item.get("role") in ("developer", "system")} if switched else set()
    out = prefix.copy()
    for entry in context:
        if not isinstance(entry, dict):
            continue
        if entry.get("type") == AG and entry.get("name") == PORTABLE:
            out.append({"type": "message", "role": "user", "content": [
                {"type": "input_text", "text": f"Earlier conversation record:\n{entry.get('text') or ''}"}]})
        elif entry.get("type") == AG:
            out.append(ag_message(str(entry.get("text") or "")))
        elif "payload" in entry:
            payload = entry["payload"]
            if switched and isinstance(payload, dict):
                # Older logs lack the per-event prefix flag. Codex 0.174 also tags
                # setup messages by source, including ones removed from the current prefix.
                origin = entry.get("properties", {}).get("native_preamble")
                metadata = payload.get("internal_chat_message_metadata_passthrough") or {}
                kinds = metadata.get("content_item_kinds") or []
                legacy_setup = origin is None and entry.get("id") not in historical_instructions and any(
                    kind in SETUP_KINDS for kind in kinds)
                if (payload.get("type") == "additional_tools" or origin == "yes"
                        or legacy_setup or entry.get("id") in prefix_ids):
                    continue
            out.append(payload)
    return out


class CodexAdaptor(HarnessAdaptor):
    name = "codex"
    harness = HARNESS
    outputs = OUTPUTS
    event_properties = (*HarnessAdaptor.event_properties, "native_preamble")
    event_types = EVENT_TYPES
    other = CONTEXT
    accepts = OUTPUTS + (AG,)
    properties = (CHANNEL, CWD)

    def to_events(self, messages: list):
        return to_events(messages, self.event_types)

    def to_messages(self, context: list, messages: list):
        return to_messages(context, messages)
