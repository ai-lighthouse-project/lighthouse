"""What an agent's records say beside the reducer (DESIGN.md, "Step 20b": the store's): the facts the hook records of a
session as it follows the harness's own record of it -- what an answer became, what a subagent reported, the turn
interrupted (Record) -- what the user wrote to it as it worked (`typed`), the calls Esc hung up on and what they took
back (`withdrawn_reads`, `taken_back`), the answers the platform gave what it asked, the model's replies no call has
stored yet (`replies`), and the harness it runs on (`harness_in`, `agent_harness`). What it is doing -- working, asking,
idle -- is the reducer's (knowledge/state/step.py); these are what its status and its views read in full.

Each reads a channel's newest rows of a few types: kept in memory by the database's file, and read on from the newest
row the last read saw by the rows' own order (ag only adds rows after the newest); read again by the channel's index
where the database has fewer rows than then (made again) or many more (NEWEST_NEAR); a long channel's few rows of a
type by the type's index (`by_type`). `forget_newest` lets go of what was kept (a replay that put rows in below).

    record_of(conn, channel)        Record: followed, settled(call), result(call), reports()
    facts_of(conn, channel, types, n), newest_facts(conn, channel, types, n), rows_of(conn, channel, type)
    typed(conn, channel, now)       what the user wrote as it worked, and sent between turns
    withdrawn_reads(...), taken_back(...), on_esc(...), sent_again(...), interrupts(record), newest_reads(...)
    answer_of(conn, channel), answers_given(conn), answer_given(group, channel), result_of(...), result_in(...)
    replies(conn, channel), conversation_since(conn, channel)
    typed_at(group, channel), harness_in(conn, channel), agent_harness(group, channel)
"""


import bisect
import json
import re
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from lighthouse.agents.execution import harnesses
from lighthouse.agents.execution.harnesses import Kind
from lighthouse.agents import db as store
from lighthouse.agents import log as agent_log
from lighthouse.core import home as paths
from lighthouse.core.log import query
from lighthouse.agents.model import event_types
from lighthouse.agents.model.agent import Answered, GroupId, HarnessName
from lighthouse.agents.model.agent import harness_of
from lighthouse.agents.model.records import HungUp, NewestRead, Reply, TakenBack, Typed


Fact = Tuple[str, Dict[str, Any]]       # a fact of the harness's record: its type, its payload
FactRow = Tuple[int, str, Optional[str]]   # (row_id, its type, payload_json): a fact as `newest_facts` reads it
EventRow = Tuple[Any, ...]                 # an event as `rows_of` keeps it (ROW_ID, ...)


#: A call the harness hung up on before its answer was through, as ag's hook server reports it (its HUNG_UP: nginx's
#: "client closed request"): the user stopped it (Esc) -- not a failure.
HUNG_UP = 499
#: An answer's stop reason, as the provider gives it: the turn goes on (a tool to run, a paused
#: turn, or ag's "streaming": the parts of an answer complete while the rest still streams), or is
#: over. Any other (Codex's `completed` on every answer, none) tells nothing: its last event does.
STREAMING = "streaming"
GOES_ON = {"tool_use", "pause_turn", STREAMING}
OVER = {"end_turn", "stop_sequence", "max_tokens", "refusal"}
#: What the harness's own record of a session says (its file: Claude Code's under its projects folder, codex's
#: rollout), as the hook records it while it follows the record (ag's session_files.py; harness_kit's Facts): the
#: record followed (`session_file`), then a fact per thing the record says that no model call carries.
FACTS = (event_types.SESSION_FILE, event_types.MESSAGE_QUEUED, event_types.MESSAGE_SENT, event_types.MESSAGE_WITHDRAWN,
         event_types.ASKED, event_types.ASK_SETTLED, event_types.TURN_STOPPED,
         event_types.TASK_STARTED, event_types.TASK_ENDED, event_types.TASK_ACTIVITY)
FACTS_READ = 400               # the newest of an actor's facts read for its status
#: A background task's signs of life, recorded every few seconds while its output grows: read apart from its other facts
#: (the newest ACTIVITY_READ), so that a task left running never pushes its own start, or what is asked, out of FACTS_READ.
ACTIVITY, ACTIVITY_READ = event_types.TASK_ACTIVITY, 200
MESSAGES_READ = 200            # the newest of its messages' facts read for what the user wrote as it worked
SENT_SECONDS = 30.0            # a message sent from the queue: shown as written until ag stores it, at most this long
PROMPT_SECONDS = 120.0         # one sent between turns: the same
CHAT_SECONDS = 60.0            # one sent from Chat the harness has not had: shown as pending at most this long


