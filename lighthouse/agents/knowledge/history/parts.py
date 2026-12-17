"""One event read into plain parts (the view, DESIGN.md "Step 19b"): a text, a tool call and its kind, a result -- through
its harness's class (`parts`), the only place a harness's format is read for anyone outside the agent layer.

    event_parts(group, row)   {row_id, type, parts}: the event as a transcript shows it, each text clipped (a tool call
                              opened in a list: its input whole where its stored text is cut); {"error"} for none
    parts(type, payload_json, text, chars, harness, kind)
                              an event as the transcript shows it, whatever harness wrote it: its parts (text,
                              thinking, a call, a result, a note), each text clipped at `chars` (`clip`)
"""

import json
from typing import Any, Callable, Dict, List, Optional

from lighthouse.agents.model.plain import is_list, is_object
from lighthouse.agents.execution import harnesses
from lighthouse.agents.execution.harnesses import Kind, USERS
from lighthouse.agents.execution.harnesses.base import output_of as _output
from lighthouse.agents.model import agent as kept_agents
from lighthouse.agents import db as store
from lighthouse.agents import log as agent_log
from lighthouse.agents.model import event_types, message_types
from lighthouse.agents.model.agent import GroupId


def event_parts(group: GroupId, row: int) -> Dict[str, Any]:
    conn = store.group_db(group)
    if conn is None:
        return {"error": f"no database for gatherer {group!r}"}
    try:
        r = conn.execute("SELECT e.row_id, t.name AS type, e.text, e.payload_json FROM events e "
                         "LEFT JOIN event_types t ON t.event_type_id = e.event_type_id WHERE e.row_id = ?",
                         (row,)).fetchone()
        if r is None:
            return {"error": f"no event {row}"}
        return {"row_id": r["row_id"], "type": r["type"],
                "parts": parts(r["type"] or "?", r["payload_json"], r["text"])}
    finally:
        conn.close()


TEXT_CHARS = 20000          # the most of one item's text `context` returns; the rest is counted, not sent
#: Which role an event's text has, by its type: what the transcript shows it as.
ROLES = {event_types.USER_MESSAGE: "user", event_types.AGENT_MESSAGE: "assistant",
         event_types.AGENT_REASONING: "thinking",
         event_types.TOOL_CALL: "assistant", event_types.TOOL_OUTPUT: "user"}


def clip(value: Any, chars: int = TEXT_CHARS) -> Any:
    """`value` with every string in it at most `chars` long: a tool's input, as the page shows it."""
    if isinstance(value, str):
        return value if len(value) <= chars else value[:chars] + f"\n… ({len(value) - chars:,} more characters)"
    if is_list(value):
        return [clip(v, chars) for v in value]
    if is_object(value):
        return {k: clip(v, chars) for k, v in value.items()}
    return value


