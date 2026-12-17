"""The log's events in row order, after a row: what `state` follows (lighthouse/agents/knowledge/state/follow.py) -- read
as the view reads ag's tables, each database opened read-only.

    sources()                  the databases the home's events are in: [source] -- "" for the home's one database
                               (ag's `merged`), else each group's own, by its name (groups.py's `group_names`)
    opened(source)             one of them, read-only; None while it has no database
    newest_row(conn)           the newest row it holds (0: none)
    events_after(conn, after, limit, channels)
                               its events after row `after`, oldest first, `limit` at most -- of `channels` alone, if
                               given -- each the model's Event, as `state`'s `step` takes it: its row, type, at, agent,
                               payload, text, and of its properties `read_id`, `answer_id` and `hand_back` (whether a
                               user message is a background agent's report) -- NO_PROPERTIES where it has none of them

Only what `step` reads of each is read: the payload of the types whose payload it reads (PAYLOADS), the kind and the
harness of a model call, the type of an answer's part, a user message's words (clipped) and whether it is a background
agent's report, a delivery's words (clipped, as a user message's), its send's id and its sender's `from` and `by_user`,
and the send's id and row a message was stored as (`chat_stored`) -- never a tool's output or what was read into a
call.
"""

import sqlite3
from typing import List, Optional, Sequence

from lighthouse.core import home as paths
from lighthouse.agents import db as store

from lighthouse.agents.organization import members as store_groups
from lighthouse.agents import log as agent_log
from lighthouse.core.log import query  # the log's read schema: direct reads (step 19)
from lighthouse.agents.model import event_types
from lighthouse.agents.model.event import NO_PROPERTIES, Event

HOME_SOURCE = ""
#: The types whose payload `step` reads whole: the records of the hook and of the harness's record, the platform's
#: actions and the runtime's facts.
PAYLOADS = (event_types.REPLY_END, event_types.CALL_FAILED, event_types.RECAP, event_types.SESSION_FILE,
            event_types.MESSAGE_QUEUED, event_types.MESSAGE_SENT, event_types.MESSAGE_WITHDRAWN,
            event_types.ASKED, event_types.ASK_SETTLED, event_types.TURN_STOPPED, event_types.TASK_STARTED,
            event_types.TASK_ENDED, event_types.TASK_ACTIVITY, event_types.CHAT_SENT,
            event_types.ANSWER_GIVEN, event_types.NOTICE_DISMISSED, event_types.TERMINAL_INPUT,
            event_types.SESSION_MADE, event_types.SESSION_STATE, event_types.SESSION_DISCARDED, event_types.TODOS,
            event_types.BROWSER_NOTIFICATION)
WORDS_CHARS = 600
HAND_BACK = "%[Subagent hand-back]%"     # a background agent's report, which comes as a user message (home_index.py's)


def sources() -> List[str]:
    """The databases the home's events are in (module doc)."""
    return [HOME_SOURCE] if paths.merged() else store_groups.group_names()


def opened(source: str) -> Optional[sqlite3.Connection]:
    """The source's database, read-only; None while there is none."""
    return store.group_db(source or "home")


def newest_row(conn: sqlite3.Connection) -> int:
    if "events" not in agent_log.tables(conn):
        return 0
    return query.high_water(conn)


def events_after(conn: sqlite3.Connection, after: int, limit: int,
                 channels: Optional[Sequence[str]] = None, near: bool = False,
                 upto: Optional[int] = None) -> List[Event]:
    """The events after row `after`, oldest first, `limit` at most; `channels`: theirs alone, by the channel's index
    (module doc) -- or, `near` (few rows after `after`, of every channel), by the rows' own order from there: the
    channel's index is read whole, every one of its events, whatever `after` is. To row `upto` at most (None: the
    newest). [] for a database with no channels."""
    if "events" not in agent_log.tables(conn):
        return []
    cols = agent_log.columns(conn, "events")
    if agent_log.CHANNEL not in cols:
        return []
    def column(name: str) -> str:                                     # a column an older file lacks: NULL
        return f"e.{name}" if name in cols else "NULL"
    whole = ", ".join(f"'{t}'" for t in PAYLOADS)
    theirs = tuple(channels or ())
    plus = "+" if near else ""
    mine = f" AND ifnull({plus}e.{agent_log.CHANNEL}, '') IN ({', '.join('?' * len(theirs))})" if channels is not None else ""
    if channels is not None and not theirs:
        return []
    said = f"coalesce({column('p_words')}, e.text)"
    rows = conn.execute(
        f"SELECT e.row_id, t.name, e.inserted_at, e.{agent_log.CHANNEL}, "
        f"CASE WHEN t.name IN ({whole}) THEN e.payload_json "
        f"WHEN t.name = 'reply_part' THEN json_object('type', json_extract(e.payload_json, '$.type')) "
        f"WHEN t.name = '{event_types.EXECUTOR_RAN}' THEN json_object('call', {column('p_call')}) "
        f"WHEN t.name = '{event_types.DELIVERED}' THEN json_object('text', substr(json_extract(e.payload_json, "
        f"'$.text'), 1, {WORDS_CHARS}), 'cid', json_extract(e.payload_json, '$.cid'), 'from', "
        f"json_extract(e.payload_json, '$.sender.from'), 'by_user', json_extract(e.payload_json, '$.sender.by_user')) "
        f"WHEN t.name = '{event_types.CHAT_STORED}' THEN json_object('cid', json_extract(e.payload_json, '$.cid'), "
        f"'row', json_extract(e.payload_json, '$.row')) "
        f"WHEN t.name IN ('model_call', 'harness') THEN json_object('kind', json_extract(e.payload_json, '$.kind'), "
        f"'harness', json_extract(e.payload_json, '$.harness'), 'call', json_extract(e.payload_json, '$.call')) END, "
        f"CASE WHEN t.name = 'user_message' THEN substr({said}, 1, {WORDS_CHARS}) END, "
        f"CASE WHEN t.name = 'user_message' THEN ifnull(e.text, '') LIKE ? END, "
        f"{column('p_read_id')}, {column('p_answer_id')} "
        f"FROM events e JOIN event_types t ON t.event_type_id = e.event_type_id "
        f"WHERE e.row_id > ?{' AND e.row_id <= ?' if upto is not None else ''}{mine} ORDER BY e.row_id LIMIT ?",
        (HAND_BACK, after, *([upto] if upto is not None else []), *theirs, limit)).fetchall()
    seconds, parsed = agent_log.seconds, agent_log.parsed
    return [Event(r[0], r[1], seconds(r[2]), r[3], parsed(r[4]), r[5],
                  NO_PROPERTIES if r[7] is None and r[8] is None and not r[6] else
                  {"read_id": r[7], "answer_id": r[8], "hand_back": bool(r[6])}) for r in rows]

