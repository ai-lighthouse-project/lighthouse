"""The log as the agent layer reads it -- every part (DESIGN.md, "As built (22.4a)": the store's log.py until then,
shared since, as db.py is): the names it gives the log's rows -- the
records, which are no conversation (the hooks', the harness's record's, the platform's, the runtime's, the apps'), the
channel's column, the conditions on a row that SQL is made of -- and what any read of ag's tables needs: a column's or
a table's presence, a row's time and payload, an event's readable words. Core's log is the file (lighthouse/core/log/);
these are the agent layer's words for its rows.

    CHANNEL, RECORDS, APP_RECORDS, TOLD          the channel's column; the records' types; what is told an agent
    NOT_RECORD, BY_CHANNEL, TOLD_SQL, kept(tables, alias)
                                                 SQL: an event of the conversation; a channel's records by type on its
                                                 own index; what is told; an event not taken back (`_withdrawn`)
    type_index(conn)                             " INDEXED BY ..." for a read of one channel's events of a type, where
                                                 the log has its index of them (step 39); "" where it has not yet
    columns(conn, table), tables(conn), channels_kept(conn), file_of(conn)
    seconds(value), parsed(raw), readable(payload_json)
    NOTHING_YET, HOME_SOURCE, say(line)          what a view says of a group with nothing stored; the home's one
                                                 database as a source; a line in the platform's log, once a minute
    NotSaved, keep_local(records), local_records(channel)
                                                 a copy's own local sessions' records, kept on this machine first
                                                 (execution/runtime/local_records.py): the error of one an action
                                                 waited for; the agent service's, kept here by its process; and it,
                                                 where `channel` is such a session -- else None: the path it had
"""


import json
import sqlite3
import sys
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Mapping, Optional, Set, cast

from lighthouse.agents.model import event_types


CHANNEL = "p_channel"          # the channel property's column (the policies' toolkit's properties.py)
# A channel's events and reads are found by ifnull(CHANNEL, '') = ?, as ag's indexes on them have it (schema.index):
# by the bare column, SQLite cannot use them and reads every event of the group.


#: The events a harness's hook records of a session besides its conversation, the harness's record's, the runtime's,
#: coordination's and the platform's of what it did: read for what they say, never shown as the conversation (the
#: catalog's RECORDS: lighthouse/agents/model/event_types.py; "folder" and "filed", the application's records of its list's
#: folders, in the log until step 21's home move -- application_layer/server/folders/kept.py).
RECORDS = event_types.RECORDS
#: The apps' records: the app host's own of their instances and agents (the catalog's APP_RECORDS; the application's
#: lighthouse_app names the same, its HOST_RECORDS: tests/test_platform_views_home.py checks they agree) -- and each app's
#: own types, named `<app>.<what>`: records like the harness's, never the conversation.
APP_RECORDS = event_types.APP_RECORDS
#: SQL: an event (`e`) that is the conversation, not a record.
NOT_RECORD = ("e.event_type_id NOT IN (SELECT event_type_id FROM event_types WHERE name IN ("
              + ", ".join(f"'{t}'" for t in RECORDS + APP_RECORDS) + ") OR instr(name, '.') > 0)")
#: SQL: an event (`e`) joined to its type (`t`) for one channel's records of a type, SQLite kept on the channel's index
#: (events_id) by the `+`. Joined on e.event_type_id itself it searches by type, through every channel's records newer
#: than the row asked for -- once per actor, so the list slowed with every record in the group.
BY_CHANNEL = "t.event_type_id = +e.event_type_id"
#: What the agent is told, not what it says or is asked: an app's or a stream's message (`context_stream`), a change of
#: its environment (`environment_update`) -- kept in its channel until a model call of it carries them.
TOLD = event_types.TOLD
TOLD_SQL = ", ".join(f"'{t}'" for t in TOLD)


#: The log's index of each channel's events by type (core's schema.CONVERSATION_TYPE_INDEX over the channel, the log's
#: one identifying property), as made: what `type_index` looks for.
TYPE_INDEX_SQL = f"ON events (ifnull({CHANNEL}, ''), event_type_id, row_id)"


def type_index(conn: sqlite3.Connection) -> str:
    """" INDEXED BY events_conversation_type" -- the log's index of each channel's events by type, then by row (step 39)
    -- for a read of one channel's events of one type (`ifnull(e.p_channel, '') = ? AND e.event_type_id = ?`, a range
    of rows after): named, so that a read that cannot use it fails, never reads every row unseen. "" where the log has
    no such index (one the log service has not given it yet: its first commit since does), or one over other
    properties too: the read as it was before it, then."""
    from lighthouse.core.log import schema
    found = conn.execute(f"SELECT sql FROM {schema.where(conn)}.sqlite_master WHERE type = 'index' AND name = ?",
                         (schema.CONVERSATION_TYPE_INDEX,)).fetchone()
    if found is None or not str(found[0]).endswith(TYPE_INDEX_SQL):
        return ""
    return f" INDEXED BY {schema.CONVERSATION_TYPE_INDEX}"


def columns(conn: sqlite3.Connection, table: str) -> Set[str]:
    return {str(r[1]) for r in conn.execute(f"PRAGMA table_info({table})")}