def parts(event_type: Optional[str], payload_json: Optional[str], text: Optional[str],
          chars: Optional[int] = TEXT_CHARS, harness: Optional[str] = None, kind: Optional[str] = None) -> List[Dict[str, Any]]:
    """An event as the transcript shows it, whatever harness wrote it: its parts, each one of
        {"kind": "text", "role": user/assistant/system, "text", "message_type"?, "id"?}
                                                    an agent's words: the type it gave them (`message_type`:
                                                    persistent_message, progress_update), its marker taken off them
                                                    (model/message_types.py) -- or a call of the platform's chat_say,
                                                    its words and type, with the call's `id` (its result is matched by
                                                    it: events.py's `_read` leaves that out)
        {"kind": "thinking", "text"}                ("" when it is encrypted)
        {"kind": "call", "id", "name", "input", "action"?, "view"?}
                                                    a tool call (input: its object, or a string), what it does and
                                                    how it is shown, as its harness's rules read it (harness_kit's
                                                    Action, ToolCall.view); a script that calls tools (codex's code
                                                    mode) also has `calls`: [{name, input, action, view}], the calls
                                                    it makes (input None: not written out)
        {"kind": "result", "id", "error", "text", "shown"?, "exit"?, "took"?}
                                                    a tool's result, `id` its call's; its harness's lines about the
                                                    run taken off (`shown`), and what they said (ToolResult's)
        {"kind": "note", "name", "text", "said"?}   anything else: the harness's or ag's own messages; an attachment
                                                    (`name` "image", "document"). `said`, where its harness's rules
                                                    read it: {kind (a Kind), detail} (harness_kit's Part)
    The channel's harness's own format (`harness`, as `_harness` has it) is read by its rules (harness_kit's `read_one`;
    `kind`, the Kind the event was stored as, for a piece its neighbours decided) and drawn here the same for every
    harness (`_view`); a format its rules do not read (pi's, opencode's) is drawn from its content blocks, and anything
    else shows as its readable text. A channel whose harness is not known is read by DEFAULT's rules (whose channels
    they were, before the harness was recorded). Each text, input and what was said is clipped at `chars` (None: kept
    whole)."""
    try:
        p = json.loads(payload_json) if payload_json else None
    except ValueError:
        p = None
    role = ROLES.get(event_type) if event_type is not None else None
    h = harnesses.get(kept_agents.harness_of(harness))
    if role is None:                         # not the conversation: a system message, the harness's or ag's notices
        out: List[Dict[str, Any]] = [{"kind": "note", "name": event_type, "text": text or agent_log.readable(payload_json)}]
        said = next(iter(_read(h, p, kind)), None)
        if said is not None and said.text is not None:
            out[0]["said"] = _reading(said)
    else:
        read = _read(h, p, kind)
        out = [v for x in read for v in _view(x, role)]
        if not out and is_object(p) and is_list(p.get("content")):
            out = _blocks_view(p["content"], "system" if p.get("role") in ("system", "developer") else role)
        if not out:                          # a format this does not read: its words, as its type says
            words = text or agent_log.readable(payload_json)
            if event_type == "agent_reasoning":
                out.append({"kind": "thinking", "text": words if words != payload_json else ""})
            elif words:
                out.extend(_text(role, words))
    if chars is not None:
        for part in out:
            for k in ("text", "input", "calls", "said", "view", "shown"):
                if k in part:
                    part[k] = clip(part[k], chars)
    return out


def _read(h: Optional["harnesses.Harness"], payload: Any, kind: Optional[str] = None) -> List["harnesses.Part"]:
    """A stored piece as `h`'s rules read it on its own ([] where there are none, or it is no piece of theirs)."""
    if h is None or not is_object(payload):
        return []
    try:
        return h.read_one(payload, kind)
    except Exception:  # noqa: BLE001 - a piece the rules trip on is drawn as its words, not an error
        return []


def _reading(x: "harnesses.Part") -> Dict[str, Any]:
    """What a harness's rules read of a note: its Kind, and what that kind says besides (Part.detail)."""
    return {"kind": x.kind, "detail": {k: v for k, v in x.detail.items() if k != "block"}}


