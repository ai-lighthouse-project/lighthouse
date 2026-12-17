"""A group's events across its agents (the view, DESIGN.md "Step 19b"): what a reader of a group's whole history reads --
its events light, after a row; those whose words hold a query; the rows picked, whole -- general facts, laid out by no
one here (Chat's History view lays them out itself: apps/chat/backend/src/history/).

    events(group, agent, after, limit, preview)
                                the group's events after row `after` (the agent's alone, with one), oldest first,
                                `limit` at most (`more`: there are others after): each one's row, agent, type, tokens,
                                time and the first `preview` characters of its words, its spaces made one -- a user
                                message's as ag cleaned it, where it has, its harness's wrapper taken off; a tool call's,
                                its line (calls.py's `label`)
    find(group, query, agent, around, limit)
                                the events whose words hold `query` (any case; its spaces at either end aside), oldest
                                first, `limit` at most: each one's row and its words around the first match, `around`
                                characters either side -- its stored JSON's, where only that holds it
    rows(rows)                  the rows a request picks, sorted, each once: each given as a row, or a run as [first,
                                last]; Refused for none, or more than MOST_ROWS
    stored(group, rows)         the picked events as stored, each payload parsed
    picked(group, rows)         the picked events whole, each in parts (as parts.py's `event_parts` reads one), and of
                                each agent among them its working directory (its newest model call's) and the rows of
                                all its user messages

A group's events are its database's every channel's (a group with a database of its own), else, in the home's one
database, those of the agents whose latest `group` record names it (placement.py's `members`); a conversation's, never a
record (the hook's, the harness's, the platform's, the runtime's, an app's). A group with no database: {"error"}, as
the other reads of events answer it (log.py's NOTHING_YET where it has stored nothing yet)."""

import sqlite3
import json
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from lighthouse.agents.execution import harnesses
from lighthouse.agents.knowledge.agents import agent_records
from lighthouse.agents import log as agent_log
from lighthouse.agents.knowledge.agents import placement
from lighthouse.agents.knowledge.history import parts as view_parts
from lighthouse.agents.model.errors import Refused
from lighthouse.agents import db as store
from lighthouse.agents.model.agent import GroupId
from lighthouse.agents.model.plain import as_list

from lighthouse.agents.knowledge.history import calls as readings

CHANNEL = agent_log.CHANNEL
PREVIEW = 300               # the characters of an event's words `events` carries, unless asked otherwise
LIMIT = 5000                # the most events `events` returns at once, unless asked otherwise
FIND_LIMIT = 2000           # the most events `find` returns, unless asked otherwise
AROUND = 90                 # the characters `find` keeps on either side of a match, unless asked otherwise
MOST_ROWS = 200_000         # the most rows one request may pick


def which_rows(conn: sqlite3.Connection, group: GroupId, agent: Optional[str], column: str = f"e.{CHANNEL}") -> Tuple[str, List[Any]]:
    """(" AND ...", its args): the named agent's rows alone; with none, in the home's one database, the group's
    (data.members) -- ("", []) for every channel of a database the group has to itself."""
    if agent is not None:
        return f" AND ifnull({column}, '') = ?", [agent]
    mine = placement.members(conn, group)
    if mine is None:
        return "", []
    return f" AND ifnull({column}, '') IN ({', '.join('?' * len(mine))})", sorted(mine)


def _no_database(group: GroupId) -> Dict[str, Any]:
    return {"error": f"no database for gatherer {group!r}"}


# ---------------------------------------------------------------- light, after a row

def _call_label(payload: Optional[str], text: Optional[str], cwd: str, harness: Optional[str], preview: int) -> str:
    """A tool call in a line, as calls.py's `label` makes it of each call in it -- a chat_say call, the agent's message
    (parts.py, one a script makes too): its words; "" when the event holds no call."""
    labels = [readings.label(p, cwd) if p.get("kind") == "call" else " ".join((p.get("text") or "").split())
              for p in view_parts.parts("tool_call", payload, text, chars=None, harness=harness)
              if p.get("kind") in ("call", "text")]
    return "; ".join(x for x in labels if x)[:preview]


def _preview(text: Optional[str], payload: Optional[str], preview: int) -> str:
    words = text if text else agent_log.readable(payload)
    return " ".join((words or "").split())[:preview]


