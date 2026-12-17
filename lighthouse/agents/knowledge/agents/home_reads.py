"""The home's agents as a group's log says them (DESIGN.md, "Step 20c", phase 5: the home read on read models): the
SQL the view's home read runs, each answer the store's typed record -- what the view's home.py fills with the sessions
started here and every agent's status, and makes the wire's records of once, at the end (the view's records.py).

    AgentRead                 an agent of a database as the home lists it, read from its log: its events and model
                              calls, their sizes, its process (the one of its newest call that named one, `called`; the
                              one that holds it open, `holder`), its harness, last message, recap and name, its latest
                              activity -- or, `started`, one started here with no event yet, of its row alone
    agents_of(conn, now, only)  each agent of the database (`only`: those channels), newest created first
    process_of(conn, channel)   the process of its newest call that named one, or that holds it open now: Process
    names_of(conn)            each channel's name: NameRead (kept while no name is written: `_kept`)
    starts_of(conn), started(start)
                              each channel's `started_by` record, where an agent started it; who, and whether as a
                              subagent
    has_conversation(conn, channel)
                              whether the database holds a conversation of the agent (a model call, or an event of its
                              conversation)
    read_sent(conn, read_id), running_builds(conn)
                              what a read sent, all told; the channels a build runs for

Each record a slots dataclass, read by attribute; `wire` the JSON a part of the home's record says of it (NameRead's,
RecapRead's, HolderRead's: a holder of the platform's own marked `platform`)."""

import os
import sqlite3
import threading
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Set, Tuple, cast

from lighthouse.agents.execution import harnesses as kinds
from lighthouse.agents.model.agent import HarnessName
from lighthouse.agents.model.home_agent import HolderRead as HolderRead      # (the model's since step 22.5b)
from lighthouse.agents import db
from lighthouse.agents.knowledge.agents import agent_records
from lighthouse.agents.knowledge.history import senders
from lighthouse.agents import log as agent_log
from lighthouse.agents.model import event_types
from lighthouse.agents.model import sender as sender_kinds
from lighthouse.utils.processes import recorded

def _alive(pid: Any, started: Any) -> Optional[bool]:
    """Whether the process recorded runs (the utility's `alive`, asked as it is now: its pid and start untyped)."""
    got: Optional[bool] = cast(Any, recorded).alive(pid, started)
    return got


@dataclass(slots=True)
class NameRead:
    """A channel's name: the reader's (`by` "user"), else the newest another gave (its harness's, the platform's)."""
    text: str
    by: Optional[str]

    def wire(self) -> Dict[str, Any]:
        return {"text": self.text, "by": self.by}


@dataclass(slots=True)
class RecapRead:
    """What its harness said it did while the user was away, cut to a line, and when."""
    text: str
    at: Optional[float]

    def wire(self) -> Dict[str, Any]:
        return {"text": self.text, "at": self.at}



@dataclass(slots=True)
class Process:
    """The process ag recorded with an agent's newest call that named one (`called`), or that holds it open now
    (`holder`): its pid, whether it runs (None: not known), since when it has it."""
    pid: Optional[int] = None
    alive: Optional[bool] = None
    since: Optional[float] = None
    called: bool = False
    holder: Optional[HolderRead] = None