def replies(conn: sqlite3.Connection, channel: str, tables: Optional[Set[str]] = None) -> List[Reply]:
    """What the model answered that no call of the channel has carried back yet, oldest first, each a Reply (its answer,
    received_at, type, payload_json, text, stop): the answers recorded as they came (`reply_part`, `reply_end`) after
    the channel's newest event of the conversation -- the call that carries an answer back stores it as conversation,
    after it. `stop`: why its answer stopped (its `reply_end`'s), "streaming" while it has none; an answer that broke
    off as it streamed -- no end, and a turn's call since -- is left out."""
    out: List[Reply] = []
    if "p_answer_id" not in agent_log.columns(conn, "events"):
        return out
    # (what is told the agent -- an app's or a stream's message, a change of its environment -- is no call carrying an
    # answer back: an app telling it what the user does, after its answer, leaves the answer pending, its turn over)
    since, top = conversation_since(conn, channel)
    by = (f"e.row_id > ? AND ifnull(+e.{agent_log.CHANNEL}, '') = ?", (since, channel)) if top - since <= NEWEST_NEAR else \
        (f"ifnull(e.{agent_log.CHANNEL}, '') = ? AND e.row_id > ?", (channel, since))     # (by the rows' order where few)
    rows = conn.execute(f"SELECT e.row_id, t.name, e.inserted_at, e.payload_json, e.p_answer_id FROM events e JOIN event_types t "
                        f"ON {agent_log.BY_CHANNEL} WHERE {by[0]} AND "
                        f"t.name IN ('reply_part', 'reply_end', 'model_call') ORDER BY e.row_id", by[1]).fetchall()
    ends = {r[4]: (agent_log.parsed(r[3]) or {}).get("stop") for r in rows if r[1] == "reply_end"}
    turned = max((r[0] for r in rows if r[1] == "model_call" and (agent_log.parsed(r[3]) or {}).get("kind") == "turn"), default=0)
    last_part = {}
    for r in rows:
        if r[1] == "reply_part":
            last_part[r[4]] = r[0]
    for r in rows:
        if r[1] != "reply_part" or (r[4] not in ends and turned > last_part[r[4]]):
            continue                                 # a part of an answer that broke off: a turn's call came since
        part = agent_log.parsed(r[3]) or {}
        out.append(Reply(answer=r[4], received_at=r[2], type=part.get("type"),
                         payload_json=json.dumps(part.get("payload")), text=part.get("text"),
                         stop=ends[r[4]] if r[4] in ends else STREAMING))
    return out


_SINCE: Dict[Tuple[str, str], Tuple[int, int]] = {}   # (database, channel) -> (the newest row of the database then, its newest event of the
_SINCE_LOCK = threading.Lock()    # conversation then)
#: Rows (of every channel) a channel's newest event of the conversation is first looked for among, back from its newest
#: row by their order (`_conversation_since`): where a session at work has it. Not there, a channel of few rows is read
#: by its own index -- one with none (an actor just started) would else be looked for back to the database's first row.
SINCE_BACK = 5_000


def conversation_since(conn: sqlite3.Connection, channel: str) -> Tuple[int, int]:
    """(The channel's newest event of the conversation -- not a record, nor what is told the agent: `replies` --, the
    database's newest row): kept (in memory, by the database's file), and read on from the newest row the last read
    saw, by the rows' own order, as `_newest`; read again where the database has fewer rows than then (made again), or
    many more (NEWEST_NEAR): back by the rows' order from the channel's newest row, SINCE_BACK rows of them -- where a
    session at work has it -- then, not found there, by the channel's own index where it has few rows (NEWEST_BY_TYPE:
    an actor just started, with no conversation yet, or one long idle), never back through every channel's rows to the
    database's first; a long channel on back by the rows' order."""
    path = next((r[2] for r in conn.execute("PRAGMA database_list") if r[1] == "main"), "")
    top = query.high_water(conn)
    told = f"e.event_type_id NOT IN (SELECT event_type_id FROM event_types WHERE name IN ({agent_log.TOLD_SQL}))"
    with _SINCE_LOCK:
        held = _SINCE.get((path, channel)) if path else None
    if held is not None and held[0] <= top and top - held[0] <= NEWEST_NEAR:
        new = conn.execute(f"SELECT max(e.row_id) FROM events e WHERE e.row_id > ? AND ifnull(+e.{agent_log.CHANNEL}, '') = ? "
                           f"AND {agent_log.NOT_RECORD} AND {told}", (held[0], channel)).fetchone()[0]
        since = max(held[1], new or 0)
    else:
        newest, mine = conn.execute(f"SELECT max(row_id), count(*) FROM events WHERE ifnull({agent_log.CHANNEL}, '') = ?",
                                    (channel,)).fetchone()          # (its index alone)
        newest = newest or 0

        def back(low: int):                      # back by the rows' order from the channel's newest, down to `low`
            return conn.execute(f"SELECT e.row_id FROM events e WHERE e.row_id <= ? AND e.row_id > ? AND "
                                f"ifnull(+e.{agent_log.CHANNEL}, '') = ? AND {agent_log.NOT_RECORD} AND {told} ORDER BY e.row_id DESC "
                                f"LIMIT 1", (newest, low, channel)).fetchone()
        got = back(max(0, newest - SINCE_BACK))
        if got is None and newest > SINCE_BACK:
            if mine <= NEWEST_BY_TYPE:           # few rows of its own: each of them, by its index
                got = conn.execute(f"SELECT max(e.row_id) FROM events e WHERE ifnull(e.{agent_log.CHANNEL}, '') = ? AND "
                                   f"{agent_log.NOT_RECORD} AND {told}", (channel,)).fetchone()
                got = got if got and got[0] is not None else None
            else:
                got = back(0)
        since = got[0] if got else 0
    if path:
        with _SINCE_LOCK:
            _SINCE[(path, channel)] = (max(top, since), since)
            while len(_SINCE) > NEWEST_KEPT:
                _SINCE.pop(next(iter(_SINCE)))
    return since, top


#: (row_id, inserted_at, payload_json, p_read_id, p_kind, p_words, text): an event as `_rows_of` keeps it.
ROW_ID, ROW_AT, ROW_PAYLOAD, ROW_READ, ROW_KIND, ROW_WORDS, ROW_TEXT = range(7)
_ROWS: Dict[Tuple[str, str, str], Tuple[int, Tuple[EventRow, ...]]] = {}    # (database, channel, type) -> (the newest row of the database then, its rows)
_ROWS_LOCK = threading.Lock()


