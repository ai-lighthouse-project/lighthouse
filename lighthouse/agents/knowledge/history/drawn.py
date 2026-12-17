"""Chat's turns read from the end (DESIGN.md, step 36: "Chat reads what it shows"): what Chat draws of an agent's
conversation, read without the rest of it -- its turns as Chat's view counts them, and of a turn what Chat draws of it
whole and the rest as an outline. AgentAPI's events page asks for these (`openings`, `tail`: events.py's `page`).

    starts(conn, channel)                the rows that start the agent's turns, as Chat's view starts them (heads.ts's
                                         turnStarts): each message of the user's own with words of its own, the
                                         session's first whoever wrote it -- a message another agent sent, an app's
                                         notice, a watch's news a row of the turn it came in (givenAsRow). [(row, words)]
    opening_list(conn, channel)          each turn's start: {row, at, text (its words, whole), kind, sender (its
                                         message's, where it is not none's)}
    others_before(conn, channel, row)    the user messages before a row that open no turn: [row, at, kind, words] --
                                         the user's own and those withdrawn whole, the rest their digest
    stored_words(conn, channel, events)  a first read's records, those whose message is stored with their words'
                                         digest (the agent's own messages before the latest turn too)
    tail(conn, channel, steps, ...)      a page of the latest turn (or the one a row is in) as Chat draws it: its start,
                                         its newest `steps` conversation events, every result's call among them, its
                                         persistent messages, the messages its answers ended with (`answer_ends`) and
                                         its last message, whole (`events`) -- the rest of it an outline (`outline`:
                                         `outlined`, compact: `_compact`)
    answer_ends(lines)                   of a turn's events, those holding a message an answer of the agent's ended
                                         with: its reply then, which Chat shows whole though the turn went on
    outlined(event)                      an event's outline: its parts as the passes read them, each text a digest
                                         (`digest`) -- what a turn's replies are, their kinds, types, places and calls,
                                         without their words
    forget(path)                         what is kept of a database's agents (`_KEPT`) forgotten

A digest is DIGEST and the first 12 hex digits of the SHA-1 of the text's UTF-8, stripped as Python's str.strip and
@lighthouse/turns' strip do ("": a text with nothing but white space): two texts the passes take for one have one digest,
so what they compare of an outline's texts (a message said twice, a message its harness held) compares the same.

What is kept (step 36, A2), by the database's file and the agent, the least lately read dropped past KEPT_BYTES: what
does not change once stored -- each user message's words and when it was stored, whether its parts hold words of the
user's, and of its latest turn each event's outline and what `tail` decides by (`_marks`) -- read on from the newest
row kept. What a later record changes is worked out again at each read: who each message is from (a delivery, a
prompt it scheduled firing: senders.py's, each turn's outlined message whose sender is no longer its outline's read
again), what is left out (a withdrawal, an Esc: `left_out`), and the turn's events drawn whole (read at each ask). A
database with fewer rows than were read (made again) is read anew; one in memory (no file) is not kept.
"""

import collections
import hashlib
import json
import re
import sqlite3
import threading
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple, cast

from lighthouse.agents.model import event_types
from lighthouse.agents import log as agent_log
from lighthouse.agents.knowledge.agents import agent_records
from lighthouse.agents.knowledge.history import events as ev
from lighthouse.agents.knowledge.history import parts as parts_of
from lighthouse.agents.knowledge.history import senders
from lighthouse.agents.log import seconds
from lighthouse.agents.execution import harnesses
from lighthouse.core.log import query

DIGEST = "\u0000#"
#: How many hex digits of a text's SHA-1 its digest keeps.
DIGEST_HEX = 12
#: How many of a turn's newest conversation events a tail holds whole, by default.
TAIL = 60
#: Of the steps Chat may draw at a turn's end (a message of the agent's, a thought with words, another's message), how
#: many of the newest a tail holds whole, whatever came after them: the panel's laid.ts draws the latest LATEST_SHOWN
#: (2), a minimized pane's card its latest MINI_STEPS (10, mini/model.ts) and its last message.
LATEST = 12
#: The parts' keys whose text an outline leaves out (its digest in its place).
TEXTS = frozenset({"text", "shown", "output", "words", "instructions"})
#: What a page of a turn reads none of: the records (read apart) and what the view reads none of (kinds.ts's
#: SKIP_FIRST).
SKIP = ("file_touched", "model_call", "task_activity", "reply_part", "reply_end", "chat_sending", "app_call")
PERSISTENT = "persistent_message"
#: How much is kept of the agents read lately, all together, reckoned as their words' and outlines' JSON: the least
#: lately read dropped past it. bfa7e4ca's (1,282 messages, a turn of 2,217 events) ~2.5 MB.
KEPT_BYTES = 48 << 20


def said(text: str) -> str:
    """A message's words as they are matched (@lighthouse/turns' text.ts `said`, chat_view's `_said`): its spaces as one, a
    command run with `!` as the harness gives it."""
    return " ".join(re.sub(r"^!\s*", "! ", text.strip()).split())