def events(group: GroupId, agent: Optional[str] = None, after: int = 0, limit: int = LIMIT,
           preview: int = PREVIEW) -> Dict[str, Any]:
    """{events: [{row_id, channel, type, tokens, at, text}], more} (module doc), or {"error"}."""
    conn = store.group_db(group)
    if conn is None:
        return _no_database(group)
    try:
        if not agent_log.channels_kept(conn):
            return dict(agent_log.NOTHING_YET)
        limit, preview = max(1, int(limit)), max(0, int(preview))
        which, mine = which_rows(conn, group, agent)
        where, args = f"e.row_id > ? AND e.{CHANNEL} IS NOT NULL AND {agent_log.NOT_RECORD}{which}", [after, *mine]
        # a user message as ag stored it cleaned -- the harness's wrapper around it taken off -- where it has
        cleaned = "cleaned_messages" in agent_log.tables(conn)
        words = "coalesce(c.text, e.text)" if cleaned else "e.text"
        rows = conn.execute(
            f"SELECT e.row_id, e.{CHANNEL} AS ch, t.name AS type, e.tokens, e.inserted_at, substr({words}, 1, {preview * 2}) AS text, "
            f"CASE WHEN e.text IS NULL OR e.text = '' OR t.name = 'tool_call' THEN e.payload_json END AS payload FROM events e "
            f"LEFT JOIN event_types t ON t.event_type_id = e.event_type_id "
            f"{'LEFT JOIN cleaned_messages c ON c.row_id = e.row_id' if cleaned else ''} WHERE {where} ORDER BY e.row_id LIMIT ?",
            (*args, limit + 1)).fetchall()
        cwd = {}
        if "p_cwd" in agent_log.columns(conn, "_reads") and CHANNEL in agent_log.columns(conn, "_reads"):
            cwd = dict(conn.execute(f"SELECT {CHANNEL}, p_cwd FROM _reads WHERE read_id IN "
                                    f"(SELECT max(read_id) FROM _reads WHERE p_cwd IS NOT NULL GROUP BY {CHANNEL})"))
        harnesses_of = {ch: agent_records.harness_in(conn, ch) for ch in {r["ch"] for r in rows[:limit] if r["type"] == "tool_call"}}
        out = [{"row_id": r["row_id"], "channel": r["ch"], "type": r["type"] or "?", "tokens": r["tokens"] or 0,
                "at": agent_log.seconds(r["inserted_at"]),
                "text": (_call_label(r["payload"], r["text"], cwd.get(r["ch"]) or "", harnesses_of.get(r["ch"]), preview)
                         if r["type"] == "tool_call" else "")
                or _preview(harnesses.words(r["text"])[1] if r["type"] == "user_message" and r["text"] else r["text"],
                            r["payload"], preview)}
               for r in rows[:limit]]
        return {"events": out, "more": len(rows) > limit}
    finally:
        conn.close()


# ---------------------------------------------------------------- found by their words

def find(group: GroupId, query: str, agent: Optional[str] = None, around: int = AROUND,
         limit: int = FIND_LIMIT) -> Dict[str, Any]:
    """{hits: [{row_id, text, before, after}], more} (module doc): `text` the words around the first match, `before`
    and `after` whether its words go on before and after it; or {"error"}."""
    q = (query or "").strip()
    if not q:
        return {"hits": [], "more": False}
    conn = store.group_db(group)
    if conn is None:
        return _no_database(group)
    try:
        if not agent_log.channels_kept(conn):
            return {"hits": [], "more": False}
        limit, around = max(1, int(limit)), max(0, int(around))
        like = "%" + re.sub(r"([\\%_])", r"\\\1", q) + "%"
        words = "CASE WHEN e.text IS NULL OR e.text = '' THEN e.payload_json ELSE e.text END"
        which, mine = which_rows(conn, group, agent)
        where, args = f"e.{CHANNEL} IS NOT NULL AND {agent_log.NOT_RECORD} AND {words} LIKE ? ESCAPE '\\'{which}", [like, *mine]
        rows = conn.execute(f"SELECT e.row_id, e.text, e.payload_json FROM events e WHERE {where} ORDER BY e.row_id LIMIT ?",
                            (*args, limit + 1)).fetchall()
        hits: List[Dict[str, Any]] = []
        for r in rows[:limit]:
            words = r["text"] if r["text"] else agent_log.readable(r["payload_json"]) or r["payload_json"] or ""
            at = words.lower().find(q.lower())
            if at < 0:                           # the match is in the payload's JSON, not its words
                words, at = r["payload_json"] or "", (r["payload_json"] or "").lower().find(q.lower())
            start, end = max(0, at - around), at + len(q) + around
            hits.append({"row_id": r["row_id"], "text": words[start:end], "before": start > 0, "after": end < len(words)})
        return {"hits": hits, "more": len(rows) > limit}
    finally:
        conn.close()


# ---------------------------------------------------------------- the rows picked, whole