def rows_of(conn: sqlite3.Connection, channel: str, name: str) -> Tuple[EventRow, ...]:
    """Every one of the channel's events of type `name` (few of a session's: its failed calls, its user's messages),
    oldest first, each (row_id, inserted_at, payload_json, p_read_id, p_kind, p_words, text) -- NULL for a column an
    older file lacks. Kept (in memory, by the database's file), and read on from the newest row the last read saw, by
    the rows' own order, as `_newest`; read by the channel's index again where the database has fewer rows than then
    (made again), or many more (NEWEST_NEAR)."""
    cols = agent_log.columns(conn, "events")

    def col(c: str) -> str:
        return f"e.{c}" if c in cols else "NULL"
    path = next((r[2] for r in conn.execute("PRAGMA database_list") if r[1] == "main"), "")
    top = query.high_water(conn)
    key = (path, channel, name)
    with _ROWS_LOCK:
        held = _ROWS.get(key) if path else None
    sel = (f"SELECT e.row_id, e.inserted_at, e.payload_json, {col('p_read_id')}, {col('p_kind')}, {col('p_words')}, "
           f"e.text FROM events e JOIN event_types t ON {agent_log.BY_CHANNEL} WHERE ")
    indexed = agent_log.type_index(conn)
    if indexed:                                    # the channel's of the type alone, by its index of them (step 39)
        tid = query.type_ids(conn, [name]).get(name)
        after = (max(held[0], held[1][-1][ROW_ID] if held[1] else 0)
                 if held is not None and held[0] <= top else None)
        by_index = (f"SELECT e.row_id, e.inserted_at, e.payload_json, {col('p_read_id')}, {col('p_kind')}, "
                    f"{col('p_words')}, e.text FROM events e{indexed} WHERE ifnull(e.{agent_log.CHANNEL}, '') = ? "
                    f"AND e.event_type_id = ?")
        if tid is None:
            rows = ()
        elif after is not None and held is not None:
            rows = held[1] + tuple(tuple(r) for r in conn.execute(
                by_index + " AND e.row_id > ? ORDER BY e.row_id", (channel, tid, after)))
        else:
            rows = tuple(tuple(r) for r in conn.execute(by_index + " ORDER BY e.row_id", (channel, tid)))
    elif held is not None and held[0] <= top and top - held[0] <= NEWEST_NEAR:
        after = max(held[0], held[1][-1][ROW_ID] if held[1] else 0)
        rows = held[1] + tuple(tuple(r) for r in conn.execute(
            sel + f"e.row_id > ? AND ifnull(+e.{agent_log.CHANNEL}, '') = ? AND t.name = ? ORDER BY e.row_id", (after, channel, name)))
    elif by_type(conn, channel, [name]):           # a long channel: its few of them by their type
        rows = tuple(tuple(r) for r in conn.execute(
            sel.replace(f"ON {agent_log.BY_CHANNEL}", "ON t.event_type_id = e.event_type_id")
            + f"t.name = ? AND ifnull(+e.{agent_log.CHANNEL}, '') = ? ORDER BY e.row_id", (name, channel)))
    else:
        rows = tuple(tuple(r) for r in conn.execute(
            sel + f"ifnull(e.{agent_log.CHANNEL}, '') = ? AND t.name = ? ORDER BY e.row_id", (channel, name)))
    if path:
        with _ROWS_LOCK:
            _ROWS.pop(key, None)
            _ROWS[key] = (top, rows)
            while len(_ROWS) > NEWEST_KEPT:
                _ROWS.pop(next(iter(_ROWS)))
    return rows


TAKEN_SECONDS = 2.0     # a call hung up on, nothing of it in Claude Code's record this long: its message taken back


def interrupts(rec: "Record") -> List[float]:
    """When Claude Code's record says the user interrupted a turn (Esc), of its newest facts."""
    return [f["at"] for t, f in rec.facts if t == "turn_stopped" and f.get("how") == "interrupted"
            and isinstance(f.get("at"), (int, float))]


#: The facts of the harness's record `on_esc` reads, besides its interrupts.
ESC_FACTS = (event_types.MESSAGE_SENT, event_types.MESSAGE_QUEUED, event_types.MESSAGE_WITHDRAWN)


def on_esc(facts: List[Fact], stops: List[float], said: str, failed_at: float, after: Optional[float],
           until: float = float("inf")) -> Tuple[bool, bool]:
    """What Claude Code's record (`facts`, oldest first, of ESC_FACTS; `stops`: when it says the user interrupted a turn)
    says of a call hung up on (Esc) whose newest row is the user's message `said`, its hang-up stored at `failed_at`:
    (kept, queued). From when it sent `said` as a turn's first message (the newest such send by the hang-up; not in its
    record: from `after`, when ag read the call) --
    kept: it says the turn was interrupted since, before it sent another and before the next call's read (`until`). It
      writes that only where it keeps the message: its answer's words had come, or a message was queued (`queued`). It
      can be before ag has read the call: an Esc as ag still read it.
    queued: a message was queued since and not taken out of its queue by the hang-up: on Esc Claude Code stops the turn,
      keeping its message, and sends the queued one at once -- before any of the answer too, where it would otherwise
      take the message back into its input box."""
    sends = [(f["at"], f.get("words") or f.get("text") or "") for t, f in facts
             if t == "message_sent" and f.get("how") == "prompt" and isinstance(f.get("at"), (int, float))]
    sent = max((at for at, w in sends if _said(w) == _said(said) and at <= failed_at), default=None)
    start = sent if sent is not None else after
    if start is None:
        return False, False
    end = min([until] + [at for at, _ in sends if at > start])
    kept = any(start <= s < end for s in stops)
    waiting: Set[Any] = set()
    for t, f in facts:
        at = f.get("at")
        if t == "message_queued" and isinstance(at, (int, float)) and start <= at <= failed_at:
            waiting.add(f.get("queued"))
        elif t == "message_withdrawn" and not (isinstance(at, (int, float)) and at > failed_at):
            waiting.discard(f.get("queued"))
    return kept, bool(waiting)