def said_digest(text: Any) -> Any:
    """The digest of a message's words as they are matched (`said`): what Chat compares a message it holds outlined
    with a send's or a held message's words by (@lighthouse/turns' outline.ts `sameSaid`)."""
    return digest(said(text)) if isinstance(text, str) else text


def digest(text: Any) -> Any:
    """A text's digest (module doc); anything not a text as it is."""
    if not isinstance(text, str):
        return text
    t = text.strip()
    return DIGEST + hashlib.sha1(t.encode("utf-8")).hexdigest()[:DIGEST_HEX] if t else ""


# -- what is kept

#: What `tail` decides by, of an event (`_marks`).
Marks = Tuple[bool, bool, bool, Tuple[Any, ...], Tuple[Any, ...], Tuple[Any, ...], bool]


class _Turn:
    """A turn read lately: of its conversation's events from its start (`first`) to row `upto`, each one's row, outline
    and marks (`_marks`)."""

    def __init__(self, first: int):
        self.first, self.upto = first, first - 1
        self.rows: List[int] = []
        self.lines: List[Dict[str, Any]] = []
        self.marks: List[Marks] = []
        self.size = 0


class _Kept:
    """An agent read lately: its user messages with words of their own up to row `upto` -- (row, words, when stored),
    oldest first -- whether each holds words of the user's (`said`, as asked), and its latest turn (`turn`)."""

    def __init__(self) -> None:
        self.upto = 0
        self.words: List[Tuple[int, str, Optional[float]]] = []
        self.kinds: Dict[int, str] = {}
        self.said: Dict[int, bool] = {}
        self.turn: Optional[_Turn] = None
        self.size = 0
        self.lock = threading.Lock()


_KEPT: "collections.OrderedDict[Tuple[str, str], _Kept]" = collections.OrderedDict()
_KEPT_LOCK = threading.Lock()


def _path(conn: sqlite3.Connection) -> str:
    return next((r[2] for r in conn.execute("PRAGMA database_list") if r[1] == "main"), "") or ""


def _kept(conn: sqlite3.Connection, channel: str) -> _Kept:
    """What is kept of the agent (a new one, kept unless the database is in memory), its user messages read on to the
    newest row; a database with fewer rows than were read, read anew."""
    path, top = _path(conn), query.high_water(conn)
    if not path:
        k = _Kept()
    else:
        with _KEPT_LOCK:
            k = _KEPT.get((path, channel))
            if k is None or top < k.upto:
                k = _KEPT[(path, channel)] = _Kept()
            _KEPT.move_to_end((path, channel))
    with k.lock:
        if top > k.upto:
            new = _user_words(conn, channel, k.upto + 1, top)
            k.words += [(row, w, at) for row, w, at, _ in new]
            k.kinds.update((row, kind) for row, _, _, kind in new)
            k.size += sum(len(w) + 48 for _, w, _, _ in new)
            k.upto = top
    if path:
        _bound()
    return k


def _bound() -> None:
    """The least lately read dropped while what is kept comes to more than KEPT_BYTES (the latest kept)."""
    with _KEPT_LOCK:
        total = sum(k.size + (k.turn.size if k.turn else 0) for k in _KEPT.values())
        while total > KEPT_BYTES and len(_KEPT) > 1:
            _, k = _KEPT.popitem(last=False)
            total -= k.size + (k.turn.size if k.turn else 0)


def forget(path: Optional[str] = None) -> None:
    """What is kept of the database `path`'s agents forgotten (None: every database's)."""
    with _KEPT_LOCK:
        for key in [key for key in _KEPT if path is None or key[0] == path]:
            del _KEPT[key]


def kept_size() -> Tuple[int, int]:
    """How many agents are kept, and how much (as KEPT_BYTES reckons it)."""
    with _KEPT_LOCK:
        return len(_KEPT), sum(k.size + (k.turn.size if k.turn else 0) for k in _KEPT.values())


# -- the turns

class _Senders:
    """Who a user message is from, as `_read` says it now (senders.py's `sender`: its delivery's row, its words, a
    prompt it scheduled firing as it was stored)."""

    def __init__(self, conn: sqlite3.Connection, channel: str):
        self.rows = senders.delivered_rows(conn, [channel]).get(channel, {})
        self.delivered = senders.deliveries(conn, [channel]).get(channel, {})
        self.fired = senders.firings(conn, [channel]).get(channel, {})

    def of(self, row: int, words: str, at: Optional[float]) -> Optional[Dict[str, Any]]:
        return senders.sender(words, self.delivered, row, self.rows, self.fired, at)


def _theirs(sender: Optional[Dict[str, Any]]) -> bool:
    """Whether a message from `sender` is the user's own (heads.ts's theUsers)."""
    return sender is None or (sender.get("from") == "app" and sender.get("by_user") is True)