@dataclass(slots=True)
class AgentRead:
    """An agent of a database as the home lists it (module doc). `pid`, `alive` and `since` are its process's: of its
    newest call that named one (`called`), or of the process that holds it open (`holder`), which comes first; `since`
    said only where one of them is known. `watch`, the process seen running, which the home's reads watch (the index's).
    `started`: one started here with no event yet (the view's, of its row alone): no `pid`, `alive` nor `said_at` then.
    `started_by`: the agent that started it, where one did (`lighthouse actors new`: its `started_by` record); `subagent`:
    as a subagent of that agent's (the record's `subagent`, step 26)."""
    channel: str
    events: int = 0
    created: Optional[float] = None
    last_event: Optional[float] = None
    reads: int = 0
    last_read: Optional[float] = None
    cwd: Optional[str] = None
    tasks: int = 0
    est_tokens: Optional[int] = None
    real_tokens: Optional[int] = None
    limit_tokens: Optional[int] = None
    sent_tokens: Optional[int] = None
    pid: Optional[int] = None
    alive: Optional[bool] = None
    since: Optional[float] = None
    called: bool = False
    holder: Optional[HolderRead] = None
    harness: Optional[HarnessName] = None
    last_user_message: Optional[str] = None
    last_user_by: Optional[Dict[str, Any]] = None    # (step 30) who that message is from (its delivery's Sender)
    recap: Optional[RecapRead] = None
    name: Optional[NameRead] = None
    last: Optional[float] = None
    building: bool = False
    said_at: Optional[float] = None
    watch: Optional[Tuple[Any, Any]] = None
    started: bool = False
    started_by: Optional[str] = None
    subagent: bool = False

    def took(self, p: "Process") -> None:
        """Its process as `_called_from` / `_holders` found it, as the wire's `update`s laid it out."""
        if p.called:
            self.pid, self.alive, self.since, self.called = p.pid, p.alive, p.since, True
        if p.holder is not None:
            self.holder, self.pid, self.alive, self.since = p.holder, p.pid, True, p.since


def _only(column: str, channels: Optional[Set[str]]) -> str:
    """A predicate for the selected channels; the caller binds them in the same order."""
    return "" if channels is None else f" AND {column} IN ({', '.join('?' for _ in channels)})"


#: (2026-12-15) Each agent's events as an agent's own read last found them (`spans`): {(the database file's device and
#: inode, channel): (the newest row covered and when it was stored, how many rows to it and the sum of their ids, first,
#: last)}.
_SPANS: Dict[Tuple[int, int, str], Tuple[int, Optional[str], int, int, Optional[str], Optional[str]]] = {}
_SPANS_LOCK = threading.Lock()
_SPANS_MOST = 4096


def spans(conn: sqlite3.Connection, channels: Set[str]) -> Dict[str, Tuple[int, Optional[str], Optional[str]]]:
    """{channel: (how many of its events are its conversation, when the first and the last were stored)} for each of
    `channels` that has one -- what `agents_of` reads them by, an agent's own read (agent_now, polled) at that.
    Counting them and their first and last times reads every row of the conversation (0.33 s for 37,508); so what the
    last read found is kept, and each read takes only the rows newer than it covered, from the conversation's index.
    What it covered is checked first, by how many rows it held and the sum of their ids, both from the index alone, and
    when its newest row was stored: a row taken out (pruned) or come in below the newest (synced late) changes the
    first two, the newest taken out and its id given again (SQLite gives the newest id again, never an older one) the
    last -- and it is all read again. A database file put in place anew (a copy made again) is another file: none of it
    kept. Rows' times are never changed once stored (only their token counts are), so what is kept is what a full read
    would find."""
    out: Dict[str, Tuple[int, Optional[str], Optional[str]]] = {}
    file = conn.execute("PRAGMA database_list").fetchone()
    try:
        st = os.stat(file[2]) if file is not None and file[2] else None
    except OSError:
        st = None
    channel = f"ifnull(e.{agent_log.CHANNEL}, '')"
    for ch in channels:
        key = (st.st_dev, st.st_ino, ch) if st is not None else None
        with _SPANS_LOCK:
            kept = _SPANS.get(key) if key is not None else None
        hi, hi_at, n, ids, first, last = 0, None, 0, 0, None, None       # (none kept: all read)
        if kept is not None:
            held = conn.execute(f"SELECT count(*), total(e.row_id) FROM events e WHERE {channel} = ? AND e.row_id <= ? "
                                f"AND {agent_log.NOT_RECORD}", (ch, kept[0])).fetchone()
            newest = conn.execute("SELECT inserted_at FROM events WHERE row_id = ?", (kept[0],)).fetchone() \
                if kept[0] else None
            if (held[0], int(held[1])) == (kept[2], kept[3]) and (newest[0] if newest is not None else None) == kept[1]:
                hi, hi_at, n, ids, first, last = kept   # (else a row taken out, come in below, or the newest's id given
                #                                         again: all read again)
        for row, at in conn.execute(f"SELECT e.row_id, e.inserted_at FROM events e WHERE {channel} = ? AND e.row_id > ? "
                                    f"AND {agent_log.NOT_RECORD}", (ch, hi)):
            if row > hi:
                hi, hi_at = row, at
            n, ids = n + 1, ids + row
            first = at if first is None or (at is not None and at < first) else first
            last = at if last is None or (at is not None and at > last) else last
        if key is not None:
            with _SPANS_LOCK:
                if len(_SPANS) >= _SPANS_MOST:
                    _SPANS.clear()
                _SPANS[key] = (hi, hi_at, n, ids, first, last)
        if n:
            out[ch] = (n, first, last)
    return out