#: How many of the user's messages after a withdrawn one `sent_again` looks through: the harness sends it again with
#: its next call, so among the first few.
AGAIN_READ = 3


def sent_again(conn: sqlite3.Connection, channel: str, row: int, words: str) -> bool:
    """Whether the user's message of row `row` (its words `words`) was stored again as a newer row of the channel: the
    harness sent it again in another form (Claude Code's newline, joining it with the next message: to_events.py's
    `merged_key`), the old row left withdrawn -- among the next AGAIN_READ user messages."""
    harness = harness_in(conn, channel)
    said = {"p_kind", "p_words"} <= agent_log.columns(conn, "events")
    messages = rows_of(conn, channel, "user_message")         # (kept, read on)
    after = [m for m in messages[bisect.bisect_right([m[ROW_ID] for m in messages], row):][:AGAIN_READ]]
    for kind, w, text in ((m[ROW_KIND], m[ROW_WORDS], m[ROW_TEXT]) if said else (None, None, m[ROW_TEXT]) for m in after):
        k, w = (kind, w) if kind and w is not None else harnesses.words(text or "", harness)
        if k == Kind.USER and _said(w) == _said(words):
            return True
    return False


def withdrawn_reads(conn: sqlite3.Connection, channel: str, tables: Set[str], stops: List[float], read_id: Optional[int] = None) -> Dict[int, HungUp]:
    """The calls hung up on whose events ag withdrew (`_withdrawn`), by their read (only `read_id`'s, if given), each a
    HungUp: {said:
    the user's words of the newest user message among them that opened a turn (else None), said_row: its row, reached:
    what of the answer had reached the harness in words, as the hook server saw it relayed (its `call_failed`'s: "text",
    "tool", "nothing"; None from a hook before it said), kept: its text had, a message was queued since it sent `said`
    and waited at the hang-up (`queued`), or Claude Code's record says the turn was interrupted (`stops`: when) before
    the next call's read -- since it sent `said` (`on_esc`), else once the call had gone to the model (its read done) --,
    queued: as `on_esc` says, again: the harness sent `said` again as a newer row (`sent_again`), failed: the hook has
    stored how the call failed (its `call_failed`) -- until then, which it writes just after it withdraws, what it
    reached is not known, and nothing of it taken back}.
    The hook withdraws a call's events on any Esc, those it stored again (the turns before, sent with it) among them.
    Claude Code keeps them all -- and records the turn interrupted -- once some of the answer's words had come, or with a
    message queued; before, it takes the user's message back into its input box (`said`; the events after it with it),
    recording nothing. A message it kept is no longer withdrawn once it sends it again as it was; sent again joined with
    the queued one after it, with the newline it adds (to_events.py's `merged_key`), ag can store it as a new row
    (`again`), the old one left withdrawn."""
    if "_withdrawn" not in tables:
        return {}
    harness = harness_in(conn, channel)
    words = "e.p_kind, e.p_words" if {"p_kind", "p_words"} <= agent_log.columns(conn, "events") else "NULL, NULL"
    out: Dict[int, HungUp] = {}
    for read, row, typ, kind, said, text in conn.execute(
            f"SELECT w.read_id, e.row_id, t.name, {words}, e.text FROM _withdrawn w CROSS JOIN events e ON e.row_id = "
            f"w.row_id JOIN event_types t ON t.event_type_id = e.event_type_id WHERE ifnull(+e.{agent_log.CHANNEL}, '') = ? AND w.read_id "
            f"{'= ?' if read_id is not None else 'IS NOT NULL'} ORDER BY e.row_id",
            (channel, *([read_id] if read_id is not None else []))):
        r = out.get(read)
        if r is None:
            r = out[read] = HungUp()
        if typ == "user_message":
            k, w = (kind, said) if kind and said is not None else harnesses.words(text or "", harness)
            if k == Kind.USER and w.strip():                 # the newest: the turns before it come first
                r.said, r.said_row = w.strip(), row
    failed_at: Dict[int, Optional[float]] = {}
    if out and "p_read_id" in agent_log.columns(conn, "events"):
        for read, raw, at in ((f[ROW_READ], f[ROW_PAYLOAD], f[ROW_AT]) for f in rows_of(conn, channel, "call_failed")
                              if f[ROW_READ] is not None and f[ROW_READ] >= min(out)):   # (kept, read on: in order)
            got = agent_log.parsed(raw) or {}
            if read in out:
                out[read].failed = True
                failed_at.setdefault(read, agent_log.seconds(at))
            if read in out and got.get("status") == HUNG_UP and got.get("reached"):
                out[read].reached = got["reached"]
                out[read].kept = got["reached"] == "text"
    if out and agent_log.CHANNEL in agent_log.columns(conn, "_reads"):
        reads = [(rid, agent_log.seconds(at)) for rid, at in conn.execute(
            f"SELECT read_id, read_at FROM _reads WHERE ifnull({agent_log.CHANNEL}, '') = ? AND read_id >= ? ORDER BY read_id",
            (channel, min(out)))]
        facts = facts_of(conn, channel, ESC_FACTS) if any(r.said for r in out.values()) else []
        for read, r in out.items():
            began = next((at for rid, at in reads if rid == read), None)
            until = next((at for rid, at in reads if rid > read), None) or float("inf")
            if r.said:
                r.again = sent_again(conn, channel, r.said_row or 0, r.said)
                kept, r.queued = on_esc(facts, stops, r.said, failed_at.get(read) or until, began, until)
                kept = kept or r.queued                      # kept, its interrupt in its record a moment later
            else:
                kept = began is not None and any(began <= s < until for s in stops)
            r.kept = r.kept or kept
    return out


