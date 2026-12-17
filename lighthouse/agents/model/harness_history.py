"""Harness boundaries within a stable Lighthouse channel."""

import json
import sqlite3
from typing import NamedTuple, Optional

from . import event_types


class Boundary(NamedTuple):
    row: int
    source: str
    target: str
    final_reply: tuple[str, ...]


def marker_row(conn: sqlite3.Connection, channel: str, event_id: Optional[str]) -> Optional[int]:
    if event_id is None:
        return 0
    row = conn.execute("SELECT row_id FROM events WHERE ifnull(p_channel, '') = ? AND event_id = ?",
                       (channel, event_id)).fetchone()
    return row[0] if row else None


def boundaries(conn: sqlite3.Connection, channel: str) -> list[Boundary]:
    """The harness changes recorded for this channel, oldest first."""
    try:
        return [Boundary(row, data["switched_from"], data["harness"], tuple(text for text in data.get("final_reply", ()) if isinstance(text, str)))
                for row, payload in conn.execute(
            "SELECT e.row_id, e.payload_json FROM events e "
            "WHERE e.event_type_id = (SELECT event_type_id FROM event_types WHERE name = 'harness') "
            "AND ifnull(e.p_channel, '') = ? AND json_extract(e.payload_json, '$.switched_from') IS NOT NULL "
            "ORDER BY e.row_id", (channel,)) for data in (json.loads(payload),)
                if isinstance(data.get("switched_from"), str) and isinstance(data.get("harness"), str)]
    except sqlite3.OperationalError:
        return []


def harness_at(switches: list[Boundary], row: int, fallback: Optional[str]) -> Optional[str]:
    for switch in reversed(switches):
        if row >= switch.row:
            return switch.target
    return switches[0].source if switches else fallback


def final_reply(conn: sqlite3.Connection, channel: str, after: int) -> list[str]:
    """The latest answer's words that exist only as streamed reply records."""
    try:
        answered = conn.execute(
            "SELECT e.p_answer_id FROM events e WHERE ifnull(e.p_channel, '') = ? AND e.row_id > ? "
            "AND e.event_type_id = (SELECT event_type_id FROM event_types WHERE name = 'reply_end') "
            "ORDER BY e.row_id DESC LIMIT 1", (channel, after)).fetchone()
        if not answered:
            return []
        return [text for (text,) in conn.execute(
            "SELECT json_extract(p.payload_json, '$.text') FROM events p WHERE ifnull(p.p_channel, '') = ? "
            "AND p.p_answer_id = ? AND p.row_id > ? "
            "AND p.event_type_id = (SELECT event_type_id FROM event_types WHERE name = 'reply_part') "
            "AND json_extract(p.payload_json, '$.type') = 'agent_message' "
            "AND NOT EXISTS (SELECT 1 FROM events e WHERE ifnull(e.p_channel, '') = ? AND e.row_id > p.row_id "
            "AND e.event_type_id = (SELECT event_type_id FROM event_types WHERE name = 'agent_message') "
            "AND e.text = json_extract(p.payload_json, '$.text')) ORDER BY p.row_id",
            (channel, answered[0], after, channel)) if isinstance(text, str) and text.strip()]
    except sqlite3.OperationalError:
        return []


PORTABLE = "Earlier conversation"
CONTINUE = ("Continue the current task from the conversation history provided by Lighthouse. "
            "Use the recorded outcomes of tools that already ran.")


_LABELS = {
    event_types.USER_MESSAGE: "User",
    event_types.AGENT_MESSAGE: "Assistant",
    event_types.TOOL_CALL: "Earlier tool call",
    event_types.TOOL_OUTPUT: "Earlier tool result",
}


def portable_text(event_type: str, text: Optional[str]) -> Optional[str]:
    """Only human-readable conversation crosses a native session boundary."""
    label = _LABELS.get(event_type)
    if not label or not text or not text.strip():
        return None
    return f"{label}: {text}"