def running_builds(conn: sqlite3.Connection, only: Optional[Set[str]] = None) -> Set[str]:
    if "_builds" not in agent_log.tables(conn):
        return set()
    return {str(r[0]) for r in conn.execute("SELECT channel_key FROM _builds WHERE status = 'running'" +
                                            _only("channel_key", only), tuple(only or ()))}


def has_conversation(conn: sqlite3.Connection, channel: str) -> bool:
    """Whether the database holds a conversation of the agent `channel`: a model call of it (`_reads`), or an event of its
    conversation. What it was only told (TOLD: an app's notes of what the user does in it, written before its first
    call) and the records of it (its name, its app attached) are none. sqlite3.Error: the database could not be read."""
    if agent_log.CHANNEL in agent_log.columns(conn, "_reads") and conn.execute(
            f"SELECT 1 FROM _reads WHERE ifnull({agent_log.CHANNEL}, '') = ? LIMIT 1", (channel,)).fetchone():
        return True
    if agent_log.CHANNEL not in agent_log.columns(conn, "events"):
        return False
    return conn.execute(f"SELECT 1 FROM events e WHERE ifnull(e.{agent_log.CHANNEL}, '') = ? AND {agent_log.NOT_RECORD} "
                        f"AND e.event_type_id NOT IN (SELECT event_type_id FROM event_types WHERE name IN ({agent_log.TOLD_SQL})) "
                        f"LIMIT 1", (channel,)).fetchone() is not None


#: The runtime's facts after which a discarded channel is an agent again: a session made for it, or its row changed.
REVIVED = (event_types.SESSION_MADE, event_types.SESSION_STATE)


def discarded(conn: sqlite3.Connection, only: Optional[Set[str]] = None) -> Set[str]:
    """The channels (of `only`) that are discarded: no agent of the list, as the state has it (state/step.py's
    `listed`). One whose newest `session_discarded` record has after it no event of its conversation and no fact of a
    session of it (REVIVED). The runtime writes that record of a session that never started; one written of a channel
    that has a conversation takes it off the list, its events kept -- a channel made by mistake, a session's calls
    filed apart from their agent's."""
    newest = dict(conn.execute(
        f"SELECT e.{agent_log.CHANNEL}, max(e.row_id) FROM events e JOIN event_types t ON t.event_type_id = e.event_type_id "
        f"WHERE t.name = ? AND e.{agent_log.CHANNEL} IS NOT NULL" + _only(f"ifnull(e.{agent_log.CHANNEL}, '')", only) +
        f" GROUP BY e.{agent_log.CHANNEL}", (event_types.SESSION_DISCARDED, *(only or ()))))
    revived = ", ".join(f"'{t}'" for t in REVIVED)
    return {ch for ch, row in newest.items() if conn.execute(
        f"SELECT 1 FROM events e WHERE ifnull(e.{agent_log.CHANNEL}, '') = ? AND e.row_id > ? AND ({agent_log.NOT_RECORD} "
        f"OR e.event_type_id IN (SELECT event_type_id FROM event_types WHERE name IN ({revived}))) LIMIT 1",
        (ch, row)).fetchone() is None}