def taken_back(conn: sqlite3.Connection, channel: str, tables: Set[str], rec: "Record",
               now: float) -> Tuple[Optional[TakenBack], Optional[float]]:
    """The message Claude Code put back in its input box, stopped (Esc) before any of its answer came: (TakenBack {text
    (the user's words), at (when ag kept the hang-up), since (when ag read the call before: a key that stopped the turn typed after
    it, and nothing since, left the message in the box untouched -- sessions.py's `took_back`)}, None) -- the user's
    message withdrawn with the agent's newest call, hung up on (`hung_up`), which opened the turn: at once where the hook
    server saw none of the answer's words reach Claude Code (`withdrawn_reads`' `reached`); else -- a tool call begun,
    no text; a hook from before it said -- with nothing in Claude Code's record of the turn being interrupted for
    TAKEN_SECONDS since (`kept`). Until then (None, when to look again). (None, None) for any other call hung up on, one
    whose text had come or with a message queued (`kept`), or where its record is not followed (not known)."""
    last = newest_reads(conn, channel, 2) or []
    r = last[0] if last else None
    if r is None or r.error_status != HUNG_UP:
        return None, None
    got = withdrawn_reads(conn, channel, tables, interrupts(rec), r.read_id).get(r.read_id)
    if not got or not got.said or got.kept:
        return None, None
    since = agent_log.seconds(last[1].read_at) if len(last) > 1 else None
    if got.reached == "nothing":                     # none of its answer's words came: taken back, as the hook saw
        return TakenBack(text=got.said, at=agent_log.seconds(r.read_at) or now, since=since), None
    if not rec.followed:
        return None, None
    at = max((f[ROW_AT] for f in rows_of(conn, channel, "call_failed") if f[ROW_READ] == r.read_id), default=None) \
        if "p_read_id" in agent_log.columns(conn, "events") else None
    at = agent_log.seconds(at) or agent_log.seconds(r.read_at) or now
    if now - at < TAKEN_SECONDS:
        return None, at + TAKEN_SECONDS
    return TakenBack(text=got.said, at=at, since=since), None


def newest_reads(conn: sqlite3.Connection, channel: str, n: int) -> Optional[List[NewestRead]]:
    """The channel's `n` newest reads, newest first, each a NewestRead {read_id, read_at, row_id, real_tokens,
    error_status, error}:
    how its call failed, as the hook recorded it (`call_failed`, by its read). None in a file from before reads had
    channels."""
    cols = agent_log.columns(conn, "_reads")
    if agent_log.CHANNEL not in cols:
        return None
    counted = "real_tokens" if "real_tokens" in cols else "NULL AS real_tokens"
    rows = [NewestRead(read_id=r[0], read_at=r[1], row_id=r[2], real_tokens=r[3]) for r in conn.execute(
        f"SELECT read_id, read_at, row_id, {counted} FROM _reads WHERE ifnull({agent_log.CHANNEL}, '') = ? "
        f"ORDER BY read_id DESC LIMIT ?", (channel, n))]
    if rows and "p_read_id" in agent_log.columns(conn, "events"):
        for read, raw in ((f[ROW_READ], f[ROW_PAYLOAD]) for f in rows_of(conn, channel, "call_failed")
                          if f[ROW_READ] is not None and f[ROW_READ] >= rows[-1].read_id):   # (kept, read on)
            got = agent_log.parsed(raw) or {}
            for r in rows:
                if r.read_id == read and r.error is None:
                    r.error_status, r.error = got.get("status"), got.get("error") or "failed"
    return rows


class Record:
    """What the harness's own record of a session says (FACTS: as the hook recorded it, following the record), from its
    newest facts (`record_of`) -- what an answer became, what a subagent reported; what it says of the agent's status is
    lighthouse/agents/knowledge/state's.

        followed          whether the hook follows the session's record: what it says is known as it is written
        settled(call)     how an asking call ended there: "answered", "dismissed" (Esc; codex: its turn ended first),
                          or None -- not yet, or not known
        result(call)      what the harness recorded as its answer (a question's, a plan's), None before it has
        reports()         what each subagent answered, as its own record had it once it ended
    """

    def __init__(self, facts: Sequence[Fact] = ()):
        self.facts = list(facts)                        # [(type, payload)], oldest first
        self.followed = any(t == "session_file" for t, _ in self.facts)
        self._settled: Dict[str, Dict[str, Any]] = {}
        self._results: Dict[str, str] = {}
        for t, f in self.facts:                         # the first word of each: the record's Esc before the call
            if t == "ask_settled" and f.get("call"):    # that carries the rejected result back
                self._settled.setdefault(f["call"], f)
                if f.get("result") is not None:
                    self._results.setdefault(f["call"], f["result"])

    def settled(self, call: Optional[str]) -> Optional[str]:
        got = self._settled.get(call) if call else None
        return got.get("how") or "answered" if got else None

    def result(self, call: Optional[str]) -> Optional[str]:
        return self._results.get(call) if call else None

    def reports(self) -> Dict[str, str]:
        """{an agent's path: what it answered, as its own record had it once it ended}, the newest of each."""
        return {f["path"]: f["report"] for t, f in self.facts
                if t == "task_ended" and f.get("path") and isinstance(f.get("report"), str) and f["report"].strip()}


def facts_of(conn: sqlite3.Connection, channel: str, types: Sequence[str] = FACTS, n: int = FACTS_READ) -> List[Fact]:
    """The channel's newest `n` facts of `types`, oldest first: [(type, payload)] -- its tasks' activity apart, the newest
    ACTIVITY_READ of it, each in its place among the rest."""
    if agent_log.CHANNEL not in agent_log.columns(conn, "events"):
        return []
    rows = newest_facts(conn, channel, [t for t in types if t != ACTIVITY], n)
    if ACTIVITY in types:
        rows += newest_facts(conn, channel, [ACTIVITY], ACTIVITY_READ)
    return [(t, agent_log.parsed(raw) or {}) for _, t, raw in sorted(rows, key=lambda r: r[0])]