def _view(x: "harnesses.Part", role: str) -> List[Dict[str, Any]]:
    """A piece, as its harness's rules read it (harness_kit's Part), as the transcript draws it -- the same for every
    harness: a tool call (and the calls of a script), a result, thinking, an attachment, the user's or the model's
    words in the role they came in (a system message's as the system's), and the harness's own text a note. A call of
    the platform's chat_say is the agent's message (`_said`) -- one a script makes (codex's code mode) too: its text
    part before the script's call, which no longer lists it among its calls; a script that only said, its messages
    alone, with the script's id (its result left out: events.py's `_read`)."""
    if x.tool is not None:
        spoken = _said(x.tool.id, x.tool.name, x.tool.input) if not x.tool.server else []
        if spoken:
            return spoken
        bare: Callable[[Optional[Dict[str, Any]]], Dict[str, Any]] = \
            lambda v: {k: x for k, x in (v or {}).items() if x is not None}     # noqa: E731 - what it says, no more
        call: Dict[str, Any] = {"kind": "call", "id": x.tool.id, "name": x.tool.name, "input": x.tool.input, "action": x.tool.action,
                "view": bare(x.tool.view)}
        said_first: List[Dict[str, Any]] = []
        if x.tool.calls:
            inner = [(c, _said(None, c.name, c.input)) for c in x.tool.calls]
            said_first = [p for _, s in inner for p in s]
            if said_first and all(s for _, s in inner):                   # a script that only said
                return [{**p, "id": x.tool.id} for p in said_first]
            call["calls"] = [{"name": c.name, "input": c.input, "action": c.action, "view": bare(c.view)}
                             for c, s in inner if not s]
        if x.tool.server:                                # a tool the model's provider ran itself, not the harness
            call["server"] = True
        return [*[{k: v for k, v in p.items() if k != "id"} for p in said_first], call]
    if x.result is not None:
        r = x.result
        return [{"kind": "result", "id": r.call_id, "error": r.error, "text": r.output,
                 **{k: v for k, v in (("shown", r.shown), ("exit", r.exit), ("took", r.took)) if v is not None}}]
    if x.kind == Kind.REASONING:
        return [{"kind": "thinking", "text": x.detail.get("thinking", x.text) or ""}]
    if x.attachment:
        return [{"kind": "note", "name": x.attachment, "text": f"[{x.attachment}]"}]
    if not (x.text or "").strip():
        return []
    if x.kind in USERS or x.kind == Kind.AGENT:
        return _text("system" if x.role in ("system", "developer") else role, x.text)
    return [{"kind": "note", "name": "context", "text": x.text, "said": _reading(x)}]


def _text(role: str, given: Optional[str]) -> List[Dict[str, Any]]:
    """Words said in `role`, as a text part: an agent's with the type it gave them, their marker taken off
    (model/message_types.py; nothing where the marker was all of them); anyone else's as they are."""
    text = given or ""
    if role != "assistant":
        return [{"kind": "text", "role": role, "text": text}]
    typed, words = message_types.unmarked(text)
    if typed is None:
        return [{"kind": "text", "role": role, "text": text}]
    return [{"kind": "text", "role": role, "text": words, "message_type": typed}] if (words or "").strip() else []


def _said(cid: Any, name: Any, given: Any) -> List[Dict[str, Any]]:
    """A call of the platform's chat_say (model/message_types.py's `said`) as the agent's message: its words, the type it
    gave them and the call's id; [] for any other call."""
    got = message_types.said(name, given)
    if got is None:
        return []
    return [{"kind": "text", "role": "assistant", "text": got[1], "message_type": got[0], "id": cid}]


def _blocks_view(content: List[Any], speaker: str) -> List[Dict[str, Any]]:
    """Content blocks of a format no harness's rules read (pi's; an item codex sends untyped), as the transcript draws
    them: their words and thinking, any calls and results among them, an image as a note."""
    out: List[Dict[str, Any]] = []
    for b in content:
        if not is_object(b):
            continue
        t = b.get("type")
        if t in ("text", "input_text", "output_text"):
            if (b.get("text") or "").strip():
                out.extend(_text(speaker, b["text"]))
        elif t in ("thinking", "redacted_thinking", "reasoning_text"):
            out.append({"kind": "thinking", "text": b.get("thinking") or b.get("text") or ""})
        elif t in ("tool_use", "server_tool_use"):
            spoken = _said(b.get("id"), b.get("name"), b.get("input")) if t == "tool_use" else []
            out.extend(spoken or [{"kind": "call", "id": b.get("id"), "name": b.get("name") or "tool",
                                   "input": b.get("input")}])
        elif t in ("tool_result", "web_search_tool_result"):
            out.append({"kind": "result", "id": b.get("tool_use_id"), "error": bool(b.get("is_error")),
                        "text": _output(b.get("content"))})
        elif t in ("image", "input_image"):
            out.append({"kind": "note", "name": "image", "text": "[image]"})
    return out