def agents_of(conn: sqlite3.Connection, now: float, only: Optional[Set[str]] = None) -> List[AgentRead]:
    """The database's agents (`only`: those channels of them alone), newest created first."""
    if agent_log.CHANNEL not in agent_log.columns(conn, "events"):
        return []
    sizes = [c for c in ("est_tokens", "real_tokens", "limit_tokens") if c in agent_log.columns(conn, "_reads")]
    out: Dict[str, AgentRead] = {}
    asked = tuple(only or ())                        # by ifnull(channel, ''), as ag's indexes have it: not every event read
    def which(e: str) -> str:
        return _only(f"ifnull({e}{agent_log.CHANNEL}, '')", only)
    if only is not None:                             # (an agent's own read, polled: what was read before kept: `spans`)
        for ch, (n, first, last) in spans(conn, {c for c in only if c}).items():
            out[ch] = AgentRead(channel=ch, events=n, created=agent_log.seconds(first),
                                last_event=agent_log.seconds(last))
    else:
        for r in conn.execute(f"SELECT {agent_log.CHANNEL} AS ch, count(*) AS n, min(inserted_at) AS first, max(inserted_at) AS last FROM events e "
                              f"WHERE {agent_log.CHANNEL} IS NOT NULL AND {agent_log.NOT_RECORD}{which('e.')} GROUP BY {agent_log.CHANNEL}", asked):
            out[r["ch"]] = AgentRead(channel=r["ch"], events=r["n"], created=agent_log.seconds(r["first"]),
                                     last_event=agent_log.seconds(r["last"]))
    for ch in discarded(conn, only) & set(out):
        del out[ch]
    if agent_log.CHANNEL in agent_log.columns(conn, "_reads"):
        cols = agent_log.columns(conn, "_reads")
        for r in conn.execute(f"SELECT {agent_log.CHANNEL} AS ch, count(*) AS n, max(read_at) AS last FROM _reads WHERE 1{which('')} "
                              f"GROUP BY {agent_log.CHANNEL}", asked):
            if r["ch"] in out:
                a = out[r["ch"]]
                a.reads, a.last_read = r["n"], agent_log.seconds(r["last"])
        cwd = "p_cwd" in cols
        process = [c for c in ("pid", "pid_started") if c in cols]
        for ch, a in out.items():
            last = conn.execute(f"SELECT {', '.join(['read_id'] + sizes + (['p_cwd'] if cwd else []))} FROM _reads "
                                f"WHERE ifnull({agent_log.CHANNEL}, '') = ? ORDER BY read_id DESC LIMIT 1", (ch,)).fetchone()
            if last is not None:
                for k in sizes:
                    setattr(a, k, last[k])
                a.cwd = last["p_cwd"] if cwd else None
                a.sent_tokens = read_sent(conn, last["read_id"])
            if len(process) == 2:                    # the newest call that named its process
                a.took(_called_from(conn, ch))
    if not out:
        return []
    holders = _holders() if only is None else {k: v for ch in out for k, v in _holders(ch).items()}
    for ch, held in holders.items():          # which process has each session open (ag's launcher, its calls)
        if ch in out:
            out[ch].took(held)
    if "tasks" in agent_log.tables(conn):
        for r in conn.execute("SELECT channel_key AS ch, count(*) AS n FROM tasks WHERE 1" +
                              _only("channel_key", only) + " GROUP BY channel_key", asked):
            if r["ch"] in out:
                out[r["ch"]].tasks = r["n"]
    answered: Dict[str, Optional[float]] = {}        # each agent's newest answer, recorded as it came (`reply_*`)
    for ch, t in conn.execute(f"SELECT e.{agent_log.CHANNEL}, max(e.inserted_at) FROM events e JOIN event_types t ON "
                              f"t.event_type_id = {'e' if only is None else '+e'}.event_type_id WHERE t.name IN ('reply_part', "
                              f"'reply_end') AND e.{agent_log.CHANNEL} IS NOT NULL{which('e.')} GROUP BY e.{agent_log.CHANNEL}", asked):
        answered[ch] = max(answered.get(ch) or 0, agent_log.seconds(t) or 0) or None
    building = running_builds(conn, only)
    user_at: Dict[str, Optional[float]] = {}         # when each agent's newest user message was stored
    words = "e.p_words" if "p_words" in agent_log.columns(conn, "events") else "NULL"
    # each agent's newest user messages (USERS_KEPT), newest first: its row, its words as typed or its text, when stored
    # -- what it was last asked is among them (`asked_of`)
    candidates: Dict[str, List[Tuple[int, Tuple[Optional[str], Optional[str]], Optional[float]]]] = {}
    withdrawn = withdrawn_rows(conn, only)                 # (the home index's way: its newest USERS_KEPT, less those taken back)
    for ch, text, payload, said, stored, row in conn.execute(   # not a background agent's report, which comes as one (HANDBACK)
            f"SELECT ch, text, payload, said, stored, row FROM (SELECT e.{agent_log.CHANNEL} AS ch, e.text AS text, "
            f"e.payload_json AS payload, {words} AS said, e.inserted_at AS stored, e.row_id AS row, ROW_NUMBER() OVER "
            f"(PARTITION BY e.{agent_log.CHANNEL} ORDER BY e.row_id DESC) AS k FROM events e JOIN event_types t ON "
            f"t.event_type_id = e.event_type_id WHERE t.name = 'user_message' AND ifnull(e.text, '') NOT LIKE "
            f"'%[Subagent hand-back]%'{which('e.')}) WHERE k <= {USERS_KEPT} ORDER BY ch, row DESC", asked):
        if row in withdrawn:
            continue
        typed = (said, None) if said is not None else (None, (text if text else agent_log.readable(payload)) or "")
        candidates.setdefault(ch, []).append((row, typed, agent_log.seconds(stored)))
    for ch, text, payload, said, stored, row in conn.execute(   # every one of them taken back: the newest kept
            f"SELECT e.{agent_log.CHANNEL}, e.text, e.payload_json, {words}, e.inserted_at, e.row_id FROM events e JOIN event_types t ON t.event_type_id = e.event_type_id "
            f"WHERE t.name = 'user_message' AND e.row_id IN (SELECT max(e2.row_id) FROM events e2 "
            f"JOIN event_types t2 ON t2.event_type_id = e2.event_type_id WHERE t2.name = 'user_message' "
            f"AND ifnull(e2.text, '') NOT LIKE '%[Subagent hand-back]%'{agent_log.kept(agent_log.tables(conn), 'e2')}{which('e2.')} GROUP BY e2.{agent_log.CHANNEL})", asked):
        if ch not in candidates:
            typed = (said, None) if said is not None else (None, (text if text else agent_log.readable(payload)) or "")
            candidates[ch] = [(row, typed, agent_log.seconds(stored))]
    for ch, kept_rows in candidates.items():         # the newest: when a message last came (said_at)
        user_at[ch] = kept_rows[0][2]                # and when ag stored it: as a read began, before its context is built
    recaps: Dict[str, RecapRead] = {}                # each agent's newest recap (Claude Code's, while the user was away)
    found = [(ch, at, (agent_log.parsed(raw) or {}).get("text")) for ch, at, raw in conn.execute(
        f"SELECT e.{agent_log.CHANNEL}, e.inserted_at, e.payload_json FROM events e WHERE e.row_id IN (SELECT max(x.row_id) FROM "
        f"events x JOIN event_types t ON t.event_type_id = x.event_type_id WHERE t.name = 'recap'{which('x.')} GROUP BY x.{agent_log.CHANNEL})", asked)]
    for ch, made, text in found:
        if ch and (ch not in recaps or (agent_log.seconds(made) or 0) >= (recaps[ch].at or 0)):
            recaps[ch] = RecapRead(text=" ".join((text or "").split())[:600], at=agent_log.seconds(made))
    names = names_of(conn) if only is None else _names_of(conn, only)
    starts = starts_of(conn, only)
    delivered, by_row = senders.deliveries(conn, list(out)), senders.delivered_rows(conn, list(out))   # (step 30)
    fired = senders.firings(conn, list(out))
    for ch, a in out.items():
        a.harness = agent_records.harness_in(conn, ch)
        said, a.last_user_by = asked_of(candidates.get(ch, []), a.harness, delivered.get(ch, {}), by_row.get(ch),
                                        fired.get(ch))
        a.last_user_message = " ".join(said.split())[:600] or None
        a.recap = recaps.get(ch)
        a.name = names.get(ch)
        # its latest activity: its newest call or answer, not a side call's events; its newest event only where it has
        # neither (a harness whose calls ag does not see). One with an answer and no call -- its read log left behind by
        # `ag home merge`, which copies a group's events alone -- is active as of that answer, not of what was stored
        # after it (the answer's own events, an app's note), so a reader who looked at it since sees it not Finished
        a.last = max(a.last_read or 0, answered.get(ch) or 0) or (None if a.reads else a.last_event)
        a.building = ch in building
        a.said_at = user_at.get(ch)          # when the newest message was stored: as a read began, before it is recorded
        a.started_by, a.subagent = started(starts.get(ch))
    return sorted(out.values(), key=lambda a: a.created or 0, reverse=True)   # newest created first