#: Rows of the database (of every channel) after a kept read of a channel's newest facts few enough to read on from
#: it by their own order (`_newest`): more, read again by the channel's index.
NEWEST_NEAR = 200_000
NEWEST_KEPT = 512             # reads of newest facts kept, the latest used last
#: A channel's rows past which its newest facts, read first, are read by their type (the types' index: every
#: channel's of them) where those are fewer than half its rows, not by the channel's (every one of its rows read): a long
#: session's first read. A channel of fewer rows: by its own, never through every channel's.
NEWEST_BY_TYPE = 50_000
_NEWEST: Dict[Tuple[str, str, Tuple[str, ...], int], Tuple[int, Tuple[FactRow, ...]]] = {}   # (database, channel, types, n) -> (the newest row of the database then, its rows)
_NEWEST_LOCK = threading.Lock()


def newest_facts(conn: sqlite3.Connection, channel: str, types: List[str], n: int) -> List[FactRow]:
    """The channel's newest `n` facts of `types`: [(row_id, type, payload_json)], the newest first. Kept (in memory, by
    the database's file): a read again reads only the rows after the newest the last read saw -- by the channel's
    index, every one of its events, else -- as ag only adds rows after the newest; read whole when the database has
    fewer rows than then (made again), or many more (NEWEST_NEAR)."""
    if not types:
        return []
    path = next((r[2] for r in conn.execute("PRAGMA database_list") if r[1] == "main"), "")
    top = query.high_water(conn)
    key = (path, channel, tuple(types), n)
    with _NEWEST_LOCK:
        held = _NEWEST.get(key) if path else None
    marks = ", ".join("?" * len(types))
    indexed = agent_log.type_index(conn)
    if indexed:                                  # each type's newest by the channel's index of them (step 39): a seek each
        names = {i: t for t, i in query.type_ids(conn, types).items()}
        after = held[0] if held is not None and held[0] <= top else None
        got = [(r[0], names[i], r[1]) for i in names for r in conn.execute(
            f"SELECT e.row_id, e.payload_json FROM events e{indexed} WHERE ifnull(e.{agent_log.CHANNEL}, '') = ? "
            f"AND e.event_type_id = ?" + (" AND e.row_id > ?" if after is not None else "")
            + " ORDER BY e.row_id DESC LIMIT ?", (channel, i, *([after] if after is not None else []), n))]
        if after is not None and held is not None:
            seen = {r[0] for r in held[1]}       # (read whole then, it may have had some after its newest row)
            new = sorted((r for r in got if r[0] not in seen), key=lambda r: -r[0])[:n]
            rows = tuple(new) + held[1][:max(0, n - len(new))]
        else:
            rows = tuple(sorted(got, key=lambda r: -r[0])[:n])
    elif held is not None and held[0] <= top and top - held[0] <= NEWEST_NEAR:
        seen = {r[0] for r in held[1]}           # (read whole then, it may have had some after its newest row)
        new = [r for r in conn.execute(
            f"SELECT e.row_id, t.name, e.payload_json FROM events e JOIN event_types t ON t.event_type_id = e.event_type_id "
            f"WHERE e.row_id > ? AND ifnull(+e.{agent_log.CHANNEL}, '') = ? AND t.name IN ({marks}) ORDER BY e.row_id DESC LIMIT ?",
            (held[0], channel, *types, n)) if r[0] not in seen]
        rows = tuple(new) + held[1][:max(0, n - len(new))]
    else:
        ids = [r[0] for r in conn.execute(f"SELECT event_type_id FROM event_types WHERE name IN ({marks})", types)]
        of = ", ".join("?" * len(ids))
        few = bool(ids) and by_type(conn, channel, types)
        if not ids:                              # (no such type in the database: none)
            rows = ()
        elif few:                                # facts few in the database: by their type, not every row of the channel
            rows = tuple(conn.execute(
                f"SELECT e.row_id, t.name, e.payload_json FROM events e JOIN event_types t ON t.event_type_id = "
                f"e.event_type_id WHERE e.event_type_id IN ({of}) AND ifnull(+e.{agent_log.CHANNEL}, '') = ? "
                f"ORDER BY e.row_id DESC LIMIT ?", (*ids, channel, n)).fetchall())
        else:
            rows = tuple(conn.execute(f"SELECT e.row_id, t.name, e.payload_json FROM events e JOIN event_types t ON "
                                      f"{agent_log.BY_CHANNEL} WHERE ifnull(e.{agent_log.CHANNEL}, '') = ? AND t.name IN ({marks}) "
                                      f"ORDER BY e.row_id DESC LIMIT ?", (channel, *types, n)).fetchall())
    if path:
        with _NEWEST_LOCK:
            _NEWEST.pop(key, None)
            _NEWEST[key] = (top, rows)
            while len(_NEWEST) > NEWEST_KEPT:
                _NEWEST.pop(next(iter(_NEWEST)))
    return list(rows)


def by_type(conn: sqlite3.Connection, channel: str, types: Sequence[str]) -> bool:
    """Whether the channel's events of `types` are read first by their type (the types' index: every channel's of
    them), not by the channel's index (every one of its rows read): a channel past NEWEST_BY_TYPE rows whose events of
    those types (every channel's) are fewer than half its rows -- each count by an index alone."""
    marks = ", ".join("?" * len(types))
    mine = conn.execute(f"SELECT count(*) FROM events WHERE ifnull({agent_log.CHANNEL}, '') = ?", (channel,)).fetchone()[0]
    return mine > NEWEST_BY_TYPE and conn.execute(
        f"SELECT count(*) FROM events WHERE event_type_id IN (SELECT event_type_id FROM event_types WHERE name IN "
        f"({marks}))", tuple(types)).fetchone()[0] * 2 < mine


