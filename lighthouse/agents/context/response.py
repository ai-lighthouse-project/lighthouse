"""Project a policy's selected context into the events returned to a harness.

The response applies the requesting channel's harness switches to selected rows
from that channel. Selection, budgeting, and read logging belong to the manager.
"""

import json
from typing import List, Optional

from lighthouse.agents.model.harness_history import PORTABLE, boundaries, portable_text
from .interface import AG, is_ag
from .interface.policy import Context
from .store import events as event_store


def as_events(conn, ctx: Context, made_ids: bool = True, opened: Optional[int] = None,
              *, properties: Optional[dict] = None) -> List[dict]:
    """A context as the server answers it: a stored event as it was given, `{"type", "id",
    "payload"}`, with its size as stored (`tokens`) and whether that is the provider's count
    (`counted`) -- and, when the context switched to its basis at the row `opened`
    (`reads.basis_opened`), `before_basis` on an event from before that row and `opens_basis` on
    that row's; the policy's own message an `ag` message, `{"type": "ag", "name", "text"}`, with
    its `made_id` (unless `made_ids` is false: an id a read-only read made names nothing)."""
    channel = (properties or {}).get("channel")
    switches = boundaries(conn, channel) if channel else []
    switch = switches[-1] if switches else None
    ids = sorted({r.row_id for r in ctx.refs if r.row_id is not None})
    # Use the same batched lookup for native and portable history. Groups without a switch
    # need neither the event's text nor its channel column.
    extra = ", e.p_channel, e.text" if switch else ", NULL, NULL"
    has_preamble = switch and switch.target == "codex" and any(
        col[1] == "p_native_preamble" for col in conn.execute("PRAGMA table_info(events)"))
    extra += ", e.p_native_preamble" if has_preamble else ", NULL"
    rows = {row: (name, event_id, payload, tokens, counted, event_channel, words, native_preamble)
            for row, name, event_id, payload, tokens, counted, event_channel, words, native_preamble in conn.execute(
                f"SELECT e.row_id, t.name, e.event_id, e.payload_json, e.tokens, e.counted{extra} "
                f"FROM {event_store.EVENT_ROWS} WHERE e.row_id IN (SELECT value FROM json_each(?))",
                (json.dumps(ids),))} if ids else {}
    replies = iter(boundary for boundary in switches if boundary.final_reply)
    pending = next(replies, None)
    out = []
    for item, ref in zip(ctx.items, ctx.refs):
        while pending is not None and ref.row_id is not None and pending.row < ref.row_id:
            out.extend({"type": AG, "name": PORTABLE, "text": f"Assistant: {text}"}
                       for text in pending.final_reply)
            pending = next(replies, None)
        if ref.row_id in rows:
            name, event_id, payload, tokens, counted, event_channel, words, native_preamble = rows[ref.row_id]
            if switch and ref.row_id < switch.row and event_channel == channel:
                text = portable_text(name, words)
                if text:
                    out.append({"type": AG, "name": PORTABLE, "text": text})
                continue
            event = {"type": name, "id": event_id, "payload": json.loads(payload), "tokens": tokens,
                     "counted": counted == 1}
            if native_preamble:
                event["properties"] = {"native_preamble": native_preamble}
            if opened is not None and ref.row_id <= opened:
                event["before_basis" if ref.row_id < opened else "opens_basis"] = True
            out.append(event)
        elif is_ag(item):
            ag = {"type": AG, "name": item.get("name"), "text": item["text"]}
            out.append(dict(ag, made_id=ref.made_id) if made_ids else ag)
    if switch and switch.target == "codex":
        # A read can select a previous session's preamble, removed above. Let the
        # receiving adaptor restore its live request's setup before the history.
        if not out:
            return [{"type": "context", "after_harness_switch": True}]
        out[0]["after_harness_switch"] = True
    return out