def process_of(conn: sqlite3.Connection, channel: str) -> Process:
    """The process ag recorded with the channel's newest call that named one -- or that holds it open now, which comes
    first: its pid, alive (None: none recorded, or it cannot be told), since (when it began having it) and holder (the
    one that holds it); none of them for none."""
    out = Process()
    if agent_log.CHANNEL in agent_log.columns(conn, "_reads") and {"pid", "pid_started"} <= agent_log.columns(conn, "_reads"):
        got = _called_from(conn, channel)
        if got.called:
            out = got
    held = _holders(channel).get(channel)
    if held is not None:
        out.pid, out.alive, out.since, out.holder = held.pid, held.alive, held.since, held.holder
    return out


def _called_from(conn: sqlite3.Connection, channel: str) -> Process:
    """The process of the channel's newest call that named one: its pid, whether it runs, since (its first call); none
    (not `called`) for none."""
    p = conn.execute(f"SELECT pid, pid_started FROM _reads WHERE ifnull({agent_log.CHANNEL}, '') = ? AND pid IS NOT NULL "
                     f"ORDER BY read_id DESC LIMIT 1", (channel,)).fetchone()
    if p is None:
        return Process()
    since = conn.execute(f"SELECT min(read_at) FROM _reads WHERE ifnull({agent_log.CHANNEL}, '') = ? AND pid = ? AND pid_started = ?",
                         (channel, p[0], p[1])).fetchone()[0]
    return Process(pid=p[0], alive=_alive(p[0], p[1]), since=agent_log.seconds(since), called=True)