def starts(conn: sqlite3.Connection, channel: str) -> List[Tuple[int, str]]:
    """The rows that start the agent's turns, with their words (module doc), as heads.ts's turnStarts finds them over
    the events the view keeps (esc.ts's leftOutRows: `left_out`'s left out): a user message with words of the user's
    in its parts -- the first whoever wrote it, then each the user's own (`_Senders`). Its parts read once, and only
    where it would start one by who wrote it (`_said_by_user`)."""
    return [(r, w) for r, w, _ in _starts(conn, channel, _kept(conn, channel), _Senders(conn, channel))]


def _starts(conn: sqlite3.Connection, channel: str, k: _Kept,
            who: _Senders) -> List[Tuple[int, str, Optional[Dict[str, Any]]]]:
    """`starts`, each with who it is from."""
    gone = left_out(conn, channel)
    harness: Optional[str] = None
    out: List[Tuple[int, str, Optional[Dict[str, Any]]]] = []
    for row, words, at in k.words:
        if row in gone:
            continue
        sender = who.of(row, words, at)
        if out and not _theirs(sender):
            continue                                       # (another's: a row of the turn it came in)
        said = k.said.get(row)
        if said is None:
            harness = harness if harness is not None else (ev.agent_harness(conn, channel) or "")
            said = k.said[row] = _said_by_user(conn, row, harness or None)
        if said:
            out.append((row, words, sender))
    return out


def _said_by_user(conn: sqlite3.Connection, row: int, harness: Optional[str]) -> bool:
    """Whether the user message of row `row` has words of the user's among its parts, as its harness's rules read it
    (parts.py's: a note of the harness's own -- tools loaded, an image alone -- has none)."""
    got = conn.execute("SELECT p_kind, payload_json, text FROM events WHERE row_id = ?", (row,)).fetchone()
    if got is None:
        return False
    kind, payload, text = got
    return any(p.get("kind") == "text" and p.get("role") == "user"
               for p in parts_of.parts("user_message", payload, text, harness=harness, kind=kind))


def _user_words(conn: sqlite3.Connection, channel: str, first: int = 1,
                upper: int = 1 << 62) -> List[Tuple[int, str, Optional[float], str]]:
    """The channel's user messages from row `first` to `upper` with words of their own -- of any kind, as heads.ts's
    turnStarts takes them -- oldest first, each with its words (stored, else as its harness's rules read its text, read
    only then), when it was stored and its kind (stored, else as its harness's rules read it: "user" where they say
    none)."""
    tid = query.type_ids(conn, ["user_message"]).get("user_message")
    if tid is None:
        return []
    cols = ev.agent_log.columns(conn, "events")
    stored = "p_kind" in cols and "p_words" in cols
    kind, said = ("e.p_kind", "e.p_words") if stored else ("NULL", "NULL")
    text = "CASE WHEN e.p_kind IS NULL OR e.p_words IS NULL THEN e.text END" if stored else "e.text"
    harness = None
    out: List[Tuple[int, str, Optional[float], str]] = []
    for row, k, words, raw, at in conn.execute(
            f"SELECT e.row_id, {kind}, {said}, {text}, e.inserted_at FROM events e WHERE "
            f"ifnull(e.{ev.agent_log.CHANNEL}, '') = ? AND +e.event_type_id = ? AND e.row_id >= ? AND e.row_id <= ? "
            f"ORDER BY e.row_id", (channel, tid, first, upper)):
        if not k or words is None:
            harness = harness or ev.agent_harness(conn, channel) or ""
            k, words = harnesses.words(raw or "", harness or None)
        if isinstance(words, str) and words.strip():
            out.append((row, words, seconds(at), k if isinstance(k, str) and k else "user"))
    return out


def left_out(conn: sqlite3.Connection, channel: str) -> Set[int]:
    """The rows of the conversation the view leaves out (esc.ts's leftOutRows): withdrawn, every one with no read, and of
    a call that took its message back (said, failed, not kept or sent again) its rows from the message on."""
    gone = ev.withdrawn(conn, channel)
    if not gone:
        return set()
    back = agent_records.withdrawn_reads(conn, channel, agent_log.tables(conn),
                                         agent_records.interrupts(agent_records.record_of(conn, channel)))
    taken = {read: h.said_row for read, h in back.items() if h.said and h.failed and (not h.kept or h.again)}
    return {w["row"] for w in gone
            if w["read"] is None or (w["read"] in taken and taken[w["read"]] is not None and w["row"] >= taken[w["read"]])}


def opening_list(conn: sqlite3.Connection, channel: str) -> List[Dict[str, Any]]:
    """Each turn's start (module doc)."""
    return _openings(conn, channel, _kept(conn, channel), _Senders(conn, channel))[0]