def rows(picked: Any) -> List[int]:
    """The rows picked, sorted, each once: given each as a number, or a run of them as [first, last]. Refused: none,
    one not a row, more than MOST_ROWS."""
    got: Set[int] = set()
    n = 0
    given: List[Any] = as_list(picked) or []
    for r in given:
        try:
            one: Any = r                             # (read as it was given: a row, or a run [first, last])
            pair = as_list(one)
            a, b = (int(pair[0]), int(pair[1])) if pair is not None and len(pair) == 2 else (int(one), int(one))
        except (TypeError, ValueError):
            raise Refused("rows are the events' row numbers, or [first, last] runs of them") from None
        n += max(0, b - a + 1)
        if n > MOST_ROWS:                        # before a run is counted out, however long it says it is
            raise Refused(f"at most {MOST_ROWS:,} events at once")
        got.update(range(a, b + 1))
    if not got:
        raise Refused("nothing picked. Pick some of the history first.")
    return sorted(got)


def runs(rows: List[int]) -> List[List[int]]:
    """Sorted rows as [first, last] runs of consecutive ones."""
    out: List[List[int]] = []
    for r in rows:
        if out and r == out[-1][1] + 1:
            out[-1][1] = r
        else:
            out.append([r, r])
    return out


def _fetch(conn: sqlite3.Connection, rows: List[int]) -> List[Any]:
    """The events with these rows that belong to a channel, as stored, oldest first."""
    got: List[Any] = []
    for i in range(0, len(rows), 900):                       # SQLite's limit on the ?s of one statement
        chunk = rows[i:i + 900]
        got += conn.execute(
            f"SELECT e.row_id, e.{CHANNEL} AS ch, t.name AS type, e.tokens, e.text, e.payload_json, e.inserted_at "
            f"FROM events e LEFT JOIN event_types t ON t.event_type_id = e.event_type_id "
            f"WHERE e.row_id IN ({', '.join('?' * len(chunk))}) AND e.{CHANNEL} IS NOT NULL", chunk).fetchall()
    return sorted(got, key=lambda r: r["row_id"])


def stored(group: GroupId, picked: Any) -> List[Dict[str, Any]]:
    """The events picked as stored, oldest first: each one's row_id, channel, type, at (as stored), tokens, text and
    payload (parsed, where it parses). Refused: none picked (`rows`), no database."""
    wanted = rows(picked)
    conn = store.group_db(group)
    if conn is None:
        raise Refused(f"no database for gatherer {group!r}")
    try:
        got = _fetch(conn, wanted)
    finally:
        conn.close()
    events: List[Dict[str, Any]] = []
    for r in got:
        try:
            payload = json.loads(r["payload_json"]) if r["payload_json"] else None
        except ValueError:
            payload = r["payload_json"]
        events.append({"row_id": r["row_id"], "channel": r["ch"], "type": r["type"], "at": r["inserted_at"],
                       "tokens": r["tokens"], "text": r["text"], "payload": payload})
    return events


def picked(group: GroupId, picked_rows: Any) -> Dict[str, Any]:
    """{rows, events, agents}: the rows picked as [first, last] runs (`rows`, `runs`); the events of them that are an
    agent's, oldest first, whole -- {row_id, channel, type, tokens, at (seconds), parts (parts.py's `parts`, nothing
    clipped)}; and of each of their agents {cwd: its working directory, as its newest model call had it (None: not
    known), user_messages: the rows of all its user messages, oldest first}. Refused: none picked, no database, nothing
    stored yet, none of the rows an agent's of this database."""
    wanted = rows(picked_rows)
    conn = store.group_db(group)
    if conn is None:
        raise Refused(f"no database for gatherer {group!r}")
    try:
        if not agent_log.channels_kept(conn):
            raise Refused("nothing stored yet in this gatherer")
        got = _fetch(conn, wanted)
        if not got:
            raise Refused("none of the rows picked is in this gatherer")
        channels = list(dict.fromkeys(r["ch"] for r in got))
        reads = agent_log.columns(conn, "_reads")
        agents = {}
        for ch in channels:
            cwd = None
            if CHANNEL in reads and "p_cwd" in reads:
                had = conn.execute(f"SELECT p_cwd FROM _reads WHERE ifnull({CHANNEL}, '') = ? AND p_cwd IS NOT NULL "
                                   "ORDER BY read_id DESC LIMIT 1", (ch,)).fetchone()
                cwd = had[0] if had else None
            asked = [x[0] for x in conn.execute(
                f"SELECT e.row_id FROM events e JOIN event_types t ON t.event_type_id = e.event_type_id "
                f"WHERE ifnull(e.{CHANNEL}, '') = ? AND t.name = 'user_message' ORDER BY e.row_id", (ch,))]
            agents[ch] = {"cwd": cwd, "user_messages": asked}
    finally:
        conn.close()
    events = [{"row_id": r["row_id"], "channel": r["ch"], "type": r["type"], "tokens": r["tokens"],
               "at": agent_log.seconds(r["inserted_at"]),
               "parts": view_parts.parts(r["type"] or "?", r["payload_json"], r["text"], chars=None)} for r in got]
    return {"rows": runs(wanted), "events": events, "agents": agents}