#: Execution's table of the sessions' claims in agents.db (lighthouse/agents/execution/runtime/claims.py: context.db's
#: `_open` before step 22.5b), read by its SQL as the read log is.
CLAIMS = "claims"


def claimed(channel: Optional[str] = None) -> List[Tuple[Any, ...]]:
    """[(session, pid, started, opened_by, opened_at)] of every claim (`channel`: its alone), as execution keeps them
    (CLAIMS) -- whether their processes still run is the caller's to ask. sqlite3.Error as the database raises it."""
    with db.reading() as conn:
        if conn is None or not db.has(conn, CLAIMS):
            return []
        return [tuple(r) for r in conn.execute(
            "SELECT session, pid, pid_started, opened_by, opened_at FROM claims"
            + (" WHERE session = ?" if channel is not None else ""), (channel,) if channel is not None else ())]


def _holders(channel: Optional[str] = None) -> Dict[str, Process]:
    """The sessions a process that still runs (or cannot be told not to) holds open (execution's claims), by session
    (`channel`: its alone): its holder, pid, alive (True), since (when it opened it)."""
    return {ch: Process(pid=pid, alive=True, since=agent_log.seconds(opened), holder=HolderRead(pid=pid, by=by))
            for ch, pid, started, by, opened in claimed(channel) if _alive(pid, started) is not False}