def others_before(conn: sqlite3.Connection, channel: str, before: int) -> List[List[Any]]:
    """The user messages before row `before` that open no turn (`starts`): each [row, when stored, its kind, its words,
    who it is from (None: none), whether its parts hold words of the user's (1, else 0: a note of its harness's own)]
    -- its words whole where it is the user's own (one left out: taken back, withdrawn) or withdrawn, else their digest
    as they are matched (`said_digest`: another agent's, a watch's news -- a row of the turn it came in, which Chat holds
    by its message alone, matching a send or a held message with it by its words), and its sender's texts digests as an
    outline's are (`_outlined_sender`: what it is shown by, not its words again). What Chat's backend keeps of a
    session's user messages beside the turns' starts (step 36's (B))."""
    return _openings(conn, channel, _kept(conn, channel), _Senders(conn, channel), before)[1]


def openings_and_others(conn: sqlite3.Connection, channel: str, before: int) -> Tuple[List[Dict[str, Any]],
                                                                                         List[List[Any]]]:
    """`opening_list` and `others_before` of row `before`, the turns' starts worked out once."""
    return _openings(conn, channel, _kept(conn, channel), _Senders(conn, channel), before)


def _openings(conn: sqlite3.Connection, channel: str, k: _Kept, who: _Senders,
              before: Optional[int] = None) -> Tuple[List[Dict[str, Any]], List[List[Any]]]:
    """(`opening_list`, `others_before` of row `before`: none where None)."""
    started = _starts(conn, channel, k, who)
    at = {row: when for row, _, when in k.words}
    out: List[Dict[str, Any]] = []
    for row, words, sender in started:
        item: Dict[str, Any] = {"row": row, "at": at.get(row), "text": words, "kind": k.kinds.get(row) or "user"}
        if sender is not None:
            item["sender"] = sender
        out.append(item)
    if before is None:
        return out, []
    opens = {r for r, _, _ in started}
    gone = {w["row"] for w in ev.withdrawn(conn, channel)}
    harness: Optional[str] = None
    others: List[List[Any]] = []
    for row, words, when in k.words:
        if row >= before:
            break
        if row in opens:
            continue
        sender = who.of(row, words, when)
        theirs = _theirs(sender)
        said = k.said.get(row) if theirs else True
        if said is None:
            harness = harness if harness is not None else (ev.agent_harness(conn, channel) or "")
            said = k.said[row] = _said_by_user(conn, row, harness or None)
        whole = row in gone or theirs
        others.append([row, when, k.kinds.get(row) or "user", words if whole else said_digest(words),
                       sender if whole or sender is None else _outlined_sender(sender), 1 if said else 0])
    return out, others


#: The records Chat matches a message by the words of (chat.ts's record and meanwhile, sends.ts's sends, senders.ts's
#: fromWhom): of these, each whose message is stored sent with its words' digest (`stored_words`).
SAID_RECORDS = frozenset({"chat_sent", "message_queued", "message_sent", "delivered"})
#: Of those, the records of a send by its id (`cid`): stored once a chat_stored record names it -- Chat links each send
#: to the one message it was stored as (chat.ts's sortedOut), so another of the same words may be its own, not stored.
BY_CID = frozenset({"chat_sent", "delivered"})
#: The keys of a record's payload that hold its message's words.
SAID_KEYS = ("text", "words")
#: chat.ts's SENT_BEFORE: how long before a record's time its message may have been stored, at most.
SENT_BEFORE = 1.0


def stored_words(conn: sqlite3.Connection, channel: str, events: List[Dict[str, Any]]) -> None:
    """A first read's records as Chat's backend is sent them (step 36's B2: "what is not stored yet, by state"): each
    whose message is stored -- a send's (BY_CID) once a chat_stored record names it, the harness's records of messages
    held and sent once a user message of the same words as matched (`said`), not left out, was stored at most
    SENT_BEFORE before it, as Chat matches those -- with its words' digest as matched (`said_digest`), and its sender's
    texts digests:
    Chat matches it with a message it shows by them alone (outline.ts's `sameSaid`), and draws only those not stored (an
    opening, what waits) -- sent whole. A send of a command (its words begin with "/", which Chat's sends leave out) and
    a take-back's record whole. The agent's own messages to other actors before the latest turn (`actor_message`: rows
    of turns Chat holds by their messages alone, read whole again once one is read -- agent.ts) their words' digest.
    Changed in place."""
    k = _kept(conn, channel)
    who = _Senders(conn, channel)
    gone = left_out(conn, channel)
    harness: Optional[str] = None
    started = _starts(conn, channel, k, who)
    first = started[-1][0] if started else 1
    stored: Dict[str, float] = {}                          # (each words' newest storing)
    for row, words, at in k.words:
        if row in gone or at is None:
            continue
        if _theirs(who.of(row, words, at)):
            got = k.said.get(row)
            if got is None:
                harness = harness if harness is not None else (ev.agent_harness(conn, channel) or "")
                got = k.said[row] = _said_by_user(conn, row, harness or None)
            if not got:
                continue                                   # (a note of its harness's own: no message Chat shows)
        key = said(words)
        stored[key] = max(stored.get(key, at), at)

    def is_stored(text: str, at: Any) -> bool:
        when = stored.get(said(text))
        return when is not None and isinstance(at, (int, float)) and when >= at - SENT_BEFORE

    linked = _linked(conn, channel)
    for e in events:
        if not isinstance(e.get("payload"), dict):
            continue
        p = _dict(e.get("payload"))
        typ = e.get("type")
        if typ == "actor_message":
            if int(e.get("row") or 0) < first and isinstance(p.get("text"), str):
                p["text"] = said_digest(p["text"])
            continue
        if typ not in SAID_RECORDS:
            continue
        texts: List[str] = [str(p[k]) for k in SAID_KEYS if isinstance(p.get(k), str)]
        if not texts or any(x.strip().startswith("/") for x in texts):
            continue
        if typ in BY_CID:
            if p.get("cid") not in linked:
                continue                                   # (its message not stored as its send's yet)
        elif not all(is_stored(x, p.get("at")) for x in texts):
            continue
        for key in SAID_KEYS:
            if isinstance(p.get(key), str):
                p[key] = said_digest(p[key])
        if isinstance(p.get("sender"), dict):
            p["sender"] = _outlined_sender(_dict(p.get("sender")))


