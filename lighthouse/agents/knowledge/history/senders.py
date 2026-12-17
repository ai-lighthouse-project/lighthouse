"""Who each message an agent was given is from, where another agent sent it or a watch's news told it (DESIGN.md, "As
built (22.4b)"): the runtime's `delivered` record of it -- what was typed, and its Sender (model/sender.py), kept in the
receiver's channel as the message was delivered -- or, for a message delivered before step 22.4b, which has none, what
its envelope says: the agent layer's one reader of the envelope (`opened`), for those alone.

    deliveries(conn, channels)   {channel: {its words: Sender}} of the `delivered` records of those channels (None:
                                 every one) -- a message known by its words, said as `said` says them
    delivered_rows(conn, channels)  {channel: {the row it was stored as: Sender}}: a delivery's `cid`, and the
                                 `chat_stored` record the call that stored it put in ({cid, row}: the context service's
                                 sends.py, since step 26 read first) -- a message known by its row, its words or
                                 wrapping whatever they became
    firings(conn, channels)      {channel: {its words: [(when it fired, Sender, cut)]}}: the prompts each agent
                                 scheduled for itself (`delivered` records from a schedule: model/sender.py's
                                 `scheduled`), as they fired -- kept apart from `deliveries`, known by their words and
                                 when they were stored (FIRED_SECONDS); `cut`: its record may hold its words cut
                                 (FIRED_CUT)
    fired_of(fired, text)        [(when it fired, Sender)] of a channel's `firings` a message of the words `text` may
                                 be: those of its words, and those cut (FIRED_CUT) its words start with
    sender(text, delivered, row, rows, fired, at)  who the message `text` (stored as the row `row`, at `at`) is from: its
                                 delivery's Sender by its row (`rows`), else a prompt the agent scheduled that fired as it
                                 was stored (`fired`), else by its words (`delivered`), else (a message of before) what its
                                 envelope says (`opened`); None: none -- the user's own, or an app's
    senders(group, asked)        {channel: Sender or None} of each agent's message `asked` names (the home's `asked`)
    opened(text)                 a message's envelope read back (events before step 22.4b): the Sender it says, or None

ENVELOPE and UPDATE are the envelope's words as service/messages.py writes them, and as messages of before said them
("the gatherer agent", "ag actors"). Standard library only, but for the agent layer's own.
"""

import json
import re
import sqlite3
import threading
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple, cast

from lighthouse.agents import db as store
from lighthouse.agents import log as agent_log
from lighthouse.agents.model import event_types
from lighthouse.agents.model import sender as senders
from lighthouse.agents.model.agent import GroupId
from lighthouse.agents.model.plain import is_object
from lighthouse.agents.model.sender import Sender

# The envelope's first line, as service/messages.py writes it -- also with its lines made one, as the home's
# `last_user_message` has a message, and as those from before coordinator agents had nodes said it ("the gatherer
# agent", answered to `coordinator`); a watch's news. (Chat's panel and the list read them by the same patterns:
# frontend/packages/ui/src/envelope.ts, which tests/test_platform_coordination.py holds to these.) A message stored
# before the rename to Lighthouse names the command by its name then: read too (its lines kept by tools/rename).
ENVELOPE = re.compile(r'^Message from (the (?:gatherer|coordinator) agent(?: over (?:the folder )?(everything|"(?:[^"\\]|\\.)*"))?|'
                      r'(?:actor|agent) ([\w-]+)(?:, ("(?:[^"\\]|\\.)*"))?)'
                      r'(?: \(answer it with: (?:(?:lighthouse|galaxia|ag) (?:actors|agents) send ([\w-]+) )?[^\n]*?\))?:\s+([\s\S]*)$')  # (stored before the rename)
UPDATE = re.compile(r'^Update \(you asked with `(?:lighthouse|galaxia|ag) (?:actors|agents) when`, watch (\d+)\): (?:actor|agent) ([\w-]+)(?: \(("(?:[^"\\]|\\.)*")\))?'  # (stored before the rename)
                    r' is done: ([^\n]*?)\.(?:\s+([\s\S]*))?$')