#: What `names_of` and `starts_of` read of each database, kept while none of their records is written: {(the
#: database's file, the records' type): (its key -- `_kept`'s --, what was read)}. Each reads every record of its type,
#: on every read of the home that lists a session started here with no message yet.
_KEPT: Dict[Tuple[str, str], Tuple[Tuple[Any, ...], Dict[str, Any]]] = {}
_KEPT_LOCK = threading.Lock()

#: A channel's newest user messages looked at for what it was last asked (`asked_of`): the home index keeps as many.
USERS_KEPT = 8


def withdrawn_rows(conn: sqlite3.Connection, only: Optional[Set[str]] = None) -> Set[int]:
    """The rows ag keeps as taken back (`_withdrawn`: a message its harness put back in its box)."""
    if "_withdrawn" not in agent_log.tables(conn):
        return set()
    if only is None:
        return {r for (r,) in conn.execute("SELECT row_id FROM _withdrawn")}
    return {r for (r,) in conn.execute("SELECT row_id FROM events JOIN _withdrawn USING(row_id) WHERE 1" +
                                       _only(f"ifnull({agent_log.CHANNEL}, '')", only), tuple(only))}


def asked_of(candidates: List[Tuple[int, Tuple[Optional[str], Optional[str]], Optional[float]]],
             harness: Optional[str], delivered: Dict[str, Any], by_row: Optional[Dict[int, Any]],
             fired: Optional[Dict[str, Any]] = None) -> Tuple[str, Optional[Dict[str, Any]]]:
    """What an agent was last ASKED, as it was typed, and who it is from (its delivery's Sender; None: the user's own),
    of its newest user messages `candidates` ([(row, (typed, text), stored)], newest first): the newest that is no
    notice (model/sender.py's `is_notice`: a watch's news, an app's own message, a prompt it scheduled for itself as it
    fired -- `fired`, senders.py's `firings` -- which wake it but ask it nothing); every one a notice, the newest; none,
    ("", None). The home index's `_said` picks the same."""
    newest: Optional[Tuple[str, Optional[Dict[str, Any]]]] = None
    for row, (typed, text), stored in candidates:
        said = typed if typed is not None else kinds.words(text or "", harness)[1]   # as the user typed it
        who = senders.sender(said, delivered, row, by_row, fired, stored) if said else None
        if newest is None:
            newest = (said, who)
        if not sender_kinds.is_notice(who):
            return said, who
    return newest if newest is not None else ("", None)


def _kept(conn: sqlite3.Connection, kind: str, read: Any) -> Dict[str, Any]:
    """What `read(conn)` makes of the database's records of type `kind`, as read the last time, while none of that type
    was written since nor the database made again: its records' count and lowest, highest and summed row ids, by the
    type's index, the same. The key read first, then the records: one written between the two is read again next time.
    A copy of what is kept: the caller's to change."""
    try:
        key = tuple(conn.execute("SELECT count(*), min(row_id), max(row_id), total(row_id) FROM events WHERE "
                                 "event_type_id = (SELECT event_type_id FROM event_types WHERE name = ?)",
                                 (kind,)).fetchone())
    except sqlite3.Error:                    # (no log yet: read as it is)
        return read(conn)
    where = (agent_log.file_of(conn), kind)
    with _KEPT_LOCK:
        had = _KEPT.get(where)
    if had is None or had[0] != key:
        had = (key, read(conn))
        with _KEPT_LOCK:
            _KEPT[where] = had
    return dict(had[1])