def _linked(conn: sqlite3.Connection, channel: str) -> Set[Any]:
    """The ids of the channel's sends stored as a message (its chat_stored records' `cid`)."""
    tid = query.type_ids(conn, ["chat_stored"]).get("chat_stored")
    if tid is None:
        return set()
    out: Set[Any] = set()
    for (raw,) in conn.execute(f"SELECT e.payload_json FROM events e WHERE ifnull(e.{ev.agent_log.CHANNEL}, '') = ? "
                               f"AND +e.event_type_id = ?", (channel, tid)):
        try:
            got = json.loads(raw) if raw else None
        except ValueError:
            continue
        cid = _dict(got).get("cid")
        if cid is not None:
            out.add(cid)
    return out


def tail(conn: sqlite3.Connection, channel: str, steps: int = TAIL, before: Optional[int] = None,
         preview: Optional[int] = ev.PREVIEW, uncut: Optional[Sequence[str]] = None,
         reads_after: Optional[int] = None) -> Dict[str, Any]:
    """A page of the latest turn -- the one before row `before` -- as Chat draws it (module doc): an events page (events.py's
    `page`'s keys) whose `events` are what is drawn of the turn, whole, and `outline` the rest of its conversation's events,
    outlined (`_compact`); `first` its start, `tail_from` the first row of its newest events, `turn_count` the turns up
    to it. The latest turn's outline kept and read on from the newest row kept (module doc)."""
    top = query.high_water(conn)
    upper = top if before is None else min(top, int(before) - 1)
    out: Dict[str, Any] = {"events": [], "outline": _compact([]), "first": 1, "next": upper, "more": False,
                           "newest": top, "remade": False, "withdrawn": [], "reads": [],
                           "reads_next": max(reads_after or 0, 0), "reads_more": False, "spans": [], "tail_from": None,
                           "turn_count": 0}
    k = _kept(conn, channel)
    who = _Senders(conn, channel)
    got = [r for r, _, _ in _starts(conn, channel, k, who) if r <= upper]
    first = got[-1] if got else 1
    out.update(first=first, turn_count=len(got), withdrawn=ev.withdrawn(conn, channel))
    with k.lock:
        turn = k.turn if k.turn is not None and k.turn.first == first and k.turn.upto <= upper else _Turn(first)
        _read_on(conn, channel, turn, upper, k, who)
        if upper == top:
            k.turn = turn                                  # (the latest turn's, kept)
        rows, lines, marks = list(turn.rows), list(turn.lines), list(turn.marks)
    if not rows:
        return out
    keep, cut = _kept_whole(rows, marks, first, steps)
    keep.update(answer_ends(lines))                        # (its replies before it went on: drawn where they came)
    gone = {w["row"] for w in out["withdrawn"]}
    keep.update(i for i, r in enumerate(rows) if r in gone)  # (a message taken back: its words read for what it was)
    whole = ev.span(conn, channel, first, upper, SKIP, preview, uncut, rows=[rows[i] for i in sorted(keep)])
    out["events"] = whole
    out["outline"] = _compact([lines[i] for i in range(len(rows)) if i not in keep])
    out["tail_from"] = rows[cut] if cut < len(rows) else None
    if reads_after is not None:
        out["reads"], out["reads_next"], out["reads_more"] = ev.reads(conn, channel, int(reads_after), first, ev.MOST)
    _bound()
    return out