#: What a coordinator agent's envelope of before named to answer to, for none of its own (organization's reach.py
#: ALIASES, as the envelopes said them)
ALIASES = ("gatherer", "gatherer-agent", "coordinator")
#: The `delivered` and `chat_stored` records read so far, by the database's file and the types' ids there: the newest
#: row read, {channel: {words: Sender}} (`deliveries`), and each delivery's Sender and stored row by its `cid`
#: (`delivered_rows`); one lock for every reader
@dataclass
class Read:
    row: int = 0                                                  # the newest row read
    by_channel: Dict[str, Dict[str, Sender]] = field(default_factory=lambda: dict[str, Dict[str, Sender]]())
    by_cid: Dict[str, Tuple[str, Sender]] = field(default_factory=lambda: dict[str, Tuple[str, Sender]]())
    stored: Dict[str, int] = field(default_factory=lambda: dict[str, int]())   # cid -> the row it was stored as
    fired: Dict[str, Dict[str, List[Tuple[float, Sender, bool]]]] = field(   # channel -> words -> [(when it fired,
        default_factory=lambda: dict[str, Dict[str, List[Tuple[float, Sender, bool]]]]())   # Sender, cut)]


#: How long after a prompt the agent scheduled for itself fired the message it became is stored, at most: Claude Code
#: sends it the moment it fires (the session idle) and ag stores it as that call comes in, well within this -- a message
#: of the same words stored at any other time (the user's own "Continue") is not it. (FIRED_EARLY: its clock's slack.)
FIRED_SECONDS, FIRED_EARLY = 120.0, 5.0
#: How much of a prompt the agent scheduled for itself Claude Code's record holds as it fires: its `scheduled_task_fire`
#: line's `prompt` is the prompt's first 200 characters alone (UTF-16 code units, as it counts them; 2.1.339), so a
#: firing's words this long may be cut -- the message it became known by words that start with them, not words the same
#: (its record's facts hold the prompt whole since: Claude's record.py; those stored before, cut).
FIRED_CUT = 200


KEPT: Dict[Tuple[str, int], Read] = {}
#: ... of one channel alone, by the database's file, the types' ids and the channel: what a read of a channel's own
#: reads, by the log's index of each channel's events by type (step 39) -- not every channel's records
KEPT_CHANNEL: Dict[Tuple[str, int, str], Read] = {}
KEPT_CHANNELS = 4096                                              # channels kept so, the least recently read let go
LOCK = threading.Lock()


def said(text: Optional[str]) -> str:
    """A message's words, to match what was delivered with what the harness had: its spaces as one (agent_records.py's
    `_said`, Chat's `said`)."""
    return " ".join((text or "").split())


def opened(text: Optional[str]) -> Optional[Sender]:
    """A message's envelope read back (a message delivered before step 22.4b: none since is read so): the Sender its
    first line says -- a coordinator agent's id None in one of before, its `over` None too -- or None for a message in
    no envelope."""
    m = UPDATE.match(text or "")
    if m is not None:
        try:
            name = json.loads(m.group(3)) if m.group(3) else None
        except ValueError:
            name = None
        return {"from": senders.UPDATE, "id": m.group(2), "name": name, "how": m.group(4), "watch": int(m.group(1)),
                "text": m.group(5) or ""}
    m = ENVELOPE.match(text or "")
    if m is None:
        return None
    if m.group(1).startswith("the "):                  # a coordinator agent's: its old names too
        over = m.group(2)
        try:
            over = json.loads(over) if over and over != "everything" else over
        except ValueError:
            over = None
        reply = m.group(5)
        return {"from": senders.COORDINATOR, "id": None if not reply or reply.lower() in ALIASES else reply,
                "name": None, "over": over, "text": m.group(6)}
    try:
        name = json.loads(m.group(4)) if m.group(4) else None
    except ValueError:
        name = None
    return {"from": senders.ACTOR, "id": m.group(3), "name": name, "text": m.group(6)}