#: What an actor's views answer before its group has stored anything: ag adds the channel's column
#: with the first event, so a group made (`ag new`) whose first session has sent nothing has none.
NOTHING_YET = {"error": "Nothing stored yet. The session hasn't sent a message through ag."}


def channels_kept(conn: sqlite3.Connection) -> bool:
    return CHANNEL in columns(conn, "events")


def tables(conn: sqlite3.Connection) -> Set[str]:
    """The tables of the log and of the context side's database attached to it (core's query library's `tables`)."""
    from lighthouse.core.log import query
    return {str(t) for t in query.tables(conn)}


def seconds(value: Any) -> Optional[float]:
    """Seconds since the epoch, from an ISO time or a number; None if neither."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp.timestamp()


def file_of(conn: sqlite3.Connection) -> str:
    return str(conn.execute("PRAGMA database_list").fetchone()[2])


HOME_SOURCE = ""                     # the home's one database, as lighthouse/agents/knowledge/state/tail.py names it
_SAID: Dict[str, float] = {}                         # a line said -> when: each said at most once a minute


def say(line: str) -> None:
    if time.time() - _SAID.get(line, 0.0) >= 60.0:
        _SAID[line] = time.time()
        print(f"platform: {line}", file=sys.stderr, flush=True)


def obj(value: Any) -> Dict[str, Any]:
    """`value` where it is a JSON object, else {}: a record's or a call's part read as one."""
    return cast(Dict[str, Any], value) if isinstance(value, dict) else {}


def parsed(raw: Any) -> Optional[Dict[str, Any]]:
    """A payload's JSON read: the object it holds; None for none, or not an object."""
    try:
        got: Any = json.loads(raw) if raw else None
    except ValueError:
        return None
    return cast(Dict[str, Any], got) if isinstance(got, dict) else None


def kept(tables: Set[str], alias: str = "e") -> str:
    """A condition on the events row `alias`: not one the harness took back (ag's `_withdrawn`: stored for a call it
    hung up on, and not sent again -- Claude Code put the user's message back in its input box). Nothing for a file
    from before ag kept them."""
    return f" AND {alias}.row_id NOT IN (SELECT row_id FROM _withdrawn)" if "_withdrawn" in tables else ""


def readable(payload_json: Optional[str]) -> str:
    """The words in an event's payload, for one ag stores no text for (reasoning, an empty
    message): the text and thinking of its content blocks (pi's, Claude Code's), a codex
    item's summary or content; the payload itself when there are none; "" for none at all."""
    try:
        p: Any = json.loads(payload_json) if payload_json else None
    except ValueError:
        return payload_json or ""
    if not isinstance(p, dict):
        return payload_json or ""
    got: Dict[str, Any] = cast(Dict[str, Any], p)
    words: List[str] = []
    for key in ("content", "summary", "parts"):
        blocks: List[Any] = got.get(key) or [] if isinstance(got.get(key), list) else []
        for block in blocks:
            if isinstance(block, dict):
                b = cast(Dict[str, Any], block)
                words += [b[k] for k in ("text", "thinking") if isinstance(b.get(k), str) and b[k].strip()]
    if words:
        return "\n\n".join(words)
    has_blocks = any(isinstance(got.get(k), list) for k in ("content", "summary", "parts"))
    return "" if has_blocks else payload_json or ""


class NotSaved(RuntimeError):
    """A record an action waits for was not committed on this machine, in plain words: the action is not taken.
    `uncertain`: it was sent and its answer not had -- it may be stored all the same."""

    def __init__(self, why: str, uncertain: bool = False):
        super().__init__(why)
        self.uncertain = uncertain


class SavedAfterWait(RuntimeError):
    """The record was acknowledged, but permission to perform its follow-up action has expired."""


_local_records: Any = None


def keep_local(records: Any) -> Any:
    """The copy's local records from now on (execution/runtime/local_records.py's LocalRecords; None: none) -- the
    agent service's process's to say, as it starts and stops -> what was kept before."""
    global _local_records
    was, _local_records = _local_records, records
    return was


def local_records(channel: Optional[str]) -> Any:
    """The copy's local records, where `channel` is a session this instance runs on this machine; else None."""
    kept = _local_records
    return kept if kept is not None and channel and kept.applies(channel) else None


def check_discard(channel: str) -> None:
    """Refuse to drive a session while an unresolved discard fences it."""
    kept = _local_records
    if kept is None:
        return
    try:
        pending = kept.discard_pending(channel)
    except (OSError, sqlite3.Error) as exc:
        raise NotSaved(f"Lighthouse could not check for a pending discard ({exc})") from None
    if pending:
        raise NotSaved("This session's discard still waits for confirmation from the server.")


def insert_local(group: str, events: List[Dict[str, Any]], properties: Dict[str, Any]) -> List[Optional[int]]:
    """Commit runtime events to this copy's writable history and its replication queue."""
    from lighthouse.agents.protocols import context_client
    from lighthouse.core import home
    from lighthouse.utils import rpc
    try:
        client = context_client.connect(home.context_socket(home.HOME), name="runtime records")
        try:
            inserted = cast(Mapping[str, object], client.insert(group, events, properties=properties))
            # This caller requires the acknowledgment field. Indexing preserves a missing row list as a KeyError.
            return cast(List[Optional[int]], inserted["rows"])
        finally:
            client.rpc.close()
    except rpc.Error as exc:
        raise RuntimeError(str(exc)) from exc