def _read_on(conn: sqlite3.Connection, channel: str, turn: _Turn, upper: int, k: _Kept, who: _Senders) -> None:
    """`turn` read on to row `upper`, each new event outlined and marked -- read lean, none of its bodies cut (an
    outline sends none: a script's input its digest, of the whole) -- and each of its user messages whose sender is no
    longer its outline's (a delivery or a firing recorded since) outlined again."""
    if upper > turn.upto:
        added = ev.span(conn, channel, turn.upto + 1, upper, SKIP, None, None, lean=True, changed_programs=True)
        changed = {r for e in added for r in e["properties"].get("program_rows", ()) if turn.first <= r <= turn.upto}
        if changed:
            # Previously hidden standalone programs can reappear when another run claims the same slot.
            by_row = dict(zip(turn.rows, zip(turn.lines, turn.marks)))
            for row in changed:
                old = by_row.pop(row, None)
                if old is not None:
                    turn.size -= len(json.dumps(old[0], separators=(",", ":")))
            for e in ev.span(conn, channel, turn.first, turn.upto, SKIP, None, None, lean=True, rows=sorted(changed)):
                line = outlined(e)
                by_row[e["row"]] = (line, _marks(e))
                turn.size += len(json.dumps(line, separators=(",", ":")))
            turn.rows = sorted(by_row)
            turn.lines = [by_row[r][0] for r in turn.rows]
            turn.marks = [by_row[r][1] for r in turn.rows]
        for e in added:
            if e["type"] in event_types.EXEC_RECORDS and not e["parts"]:
                continue
            line = outlined(e)
            turn.rows.append(e["row"])
            turn.lines.append(line)
            turn.marks.append(_marks(e))
            turn.size += len(json.dumps(line, separators=(",", ":")))
        turn.upto = upper
    words = {row: (w, at) for row, w, at in k.words if turn.first <= row <= turn.upto}
    stale = [i for i, row in enumerate(turn.rows)
             if row in words and _sender_of(turn.lines[i]) != _outlined_sender(who.of(row, *words[row]))]
    if stale:
        again = {e["row"]: e for e in ev.span(conn, channel, turn.first, turn.upto, SKIP, None, None, lean=True,
                                                rows=[turn.rows[i] for i in stale])}
        for i in stale:
            e = again.get(turn.rows[i])
            if e is not None:
                turn.lines[i], turn.marks[i] = outlined(e), _marks(e)