def _read(conn: sqlite3.Connection, channel: Optional[str] = None) -> Optional[Read]:
    """The `delivered` and `chat_stored` records stored since the last read, taken into what is kept of them (KEPT, by
    the database's file) -- of `channel` alone (KEPT_CHANNEL), where one is named and the log has its index of each
    channel's events by type (step 39): every channel's, read whole, cost a process's first read 0.3-3 s on a log of
    5 GB. None where the database has no `delivered` record. Call under LOCK."""
    found = conn.execute("SELECT event_type_id FROM event_types WHERE name = ?", (event_types.DELIVERED,)).fetchone()
    if found is None or agent_log.CHANNEL not in agent_log.columns(conn, "events"):
        return None
    linked = conn.execute("SELECT event_type_id FROM event_types WHERE name = ?", (event_types.CHAT_STORED,)).fetchone()
    stored_type = int(linked[0]) if linked is not None else -1
    path = next((str(r[2]) for r in conn.execute("PRAGMA database_list") if r[1] == "main"), "")
    top = conn.execute("SELECT max(row_id) FROM events").fetchone()[0] or 0
    indexed = agent_log.type_index(conn) if channel is not None else ""
    kept = (KEPT_CHANNEL.pop((path, found[0], str(channel)), None) if indexed else KEPT.get((path, found[0]))) \
        if path else None
    if kept is None or kept.row > top:
        kept = Read()
    if indexed:                     # (a delivery's chat_stored record is in the channel it was delivered to, as it is)
        rows = conn.execute(
            f"SELECT e.row_id, e.event_type_id, ifnull(e.{agent_log.CHANNEL}, ''), e.payload_json FROM events e{indexed} "
            f"WHERE ifnull(e.{agent_log.CHANNEL}, '') = ? AND e.event_type_id IN (?, ?) AND e.row_id > ? "
            f"ORDER BY e.row_id", (channel, found[0], stored_type, kept.row))
    else:
        rows = conn.execute(
            f"SELECT e.row_id, e.event_type_id, ifnull(e.{agent_log.CHANNEL}, ''), e.payload_json FROM events e WHERE "
            f"e.event_type_id IN (?, ?) AND e.row_id > ? ORDER BY e.row_id", (found[0], stored_type, kept.row))
    for row_id, type_id, of, raw in rows:
        kept.row = max(kept.row, int(row_id))
        payload: Any = agent_log.parsed(raw)
        if not is_object(payload):
            continue
        cid: Any = payload.get("cid")
        if type_id == stored_type:
            stored_row: Any = payload.get("row")
            if isinstance(cid, str) and isinstance(stored_row, int):
                kept.stored[cid] = stored_row                     # (stored again after Esc: the later row)
            continue
        given: Any = payload.get("sender")
        text: Any = payload.get("text")
        if senders.is_sender(given) and isinstance(text, str) and given.get("from") == senders.SCHEDULE:
            fired_at: Any = payload.get("at")                     # (a prompt it scheduled: by its words and when)
            if isinstance(fired_at, (int, float)):
                kept.fired.setdefault(str(of), {}).setdefault(said(text), []).append(
                    (float(fired_at), cast(Sender, dict(given)), len(text.encode("utf-16-le")) // 2 >= FIRED_CUT))
            continue
        if senders.is_sender(given) and isinstance(text, str):
            kept.by_channel.setdefault(str(of), {})[said(text)] = cast(Sender, dict(given))
            if isinstance(cid, str) and cid:
                kept.by_cid[cid] = (str(of), cast(Sender, dict(given)))
    if path and indexed:
        KEPT_CHANNEL[(path, found[0], str(channel))] = kept       # (the latest read last)
        while len(KEPT_CHANNEL) > KEPT_CHANNELS:
            KEPT_CHANNEL.pop(next(iter(KEPT_CHANNEL)))
    elif path:
        KEPT[(path, found[0])] = kept
    return kept


def _reads(conn: sqlite3.Connection, channels: Optional[Iterable[str]]) -> Optional[List[Read]]:
    """What is kept of the records of `channels` (None: every one's): one read of every channel's (`_read`), or, where
    the log has its index by type, one of each channel's own. None where the database has no `delivered` record.
    Call under LOCK."""
    if channels is not None and agent_log.type_index(conn):
        got = [_read(conn, c) for c in dict.fromkeys(channels)]
        return None if any(r is None for r in got) else [r for r in got if r is not None]
    one = _read(conn)
    return None if one is None else [one]


def deliveries(conn: sqlite3.Connection, channels: Optional[Iterable[str]] = None) -> Dict[str, Dict[str, Sender]]:
    """{channel: {a message's words (`said`): its Sender}} of the `delivered` records of `channels` (None: every one),
    oldest first (a later one of the same words, the later sender); {} where the database has none. Kept, by the
    database's file (KEPT): a read reads those stored since the last alone -- a page of events asks it for its
    channel, and reading them whole each time cost 5 ms a page with 889 records in a 3.7 GB log; a database made again
    (fewer rows than read), read again whole."""
    with LOCK:
        reads = _reads(conn, channels)
        if reads is None:
            return {}
        out: Dict[str, Dict[str, Sender]] = {}
        for kept in reads:
            got = kept.by_channel
            wanted = got if channels is None else [c for c in set(channels) if c in got]
            out.update({c: dict(got[c]) for c in wanted})
        return out


def delivered_rows(conn: sqlite3.Connection, channels: Optional[Iterable[str]] = None) -> Dict[str, Dict[int, Sender]]:
    """{channel: {the row a delivered message was stored as: its Sender}} of `channels` (None: every one): each
    `delivered` record's `cid` and the `chat_stored` record of the same `cid` (module doc); a delivery not stored yet,
    or from before such records, is not in it (`deliveries` knows it by its words). Kept as `deliveries` is."""
    with LOCK:
        reads = _reads(conn, channels)
        if reads is None:
            return {}
        wanted = None if channels is None else set(channels)
        out: Dict[str, Dict[int, Sender]] = {}
        for kept in reads:
            for cid, (channel, given) in kept.by_cid.items():
                stored_row = kept.stored.get(cid)
                if stored_row is not None and (wanted is None or channel in wanted):
                    out.setdefault(channel, {})[stored_row] = dict(given)
        return out


def firings(conn: sqlite3.Connection,
            channels: Optional[Iterable[str]] = None) -> Dict[str, Dict[str, List[Tuple[float, Sender, bool]]]]:
    """{channel: {a prompt's words (`said`): [(when it fired, its Sender, cut)]}} of `channels` (None: every one): the
    prompts each agent scheduled for itself, as they fired (`delivered` records from a schedule), oldest first -- `cut`:
    its record's words at Claude Code's cap (FIRED_CUT), perhaps the prompt's first alone; {} where the database has
    none. Kept as `deliveries` is."""
    with LOCK:
        reads = _reads(conn, channels)
        if reads is None:
            return {}
        out: Dict[str, Dict[str, List[Tuple[float, Sender, bool]]]] = {}
        for kept in reads:
            got = kept.fired
            wanted = got if channels is None else [c for c in set(channels) if c in got]
            out.update({c: {w: list(f) for w, f in got[c].items()} for c in wanted})
        return out


def fired_of(fired: Optional[Mapping[str, Sequence[Tuple[float, Sender, bool]]]],
             text: Optional[str]) -> List[Tuple[float, Sender]]:
    """[(when it fired, its Sender)] of `fired` (a channel's `firings`) that a message of the words `text` may be: those
    of its words, and those whose record holds them cut (FIRED_CUT) that its words start with -- whichever fired as it
    was stored is it (`sender`)."""
    if not fired or text is None:
        return []
    words = said(text)
    out = [(when, given) for when, given, _ in fired.get(words, ())]
    for prompt, got in fired.items():
        if prompt and prompt != words and words.startswith(prompt):
            out += [(when, given) for when, given, cut in got if cut]
    return out


def sender(text: Optional[str], delivered: Mapping[str, Sender], row: Optional[int] = None,
           rows: Optional[Mapping[int, Sender]] = None,
           fired: Optional[Mapping[str, Sequence[Tuple[float, Sender, bool]]]] = None,
           at: Optional[float] = None) -> Optional[Sender]:
    """Who the message `text` (an agent's message, its words as its harness's rules read them), stored as the row
    `row` at `at`, is from: the Sender of its delivery by that row (`rows`: its channel's, `delivered_rows`) -- else a
    prompt the agent scheduled for itself of its words that fired as it was stored (`fired`: its channel's, `firings`;
    within FIRED_SECONDS; `fired_of`: its words, or their first its record holds alone) -- else by its words
    (`delivered`: its channel's, `deliveries`), the same -- else, a message delivered before step 22.4b, what its
    envelope says; None: none (the user's own, an app's)."""
    if row is not None and rows:
        by_row = rows.get(row)
        if by_row is not None:
            return dict(by_row)
    if text is None:
        return None
    if fired and at is not None:
        for when, given in fired_of(fired, text):
            if -FIRED_EARLY <= at - when <= FIRED_SECONDS:
                return dict(given)
    got = delivered.get(said(text)) if delivered else None
    return dict(got) if got is not None else opened(text)


def senders_of(group: GroupId, asked: Mapping[str, Optional[str]]) -> Dict[str, Optional[Sender]]:
    """{channel: who its message is from (`sender`), or None} of each channel's message `asked` names -- the home's
    `asked` of each agent of `group` -- its deliveries read in one look."""
    wanted = {c: t for c, t in asked.items() if t}
    out: Dict[str, Optional[Sender]] = {c: None for c in asked}
    if not wanted:
        return out
    conn = store.group_db(group)
    try:
        delivered = deliveries(conn, wanted) if conn is not None else {}
    except sqlite3.Error:
        delivered = {}
    finally:
        if conn is not None:
            conn.close()
    for channel, text in wanted.items():
        out[channel] = sender(text, delivered.get(channel, {}))
    return out


__all__ = ["ALIASES", "ENVELOPE", "FIRED_CUT", "FIRED_SECONDS", "UPDATE", "deliveries", "delivered_rows", "fired_of",
           "firings", "opened", "said", "sender", "senders_of"]