def forget_newest(path: Optional[str] = None) -> None:
    """The newest facts kept (`_newest`) forgotten: those of the database `path`, or all -- for a database that had rows
    put in below its newest (a recorded run's replay), which no read on from the newest finds."""
    with _NEWEST_LOCK:
        for key in [k for k in _NEWEST if path is None or k[0] == path]:
            del _NEWEST[key]
    with _ROWS_LOCK:
        for row_key in [k for k in _ROWS if path is None or k[0] == path]:
            del _ROWS[row_key]
    with _SINCE_LOCK:
        for since_key in [k for k in _SINCE if path is None or k[0] == path]:
            del _SINCE[since_key]


def record_of(conn: sqlite3.Connection, channel: str) -> Record:
    """What the harness's own record of the channel's session says (`Record`), from its newest facts."""
    return Record(facts_of(conn, channel))


def typed(conn: sqlite3.Connection, channel: str, now: Optional[float] = None) -> List[Typed]:
    """What the user wrote to the session while it worked, and sent between turns, as its record says: [Typed {text, at,
    sent, joins}], oldest first -- the messages queued and not sent yet (`sent` None), the ones sent from the queue in
    the last SENT_SECONDS (`sent`: when; ag may not have stored them yet), `joins` when sent as part of the turn it was
    written in (mid-turn, or held until it ended), not as the next turn's first; and the messages sent between turns
    in the last PROMPT_SECONDS, each the next turn's first (`sent` its `at`). Each in the user's words. And a message
    sent from Chat (the platform's `chat_sent`) that the harness has not had yet -- no message of its words queued,
    sent or stored since -- in the last CHAT_SECONDS (`chat`: True, `sent` None); not a "/" command of the harness's,
    which it runs itself and may never send on (the page shows none pending)."""
    now = time.time() if now is None else now
    queued: Dict[Any, Typed] = {}
    prompts: List[Typed] = []
    chats: List[Dict[str, Any]] = []
    heard: List[Tuple[float, str]] = []
    for t, f in facts_of(conn, channel, ("message_queued", "message_sent", "message_withdrawn", "chat_sent"), MESSAGES_READ):
        if t == "chat_sent":
            if f.get("text") and not f["text"].startswith("/") and f.get("at") is not None and now - f["at"] <= CHAT_SECONDS:
                chats.append(f)
            continue
        if t in ("message_queued", "message_sent"):
            heard.append((f.get("at") or 0, _said(f.get("words") or f.get("text"))))
        if t == "message_queued" and f.get("queued"):
            queued[f["queued"]] = Typed(text=f.get("words") or f.get("text") or "", at=f.get("at"))
        elif t == "message_withdrawn":
            queued.pop(f.get("queued"), None)
        elif t == "message_sent" and f.get("queued") in queued:
            sent = queued[f["queued"]]
            sent.sent, sent.joins = f.get("at"), bool(f.get("joins"))
        elif t == "message_sent" and f.get("how") == "prompt" and f.get("at") is not None:
            prompts.append(Typed(text=f.get("words") or f.get("text") or "", at=f["at"], sent=f["at"]))
    got = [q for q in queued.values() if q.sent is None or now - q.sent <= SENT_SECONDS]
    got += [p for p in prompts if now - (p.at or 0) <= PROMPT_SECONDS]
    if chats:                                        # the user's messages ag stored since: had, if not by the record
        words = "e.p_words" if "p_words" in agent_log.columns(conn, "events") else "NULL"
        heard += [(agent_log.seconds(at) or 0, _said(said or text)) for at, said, text in conn.execute(
            f"SELECT e.inserted_at, {words}, e.text FROM events e JOIN event_types t ON {agent_log.BY_CHANNEL} WHERE "
            f"ifnull(e.{agent_log.CHANNEL}, '') = ? AND t.name = 'user_message' ORDER BY e.row_id DESC LIMIT 20", (channel,))]
    for c in chats:
        said = _said(c["text"])
        if not any(at >= c["at"] - 1 and (w == said or said in w) for at, w in heard):
            got.append(Typed(text=c["text"], at=c["at"], chat=True))
    return sorted(got, key=lambda q: q.at or 0)


def _said(text: Optional[str]) -> str:
    """A message's words, to match what was sent with what the harness had: its spaces as one, and a command run with `!`
    as the harness gives it ("!ls" the same as "! ls", as the page's `typedAs`)."""
    return " ".join(re.sub(r"^!\s*", "! ", (text or "").strip()).split())


def answer_of(conn: sqlite3.Connection, channel: str) -> Optional[Answered]:
    """The newest answer the platform gave what the harness asks (its `answer_given`): its call, summary, expect, at."""
    got = facts_of(conn, channel, ("answer_given",), 1)
    return _answered(got[0][1]) if got else None


def _answered(p: Dict[str, Any]) -> Answered:
    """An `answer_given` record's payload (the runtime's Answered, as it said it): the answer."""
    return Answered(call=p.get("call"), summary=p.get("summary"), expect=p.get("expect") or [], at=p.get("at"))


_ANSWERS_READ: Dict[Tuple[str, str], Optional[Answered]] = {}   # (database, channel) -> its stored answer, read once


def answer_given(group: GroupId, channel: str) -> Optional[Answered]:
    """The session's newest stored answer (`answer_of`), read once for each: only this platform stores one, and it
    keeps the answers it gives since it started (sessions.py's `answered`, the session row's `answer`, which the
    caller takes first) -- so the stored one is only what came before, and it does not change. The home reads
    every session started here on each change, closed ones included: one connection and query each, read again,
    was most of a read of the home."""
    key = (paths.db_path(group), channel)
    if key in _ANSWERS_READ:
        return _ANSWERS_READ[key]
    conn = store.group_db(group)
    if conn is None:
        return None                                  # no database yet: read once there is one
    try:
        got = answer_of(conn, channel) if agent_log.CHANNEL in agent_log.columns(conn, "events") else None
    except sqlite3.Error:
        return None                                  # read again next time
    finally:
        conn.close()
    _ANSWERS_READ[key] = got
    return got