def names_of(conn: sqlite3.Connection) -> Dict[str, NameRead]:
    """Each channel's name: the reader's newest (`by` "user", given in the platform: naming.py), else the newest another
    gave (codex's title for its thread, Claude Code's for its session) -- from the `name` records. A reader's "" takes
    theirs back. Read again only once a name is written (`_kept`)."""
    return cast(Dict[str, NameRead], _kept(conn, "name", _names_of))


def _names_of(conn: sqlite3.Connection, only: Optional[Set[str]] = None) -> Dict[str, NameRead]:
    """`names_of`, read now."""
    given: List[Tuple[Any, Any, Any, Any]] = []
    for ch, at, raw in conn.execute(f"SELECT e.{agent_log.CHANNEL}, e.inserted_at, e.payload_json FROM events e JOIN event_types t "
                                    f"ON t.event_type_id = e.event_type_id WHERE t.name = 'name'" +
                                    _only(f"ifnull(e.{agent_log.CHANNEL}, '')", only) + " ORDER BY e.row_id", tuple(only or ())):
        got: Dict[str, Any] = agent_log.parsed(raw) or {}
        given.append((ch, got.get("by"), got.get("text"), at))
    users: Dict[str, NameRead] = {}
    others: Dict[str, NameRead] = {}
    for ch, by, text, _named in sorted(given, key=lambda g: agent_log.seconds(g[3]) or 0):
        if ch:
            (users if by == "user" else others)[ch] = NameRead(text=" ".join((text or "").split())[:120], by=by)
    return {**others, **{ch: n for ch, n in users.items() if n.text}}


def starts_of(conn: sqlite3.Connection, channels: Optional[Set[Any]] = None) -> Dict[str, Dict[str, Any]]:
    """{channel: its newest `started_by` record's payload} -- {by, subagent, stay} (step 26) -- of the channels an agent
    started (`lighthouse actors new`). None in a database with no log yet. Read again only once one is written
    (`_kept`)."""
    if channels is not None:
        return _starts_of(conn, channels) if channels else {}
    return _kept(conn, event_types.STARTED_BY, _starts_of)


def _starts_of(conn: sqlite3.Connection, channels: Optional[Set[Any]] = None) -> Dict[str, Dict[str, Any]]:
    """`starts_of`, read now."""
    out: Dict[str, Dict[str, Any]] = {}
    if agent_log.CHANNEL not in agent_log.columns(conn, "events"):
        return out
    only = f"AND ifnull(e.{agent_log.CHANNEL}, '') IN ({','.join('?' for _ in channels)}) " if channels else ""
    for ch, raw in conn.execute(f"SELECT e.{agent_log.CHANNEL}, e.payload_json FROM events e JOIN event_types t "
                                f"ON t.event_type_id = e.event_type_id WHERE t.name = '{event_types.STARTED_BY}' "
                                f"{only}ORDER BY e.row_id", tuple(channels or ())):
        got = agent_log.parsed(raw)
        if ch and isinstance(got, dict) and got.get("by"):
            out[ch] = dict(got)
    return out


def started(start: Optional[Dict[str, Any]]) -> Tuple[Optional[str], bool]:
    """Of a channel's `started_by` record's payload (`starts_of`'s; None: no agent started it): (the agent that started
    it, whether as its subagent)."""
    if not start or not start.get("by"):
        return None, False
    return str(start["by"]), bool(start.get("subagent"))


def read_sent(conn: sqlite3.Connection, read_id: int) -> int:
    """ag's count of all read `read_id` sent: what it returned, added up."""
    return conn.execute("SELECT coalesce(sum(e.tokens), 0) + coalesce(sum(m.tokens), 0) FROM _read_items i "
                        "LEFT JOIN events e ON e.row_id = i.row_id LEFT JOIN _made_items m ON m.made_id = i.made_id "
                        "WHERE i.read_id = ?", (read_id,)).fetchone()[0]