def _outlined_sender(sender: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """A sender as an outline says it (`_part`): its texts digests."""
    return None if sender is None else {k: (digest(v) if k in TEXTS else v) for k, v in sender.items()}


def _sender_of(line: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Who an outlined user message is from (its first part of the user's words'), as `_read` said it."""
    told = next((p for p in _parts(line) if p.get("kind") == "text" and p.get("role") == "user"), None)
    if told is None or not isinstance(told.get("sender"), dict):
        return None
    return {k: v for k, v in _dict(told.get("sender")).items()}


def _marks(e: Dict[str, Any]) -> Marks:
    """What `tail` decides by, of an event: whether it is a step Chat may draw at a turn's end, a message of the agent's,
    a persistent one; the ids of its calls, of its results, and of those of its results that are errors; whether it says
    what a turn's head draws (`_heads`)."""
    ps = _parts(e)
    track = e["type"] != "exec_call"  # completed child commands count, but the program owns the running state
    return (any(_said(p) or _thought(p) or _received(p) for p in ps), any(_said(p) for p in ps),
            any(_said(p) and p.get("message_type") == PERSISTENT for p in ps),
            tuple(p.get("id") for p in ps if track and p.get("kind") == "call" and p.get("id")),
            tuple(p.get("id") for p in ps if p.get("kind") == "result" and p.get("id")),
            tuple(p.get("id") for p in ps if p.get("kind") == "result" and p.get("id") and p.get("error")),
            any(_heads(p) for p in ps))


def _heads(p: Dict[str, Any]) -> bool:
    """Whether a part says what a turn's head draws or what a note's own text alone tells (heads.ts's pass): a command's
    output printed (its `output`, drawn under the user's command) or an app's message given as it worked (who it is
    from, read from its text) -- kept whole wherever it came."""
    said = _dict(p.get("said"))
    if p.get("kind") == "progress":                        # (what a call still running printed so far: its output)
        return True
    return p.get("kind") == "note" and (said.get("kind") == "command_output" or p.get("name") == "context_stream")


def _kept_whole(rows: List[int], marks: List[Marks], first: int, steps: int) -> Tuple[Set[int], int]:
    """Which of a turn's events a tail holds whole (module doc), and where its newest begin -- with every call whose
    result has not come (at work: what the turn's work says it is doing, its helpers), and the calls of its newest
    results back to the first that is no error (how its calls last ended, and how many failed since: work.ts's
    `summary`, which reads each call's kind of work from it whole)."""
    newest = [i for i, r in enumerate(rows) if r != first]
    cut = newest[-steps] if len(newest) > steps else (newest[0] if newest else len(rows))
    drawn_as = [i for i in newest if marks[i][0]]
    if drawn_as:                                           # (the latest steps Chat may draw, whatever came after them)
        cut = min(cut, drawn_as[-LATEST] if len(drawn_as) > LATEST else drawn_as[0])
    keep: Set[int] = {0} if rows[0] == first else set()
    keep.update(range(cut, len(rows)))
    results = {cid for i in keep for cid in marks[i][4]}
    came = {cid for mk in marks for cid in mk[4]}
    for i in range(len(rows) - 1, -1, -1):                 # (its newest results, back to one that is no error)
        if marks[i][4]:
            results.update(marks[i][4])
            if any(cid not in marks[i][5] for cid in marks[i][4]):
                break
    for i in range(len(rows)):
        if i in keep:
            continue
        if any(cid in results or cid not in came for cid in marks[i][3]):
            keep.add(i)                                    # (a result of the newest, or none come yet: its call)
        elif marks[i][2]:
            keep.add(i)                                    # (a persistent message: drawn where it came)
        elif marks[i][6]:
            keep.add(i)                                    # (what a turn's head draws, wherever it came: its output)
    texts = [i for i in range(len(rows)) if marks[i][1]]
    if texts:
        keep.add(texts[-1])                                # (its last message)
    return keep, cut


def answer_ends(lines: Sequence[Dict[str, Any]]) -> Set[int]:
    """Of a turn's events -- their outlines, or the events: their parts are read alike -- the indexes of those holding a
    message an answer of the agent's ended with, no call of that answer after it: its reply then, which Chat shows whole
    where it came though a message not the user's started it working again in the same turn (@lighthouse/turns' ends.ts's
    `endsAnswer` and `answerGoesOn`, Chat's laid.ts). Such a message is the agent's own words in an agent_message event
    (none a call's: chat_say's; none a script's or a program's, in their call's events); what comes next tells -- a call
    (chat_say's too, a text of the call's id) or a call's result, its answer went on; anything else (a message to the
    agent, a notice, a note, its next message), it ended there; a thought or a message with no words, nothing. A model
    ends its turn with an answer that calls no tool, whatever its harness. The latest such message, nothing after it
    yet, is none of them: its answer may go on. Read of one turn (a tail's): heads.ts marks none before the user's next
    turn, a turn's last message drawn whole as its last."""
    out: Set[int] = set()
    ending: Optional[int] = None
    for i, e in enumerate(lines):
        for p in _parts(e):
            if ending is not None:
                goes_on = _goes_on(p)
                if goes_on is not None:
                    if not goes_on:
                        out.add(ending)
                    ending = None
            if e.get("type") == "agent_message" and _said(p) and not p.get("id"):
                ending = i
    return out


def _goes_on(part: Dict[str, Any]) -> Optional[bool]:
    """What a part after a message of the agent's says of the answer it was in (`answer_ends`): True, it went on; False,
    it ended; None, nothing."""
    kind, mine = part.get("kind"), part.get("kind") == "text" and part.get("role") == "assistant"
    if kind == "thinking" or (mine and not part.get("id") and not _said(part)):
        return None
    return kind in ("call", "result", "progress") or (mine and bool(part.get("id")))


def _compact(lines: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Outlined events as a page sends them: {types, props, names, ids, senders, events} -- each event [row (after the
    first, how far after the one before), its type's index, at, its properties' index (-1: none), its parts], each
    part's call name, call id and sender an index into the tables beside them, a call's input left out where it is
    none and its view where its shape is "other" (what a pass reads of one with none: parts.ts's `view`, `input ??
    null`). @lighthouse/turns' outline.ts puts them back."""
    tables: Dict[str, Dict[str, int]] = {"types": {}, "props": {}, "names": {}, "ids": {}, "senders": {}}
    values: Dict[str, List[Any]] = {"props": [], "senders": []}

    def at(table: str, key: str, value: Any = None) -> int:
        got = tables[table].get(key)
        if got is None:
            got = tables[table][key] = len(tables[table])
            if table in values:
                values[table].append(value)
        return got

    events: List[List[Any]] = []
    last = 0
    for line in lines:
        parts: List[Dict[str, Any]] = []
        for p in _parts(line):
            q = dict(p)
            if isinstance(q.get("name"), str):
                q["name"] = at("names", q["name"])
            if isinstance(q.get("id"), str):
                q["id"] = at("ids", q["id"])
            if isinstance(q.get("sender"), dict):
                q["sender"] = at("senders", json.dumps(q["sender"], sort_keys=True), q["sender"])
            if "input" in q and q["input"] is None:
                del q["input"]
            if q.get("view") == {"shape": "other"}:
                del q["view"]
            parts.append(q)
        props = _dict(line.get("properties"))
        row = int(line["row"])
        events.append([row - last if events else row, at("types", str(line["type"])), line["at"],
                       at("props", json.dumps(props, sort_keys=True), props) if props else -1, parts])
        last = row
    return {"types": list(tables["types"]), "props": values["props"], "names": list(tables["names"]),
            "ids": list(tables["ids"]), "senders": values["senders"], "events": events}


def _parts(event: Dict[str, Any]) -> List[Dict[str, Any]]:
    """An event's parts (none: [])."""
    got = event.get("parts")
    return [p for p in cast(List[Any], got) if isinstance(p, dict)] if isinstance(got, list) else []


def _dict(value: Any) -> Dict[str, Any]:
    """`value` where it is a dict, else {}."""
    return cast(Dict[str, Any], value) if isinstance(value, dict) else {}


def _thought(part: Dict[str, Any]) -> bool:
    """Whether a part is a thought of the agent's with words (heads.ts's reply of kind thinking)."""
    return part.get("kind") == "thinking" and bool(str(part.get("text") or "").strip())


def _received(part: Dict[str, Any]) -> bool:
    """Whether a part is another's message given to the agent (heads.ts's givenAsRow: a received row, a notice) -- or a
    note of one: a subagent's report, another session's message (parts.ts's `note`: a step of the turn, drawn under the
    switch of other agents' messages)."""
    if part.get("kind") == "note":
        return _dict(part.get("said")).get("kind") in ("agent_report", "peer_message")
    return part.get("kind") == "text" and part.get("role") == "user" and isinstance(part.get("sender"), dict)


def _said(part: Dict[str, Any]) -> bool:
    """Whether a part is a message of the agent's (heads.ts's reply of kind text)."""
    return part.get("kind") == "text" and part.get("role") == "assistant" and bool(str(part.get("text") or "").strip())


def outlined(event: Dict[str, Any]) -> Dict[str, Any]:
    """An event's outline (module doc): its row, type, time, the properties the passes read (its kind, its words'
    digest -- of them as they are matched: `said_digest` -- the call it loaded a skill by) and its parts' outlines
    (`_part`)."""
    props = _dict(event.get("properties"))
    kept = {k: (said_digest(props[k]) if k == "words" else props[k]) for k in ("kind", "words") if k in props}
    if props.get("kind") == "skill" and "call_id" in props:
        kept["call_id"] = props["call_id"]                 # (the call its skill was loaded by: lean.ts's loaded_by)
    return {"row": event["row"], "type": event["type"], "at": event["at"], "properties": kept,
            "parts": [_part(p) for p in _parts(event)], "outline": True}


#: What an outline keeps of a part as it is: what the passes tell parts apart by, short.
KEEP = ("kind", "role", "id", "parent", "name", "message_type", "error", "loaded_by")
#: Of a note's `said.detail`, what heads.ts's note reads (parts.ts's NEEDS): its texts digests.
DETAIL = ("from", "name", "args", "text", "instructions")


def _part(part: Dict[str, Any]) -> Dict[str, Any]:
    """A part's outline: what a pass reads of it (KEEP), its texts digests -- a call's input left out but a skill's
    (the name its note is drawn by) and a script's (a text: what says its calls are a script's, its digest), its view
    its shape (and a skill's name), a program's calls each its view's; a result's subagent started, waits and pages
    made; a note's said (its kind, and the detail its note reads); a message's sender."""
    out: Dict[str, Any] = {k: part[k] for k in KEEP if k in part}
    if "text" in part and part.get("kind") != "result":   # (a result's words: its output, drawn of the newest alone)
        out["text"] = digest(part["text"])
    shape = _shape(part)
    view = _dict(part.get("view"))
    if isinstance(part.get("view"), dict):
        out["view"] = {"shape": shape, **({"name": view["name"]} if shape == "skill" and "name" in view else {})}
    if "input" in part:
        v = part["input"]
        out["input"] = digest(v) if isinstance(v, str) else (v if shape == "skill" else None)
    calls = part.get("calls")
    if isinstance(calls, list):
        out["calls"] = [{"view": {"shape": _shape(c), **({"name": _dict(c.get("view")).get("name")}
                                                         if _shape(c) == "skill" else {})}}
                        for c in (_dict(x) for x in cast(List[Any], calls) if isinstance(x, dict))]
    spawned = _dict(part.get("spawned"))
    if spawned:
        out["spawned"] = {k: spawned[k] for k in ("id", "name", "later", "actor") if k in spawned}
    waited = part.get("waited")
    if isinstance(waited, list):
        out["waited"] = [{"id": w.get("id"), "text": digest(w.get("text"))}
                         for w in (_dict(x) for x in cast(List[Any], waited) if isinstance(x, dict))]
    if part.get("artifacts"):
        out["artifacts"] = part["artifacts"]
    if isinstance(part.get("said"), dict):
        said = _dict(part.get("said"))
        detail = _dict(said.get("detail"))
        out["said"] = {"kind": said.get("kind"),
                       "detail": {k: (digest(detail[k]) if k in TEXTS else detail[k]) for k in DETAIL if k in detail}}
    sender = _dict(part.get("sender"))
    if isinstance(part.get("sender"), dict):               # (who it is from: not its words, the message's own)
        out["sender"] = {k: (digest(v) if k in TEXTS else v) for k, v in sender.items()}
    return out


def _shape(part: Dict[str, Any]) -> Any:
    return _dict(part.get("view")).get("shape") if isinstance(part.get("view"), dict) else None