#: database -> (the newest row of its stored answers read, {channel: its newest stored answer}): every channel's, read on
#: from that row (`answers_given`)
_ANSWERS: Dict[str, Tuple[int, Dict[str, Answered]]] = {}
_ANSWERS_LOCK = threading.Lock()
ANSWERS_KEPT = 64                                    # the most databases kept


def answers_given(conn: sqlite3.Connection) -> Dict[str, Answered]:
    """Every channel's newest stored answer in the database `conn`, as `answer_of` reads each ({channel: Answered}): by the type's index -- few rows, every channel's -- and kept, read on from the newest row read (a
    database with fewer rows than that, made again: from its start). Once a read of the home, for every session started
    here: `answer_of` of each read a long session's every event by its channel's index, once a session, which was most
    of the home's first read."""
    if agent_log.CHANNEL not in agent_log.columns(conn, "events"):
        return {}
    path = agent_log.file_of(conn)
    top = query.high_water(conn)
    with _ANSWERS_LOCK:
        after, got = _ANSWERS.get(path, (0, {}))
    if after > top:
        after, got = 0, {}
    rows = conn.execute(f"SELECT e.row_id, ifnull(e.{agent_log.CHANNEL}, ''), e.payload_json FROM events e WHERE e.event_type_id IN "
                        f"(SELECT event_type_id FROM event_types WHERE name = 'answer_given') AND e.row_id > ? "
                        f"ORDER BY e.row_id", (after,)).fetchall()
    if rows:
        got = dict(got)
        for _, ch, raw in rows:
            got[ch] = _answered(agent_log.parsed(raw) or {})
        after = rows[-1][0]
    with _ANSWERS_LOCK:
        _ANSWERS.pop(path, None)
        _ANSWERS[path] = (after, got)
        while len(_ANSWERS) > ANSWERS_KEPT:
            _ANSWERS.pop(next(iter(_ANSWERS)))
    return got


def typed_at(group: GroupId, channel: str) -> Optional[float]:
    """When keys were last typed into the session's terminal from a page, as the platform kept it (`terminal_input`)."""
    conn = store.group_db(group)
    if conn is None:
        return None
    try:
        got = facts_of(conn, channel, ("terminal_input",), 1)
        return got[0][1].get("at") if got else None
    except sqlite3.Error:
        return None
    finally:
        conn.close()


def result_of(group: GroupId, channel: str, call: Optional[str]) -> Optional[str]:
    """The words of the tool's result for `call` once a call has carried it, None before."""
    conn = store.group_db(group) if call else None
    if conn is None or not call:
        return None
    try:
        if not agent_log.channels_kept(conn):
            return None
        return result_in(conn, channel, call)
    finally:
        conn.close()


def result_in(conn: sqlite3.Connection, channel: str, call: str, after: Optional[int] = None) -> Optional[str]:
    """`_result`, on the database `conn` (one that keeps channels); `after`: among the rows after that one alone."""
    if after is None:
        # by the channel's index (BY_CHANNEL), not the type's: by the type, every tool's result in the home was searched
        # for the call -- 55,000 in a 2.9 GB home, 0.4 s on every read of the home, for an answer no result ever carries
        # (a permission's: its call is the platform's key, not a tool call's id)
        r = conn.execute(f"SELECT e.text, e.payload_json FROM events e JOIN event_types t ON {agent_log.BY_CHANNEL} "
                         f"WHERE t.name = 'tool_output' AND ifnull(e.{agent_log.CHANNEL}, '') = ? AND instr(e.payload_json, ?) > 0 "
                         "ORDER BY e.row_id DESC LIMIT 1", (channel, json.dumps(call))).fetchone()
    else:
        # the tools' results stored since, by the type's index from that row on (every channel's, few): by the channel's,
        # every one of a long session's events is read for its row
        r = conn.execute(f"SELECT e.text, e.payload_json FROM events e WHERE e.event_type_id IN "
                         f"(SELECT event_type_id FROM event_types WHERE name = 'tool_output') AND e.row_id > ? "
                         f"AND +ifnull(e.{agent_log.CHANNEL}, '') = ? AND instr(e.payload_json, ?) > 0 ORDER BY e.row_id DESC LIMIT 1",
                         (after, channel, json.dumps(call))).fetchone()
    return (r["text"] or agent_log.readable(r["payload_json"]) or "") if r else None


def harness_in(conn: sqlite3.Connection, channel: str) -> Optional[HarnessName]:
    """The harness the channel runs on: as its hook recorded it with its newest model call (`model_call`), or for a
    session from before, as its group's old tables were copied into records (`harness`); None: neither says."""
    said = newest_facts(conn, channel, ["model_call", "harness"], 1)     # (kept: read on from the newest row)
    got = (agent_log.parsed(said[0][2]) or {}).get("harness") if said else None
    return HarnessName(got) if isinstance(got, str) else None


def agent_harness(group: GroupId, channel: str) -> HarnessName:
    """The harness a channel of the group runs on (`harness_in`), its database opened for it: the default where none is
    recorded (agents.py's `harness_of`) -- what an Agent made of its log is given."""
    conn = store.group_db(group)
    if conn is None:
        return harness_of(None)
    try:
        return harness_of(harness_in(conn, channel) if agent_log.CHANNEL in agent_log.columns(conn, "events") else None)
    except sqlite3.Error:
        return harness_of(None)
    finally:
        conn.close()
