"""The agent service's records of this copy's own local sessions, kept on this machine first.

On a Lighthouse whose data is a copy of a server's on another machine (lighthouse/core/db/copy.py), what the agent service
records of a session it runs itself, on this machine -- the runtime's facts (facts.py), the platform's actions
(actions.py), a name, a note, a dismissal -- is committed to this copy's own writable history (the context service's
`insert`: the event and its place in the upload queue in one transaction -- context/store/owner.py,
lighthouse/core/log/sync.py), which uploads it when the server is reached. Nothing here waits for the server, and
nothing here is sent to it.

Two kinds of record, told apart where each is made -- by whether what it records has happened yet:

    before(group, channel, events)   a record an action WAITS for, the action not taken yet (a message about to be
                                     typed: `chat_sending`; a new session's membership; a name, a note, a dismissal,
                                     whose record is the action). Committed to the history now, after everything
                                     accepted before it, and answered once it is there to be read -> its rows.
                                     NotSaved (agents/log.py's), in plain words, where it was not -- `uncertain`
                                     where it was sent and its answer not had: it may be stored. SavedAfterWait
                                     for a confirmed save whose follow-up action ran out of time. The caller then
                                     types nothing and starts nothing. An action refused is never replayed.
    after(group, channel, events)    a fact of something that ALREADY happened (a message given its harness, keys
                                     typed, a session's state changed). Written to the JOURNAL before it returns
                                     (-> True), and from there to the history in the order accepted, by the thread
                                     `start` runs. It never raises and never waits for the history: what happened is
                                     not held up for its record. One the journal does not take is said, never saved
                                     (-> False).

THE JOURNAL: <home>/agents/local-records/journal.db -- one for the home, whatever its data's role becomes -- one row
an event of an `after` (those of one `after` all taken, or none), in the order accepted (`seq`), deleted once the
history has answered for it. Committed and synced
(SQLite's WAL, synchronous FULL) before `after` returns: an entry survives the service stopping or crashing at any
moment after, and the machine's restart as far as the system's fsync holds -- on macOS that is the system's
buffers, not the drive's own cache, so a power loss may take the last entries; nothing here claims more. What waits
when the service runs again is committed first, in the same order. An entry sent whose answer was lost is sent
again: every event carries an id from its first acceptance (one is made here for an event that has none), and the
history stores an id once.

WHERE AN ENTRY MAY GO is fixed as it is accepted and kept with it: the home (its id); the GENERATION -- which copy of
the home's data this is and which writable history of it (`generation`: a copy made anew, or its history made again,
is another) -- and the instance that accepted it; the group its session was in then (its effective membership, as
the runtime reads it: `owner`); the group its write runs under; and this copy's membership then (its scope, and
whether it listed the channel; not read then, it is kept as not known, and nothing rests on it later).

It is JUDGED again, all of it read then, at the moment it is written: after the commit lock is had, after what waits
before it is committed, and after every reconnection -- immediately before its request is sent (`_judge`, the same
for the journal's thread and for a `before`). And what it then expects goes with its request: the history checks it
once more in the transaction that stores it (the context service's `insert_expected`, one event a request: after its
own lane's wait), and writes nothing where it no longer holds. The verdicts:

    committed      the same home, generation and instance; its session this instance's on this machine and in the
                   same group (a discard intent requires the server's matching receipt); the same group to run
                   under; and the channel still in what the copy
                   may hold (listed, or its membership unchanged since)
    HELD           another generation (a copy made anew, a history made again, the data no copy any more: a
                   promotion is not taken for proof) or another instance: not committed, not set aside, never
                   deleted -- said as the service starts and when their number changes -- and committed only if
                   that generation is this one again. They hold up nothing of this generation's
    waited for     whatever cannot be read now (whose its session is, the copy's membership, the generation), a
                   session with no row here and no discard recorded, one with no membership on this machine, and
                   what the history itself finds changed as it writes: unresolved, never guessed and never set
                   aside for it, however long -- said again after PATIENCE -- and nothing after it passes it
    SET ASIDE      its session another instance's or on another machine now; in another group now; its group to run
                   under changed; its channel outside what the copy may hold; another home's; an entry that is not
                   JSON. Moved to the journal's `refused` table (kept, with why), said in the platform's log ("NOT
                   SAVED"), kept in `lost` -- never committed to another group or another owner

ORDER. Appends are one at a time (`accepting`); commits to the history are one at a time (`committing`: the journal's
thread and a `before`), each answered before the next is sent. A `before` first commits everything of this generation
in the journal, so no record it could have seen accepted is stored after it; while an entry cannot be committed
nothing accepted after it is, and a `before` is refused.

DISCARD. A copied session's discard settles accepted records, then saves an intent and installs a barrier in its
owner history. The server writes a receipt in the transaction that deletes the session. Once that receipt is visible,
the intent moves to the tail of the FIFO journal in one transaction. The receipt is scoped to the group and bound
to the exact operation, channel, instance and history. An unconfirmed intent fences its own channel. An explicit
retry uses the same id. An authoritative rejection of a still intact session is written locally before its barrier
is lifted, so a restart can finish restoring it. A receipt can remain unavailable until the scoped server and copy
both support it. Completed barriers and server receipts are retained. Pending intents without continuity stay held.

FAULTS stop it, they are not worked around. The journal not taking an append: that fact is said NOT SAVED (it is not
committed another way, which could pass what waits). The journal unreadable: nothing is committed and every `before`
is refused until it can be read again -- its file is never renamed, removed or begun anew here. An entry that could
not be set aside stays, and those after it wait. A lock not had in time is waiting, never saved. An entry the
history refuses as invalid is set aside at once. Other refusals hold the entry and are reported.

Only sessions this instance runs on this machine are kept so (`applies`: `owner`, the runtime's agents.py's
`local_state`, asked again every OWN_SECONDS and by every `before`): an agent run on another machine, another
instance's agent, an actor on its own whose membership is not on this machine yet, and a home whose data is its own
keep the path they had. A record here says what was done; it decides nothing -- who is in which group, who may use
what and what a copy may hold stay the server's. The history tells its followers of each commit (the context
service's feed): nothing here rings.

    LocalRecords(root, owner, under, instance, membership, generation, say)
                                     `owner(channel)` -> Owned(state, group): OWN, UNSETTLED, OTHER, NONE (its
                                     table read: no row) or UNKNOWN (not read), and its effective group;
                                     `under(group)`: the group a write of `group`'s runs under; `instance()`: this
                                     process's instance; `membership()`: what this copy holds of the log now
                                     ({scope, channels}), None where it is not read; `generation()`: this copy and
                                     its history (module doc), None where the home's data is no copy
      .applies(channel)              whether `channel` is a session this instance runs on this machine, on a copy
      .start(), .stop()              the journal's thread
      .waiting(), .held(), .refused()   how many entries the journal holds; how many of them are held; those set
                                     aside
      .lost                          what was not saved, newest last (LOST_KEPT at most): {at, channel, types, why}
    path(root), kept_in(root)        the journal's file; whether the home has one
"""

import json
import os
import sqlite3
import sys
import threading
import time
import uuid
from contextlib import closing
from pathlib import Path
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Tuple, cast

from lighthouse.agents.log import NotSaved, SavedAfterWait
from lighthouse.agents.model import event_types
from lighthouse.core import home
from lighthouse.utils import rpc

FOLDER, JOURNAL = "local-records", "journal.db"
OWN, UNSETTLED, OTHER, NONE, UNKNOWN = "own", "unsettled", "other", "none", "unknown"   # a session, to this instance
WHOLE = "whole"             # a copy of everything: no channel is outside it
UNREAD = "unread"           # a copy's membership not read as an entry was accepted: nothing rests on it later
BEFORE_WAIT = 30.0          # how long an action waits for its record: the journal emptied, then its own commit
CONNECT_FOR = 3.0           # how long to wait for an unreachable history service
TRY_AGAIN = 0.2             # pause between attempts after a definite pre-write refusal or failed connection
COMMIT_WAIT = 30.0          # an entry's commit waited for
PATIENCE = 60.0             # report again when records have waited this long
IDLE_SECONDS = 1.0          # the journal looked at this often with no wake
RETRY_SECONDS = 2.0         # and this often while an entry waits
OWN_SECONDS = 2.0           # a session found this instance's: asked again after this long
BATCH = 64
LOST_KEPT = 50
#: The context service's lane for records no read depends on (ops.py's RECORDS_LANE): beside its session's own, so
#: a fact is never held behind a model call's context being built. A record an action waits for keeps the
#: session's lane, as it had.
RECORDS_LANE = "records"

SENT, UNSENT, INVALID, REFUSED, CHANGED = "sent", "unsent", "invalid", "refused", "changed"
HOLD, ASIDE = "hold", "aside"       # a verdict that is not "commit" (module doc)
Verdict = Optional[Tuple[str, str]]                      # (which, why); None: it may be committed
#: What a handler of the context service raised that says "not now" (its database locked, its copy being made or
#: its membership changing), and what says the events themselves are wrong.
NOT_NOW = frozenset({"OperationalError", "DbDown", "LogDown", "BlockingIOError", "TimeoutError", "FileNotFoundError",
                     "ConnectionError", "BrokenPipeError", "InterfaceError"})
WRONG = frozenset({"TypeError", "ValueError", "LookupError", "KeyError", "BadEvent"})

_COLUMNS = "seq, grp, channel, events, home, instance, copy, member, under, scope, listed"


class Owned(NamedTuple):
    """A session, to this instance (OWN, UNSETTLED, OTHER, NONE, UNKNOWN), and the group it is in now."""
    state: str
    group: Optional[str] = None


class _Entry(NamedTuple):
    """A journal row: the events, and where they may go (module doc, WHERE AN ENTRY MAY GO)."""
    seq: int
    group: str
    channel: str
    raw: str
    home: str
    instance: str
    copy: str
    member: Optional[str]
    under: str
    scope: Optional[str]
    listed: Optional[int]


class _NotTaken(Exception):
    """A commit the history did not answer for: `how` -- UNSENT (nothing was sent: it does not answer), SENT (sent,
    its answer not had: it may be stored), INVALID (refused as not events), REFUSED (refused otherwise), CHANGED (the
    history found that what the insert expects no longer holds there: nothing written)."""

    def __init__(self, why: str, how: str):
        super().__init__(why)
        self.why, self.how = why, how


class _Judged(Exception):
    """An entry judged, as it was about to be written, not to be committed now: its verdict. Nothing was sent."""

    def __init__(self, verdict: Tuple[str, str]):
        super().__init__(verdict[1])
        self.verdict = verdict


def path(root: str) -> Path:
    return Path(root, home.AGENT_FOLDER, FOLDER, JOURNAL)


def kept_in(root: str) -> bool:
    """Whether the home has a journal: what a service starting on it looks at first, whatever its data's role now."""
    return path(root).exists()


def checked(events: Any) -> List[Dict[str, Any]]:
    """`events` as they are kept: each an event (its type, its payload an object), with an id -- its own, or one made
    now, the same however often it is sent after -- and nothing JSON would not carry. ValueError otherwise."""
    if not isinstance(events, (list, tuple)) or not events:
        raise ValueError("no events")
    out: List[Dict[str, Any]] = []
    for given in list(cast(List[Any], events)):
        if not isinstance(given, dict):
            raise ValueError(f"not an event: {str(given)[:120]}")
        e = dict(cast(Dict[str, Any], given))
        if not isinstance(e.get("type"), str) or not e["type"] or not isinstance(e.get("payload"), dict):
            raise ValueError(f"not an event: {str(e)[:120]}")
        if "discard_receipt" in e:
            raise ValueError("discard receipts come from the server's completed discard")
        if not isinstance(e.get("id"), str) or not e["id"]:
            e["id"] = f"{e['type']}:{uuid.uuid4().hex}"
        out.append(e)
    try:
        return cast(List[Dict[str, Any]], json.loads(json.dumps(out, ensure_ascii=False, allow_nan=False)))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"not JSON: {exc}") from None


def _types(events: Any) -> str:
    try:
        return ", ".join(str(cast(Dict[str, Any], e).get("type")) for e in cast(List[Any], events)) or "nothing"
    except Exception:  # noqa: BLE001 - whatever it was given
        return str(events)[:80]


def _said(line: str) -> None:
    print(f"platform: {line}", file=sys.stderr, flush=True)


def _how(exc: rpc.Error) -> _NotTaken:
    """Why a request that was sent has no rows (`_NotTaken`)."""
    raised = str(exc.details.get("raised") or "")
    words = exc.message or raised or exc.kind
    if exc.details.get("expectation"):
        return _NotTaken(f"this machine's history found it changed since it was checked ({words})", CHANGED)
    if exc.kind == "invalid" and ("no op " in words or "not served" in words):
        return _NotTaken(f"this machine's history service cannot check it yet ({words})", UNSENT)
    if exc.kind in ("lost", "timeout"):
        return _NotTaken(f"this machine's history did not answer ({words})", SENT)
    if exc.kind == "invalid" or raised in WRONG:
        return _NotTaken(f"this machine's history does not take it ({words})", INVALID)
    if exc.kind == "unavailable" or raised in NOT_NOW:
        return _NotTaken(f"this machine's history cannot take it now ({words})", UNSENT)
    return _NotTaken(f"this machine's history refused it ({words})", REFUSED)


class LocalRecords:
    def __init__(self, root: str, owner: Callable[[str], Owned], under: Callable[[str], str],
                 instance: Callable[[], Optional[str]], membership: Callable[[], Optional[Dict[str, Any]]],
                 generation: Callable[[], Optional[str]], say: Optional[Callable[[str], None]] = None,
                 *, discard_confirmed: Optional[Callable[[str, str, str, str], bool]] = None):
        self.root, self.owner, self.under, self.instance = root, owner, under, instance
        self.membership, self.generation = membership, generation
        self.discard_confirmed = discard_confirmed
        self.say: Callable[[str], None] = say or _said
        self.file = path(root)
        self.home_id = home.home_id(root)                   # (read once, here: made by its first reader)
        self.accepting = threading.Lock()
        self.committing = threading.Lock()
        self.wake = threading.Event()
        self.stopping = threading.Event()
        self.thread: Optional[threading.Thread] = None
        self.own: Dict[str, float] = {}                     # a session found this instance's -> until when
        self.lost: List[Dict[str, Any]] = []
        self.aside = 0                                      # how many entries were set aside
        self.aside_as_it_waited = 0
        self.said = ""
        self.since, self.flagged = 0.0, False               # since when records wait; whether that was said again
        self.held_said = 0

    # ---- whose, and where

    def applies(self, channel: Optional[str]) -> bool:
        if not channel:
            return False
        now = time.monotonic()
        if self.own.get(channel, 0.0) > now:
            return True
        try:
            mine = home.copied(self.root) and self.owner(channel).state == OWN
        except Exception:  # noqa: BLE001 - not known to be this instance's: the path it had
            mine = False
        if mine:
            if len(self.own) > 4096:
                self.own.clear()
            self.own[channel] = now + OWN_SECONDS
        else:
            self.own.pop(channel, None)
        return mine

    def _now(self) -> Tuple[Optional[str], str]:
        """(this copy and its history now -- None: the home's data is no copy --, this process's instance). Raises
        where either is not read."""
        instance = self.instance()
        if not instance:
            raise LookupError("no instance is registered here")
        return self.generation(), instance

    def _scope(self, channel: str) -> Tuple[Optional[str], Optional[int]]:
        """This copy's membership as its copy of the log holds it now, and whether it lists `channel` (None: a copy
        of everything). (None, None): the home's data is no copy. LookupError: not read now."""
        if not home.copied(self.root):
            return None, None
        held = self.membership()
        scope = held.get("scope") if held is not None else None
        if not isinstance(scope, str) or not scope:
            raise LookupError("this copy's membership could not be read")
        if scope == WHOLE:
            return WHOLE, None
        channels = held.get("channels") if held is not None else None
        if not isinstance(channels, list) or any(not isinstance(v, str) for v in cast(List[Any], channels)):
            raise LookupError("this copy's channels could not be read")
        return scope, int(channel in channels)

    def _entry(self, group: str, channel: str, event: Dict[str, Any], owned: Owned) -> _Entry:
        """`event` of `channel`, accepted now, with where it may go (module doc). Raises where the generation or
        the instance is not read, or the home's data is no copy."""
        generation, instance = self._now()
        if not generation:
            raise LookupError("this home's data is no copy")
        try:
            scope, listed = self._scope(channel)
        except (LookupError, sqlite3.OperationalError):  # not read now: kept unknown until membership can be read
            scope, listed = UNREAD, None
        return _Entry(0, group, channel, json.dumps(event, ensure_ascii=False), self.home_id, instance, generation,
                      owned.group if owned.state == OWN else None, self.under(group), scope, listed)

    def _judge(self, e: _Entry) -> Tuple[Verdict, Dict[str, Any]]:
        """Whether `e` may be committed here now, all of it read now: (None, what its insert expects of the history
        -- the receiver's own check of it: context.json's `insert_expected`) -- else ((HOLD | ASIDE, why), {})."""
        try:
            return self._judged(e)
        except Exception as exc:  # noqa: BLE001 - not read now: waited for, never guessed
            return (HOLD, f"whether a record may still be kept here could not be read ({exc})"), {}

    def _judged(self, e: _Entry) -> Tuple[Verdict, Dict[str, Any]]:
        def no(which: str, why: str) -> Tuple[Verdict, Dict[str, Any]]:
            return (which, why), {}
        if e.home != self.home_id:
            return no(ASIDE, "it was accepted for another home")
        if (e.copy, e.instance) != self._now():
            return no(HOLD, "this copy of the home's data, or its instance, is not the one it was accepted under")
        owned = self.owner(e.channel)
        event = cast(Dict[str, Any], json.loads(e.raw))
        receipt = event.get("discard_receipt")
        group: Optional[str] = e.member
        if owned.state == UNKNOWN:
            return no(HOLD, "whose its session is cannot be read now")
        if owned.state == OTHER:
            return no(ASIDE, "its session is not this instance's on this machine any more")
        if owned.state == UNSETTLED:
            return no(HOLD, "its session's membership is not on this machine")
        if owned.state == OWN and group is not None and owned.group != group:
            return no(ASIDE, f"its session is in the group {owned.group} now, and it was accepted in {group}")
        if receipt is not None:
            if (group is None or self.discard_confirmed is None or
                    not self.discard_confirmed(receipt, e.channel, e.instance, group)):
                return no(HOLD, "the server has not confirmed this session's discard")
            if owned.state != NONE:
                return no(HOLD, "the server confirmed the discard but this copy still lists the session")
        elif owned.state == NONE:
            if not self._discarded(e):
                return no(HOLD, "its session has no row here, and nothing records that it was discarded")
        else:
            group = owned.group
        if self.under(e.group) != e.under:
            return no(ASIDE, "the group its records run under changed since it was accepted")
        scope, listed = self._scope(e.channel)
        if scope not in (None, WHOLE) and not listed:
            if e.scope == UNREAD:
                return no(HOLD, "this copy's membership at acceptance was unavailable and does not list its channel now")
            if e.listed or scope != e.scope:
                return no(ASIDE, "this copy may no longer hold its channel")
        expect: Dict[str, Any] = {"conversation": {"channel": e.channel}, "history": e.copy, "scope": scope or WHOLE,
                                  "listed": bool(listed), "group": group}
        if receipt is not None:
            expect["discard"] = receipt
        return None, expect

    # ---- the journal

    def _open(self) -> sqlite3.Connection:
        os.makedirs(self.file.parent, mode=0o700, exist_ok=True)
        conn = sqlite3.connect(self.file, timeout=8, isolation_level=None)
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=FULL")
            conn.execute("CREATE TABLE IF NOT EXISTS journal (seq INTEGER PRIMARY KEY AUTOINCREMENT, "
                         "grp TEXT NOT NULL, channel TEXT NOT NULL, events TEXT NOT NULL, at REAL NOT NULL, "
                         "home TEXT NOT NULL, instance TEXT NOT NULL, copy TEXT NOT NULL, member TEXT, "
                         "under TEXT NOT NULL, scope TEXT, listed INTEGER, discards INTEGER NOT NULL DEFAULT 0)")
            conn.execute("CREATE TABLE IF NOT EXISTS refused (seq INTEGER PRIMARY KEY, entry TEXT NOT NULL, "
                         "why TEXT NOT NULL, refused_at REAL NOT NULL)")
            conn.execute("CREATE TABLE IF NOT EXISTS discard_intents (receipt TEXT PRIMARY KEY, entry TEXT NOT NULL, "
                         "copy TEXT NOT NULL, instance TEXT NOT NULL, channel TEXT NOT NULL, rejected INTEGER NOT NULL "
                         "DEFAULT 0, UNIQUE(copy,instance,channel))")
        except BaseException:
            conn.close()
            raise
        return conn

    def waiting(self) -> int:
        if not self.file.exists():
            return 0
        with closing(self._open()) as conn:
            return int(conn.execute("SELECT (SELECT count(*) FROM journal) + "
                                    "(SELECT count(*) FROM discard_intents)").fetchone()[0])

    def held(self) -> int:
        """How many entries are held: another generation's or another instance's (every one, where the home's data
        is no copy now)."""
        if not self.file.exists():
            return 0
        generation, instance = self._now()
        with closing(self._open()) as conn:
            if not generation:
                return self.waiting()
            return int(conn.execute("SELECT count(*) FROM (SELECT copy,instance FROM journal UNION ALL "
                                    "SELECT copy,instance FROM discard_intents) WHERE NOT (copy = ? AND instance = ?)",
                                    (generation, instance)).fetchone()[0])

    def refused(self) -> List[Dict[str, Any]]:
        if not self.file.exists():
            return []
        with closing(self._open()) as conn:
            return [dict(cast(Dict[str, Any], json.loads(entry)), why=why)
                    for entry, why in conn.execute("SELECT entry, why FROM refused ORDER BY seq")]

    def _read(self, generation: str, instance: str) -> List[_Entry]:
        """This generation's and this instance's entries, oldest first: the rest are held, untouched."""
        with closing(self._open()) as conn:
            return [_Entry(*row) for row in conn.execute(
                f"SELECT {_COLUMNS} FROM journal WHERE copy = ? AND instance = ? ORDER BY seq LIMIT ?",
                (generation, instance, BATCH))]

    def _discarded(self, e: _Entry) -> bool:
        """Whether this journal records the discard of `e`'s session: a `session_discarded` entry of its channel,
        generation and instance, at or after it."""
        if e.seq and cast(Dict[str, Any], json.loads(e.raw)).get("type") == event_types.SESSION_DISCARDED:
            return True
        with closing(self._open()) as conn:
            return bool(conn.execute("SELECT 1 FROM journal WHERE channel = ? AND copy = ? AND instance = ? AND "
                                     "seq >= ? AND discards = 1 AND json_extract(events,'$.discard_receipt') IS NULL "
                                     "LIMIT 1",
                                     (e.channel, e.copy, e.instance, e.seq)).fetchone())

    def _done(self, seq: int) -> None:
        with closing(self._open()) as conn:
            conn.execute("DELETE FROM journal WHERE seq = ?", (seq,))

    def _quarantine(self, e: _Entry, why: str) -> None:
        """`e` moved from the journal to its `refused` table, in one transaction: there, or still in the journal."""
        with closing(self._open()) as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("INSERT OR REPLACE INTO refused (seq, entry, why, refused_at) VALUES (?, ?, ?, ?)",
                         (e.seq, json.dumps(e._asdict(), ensure_ascii=False), why, time.time()))
            conn.execute("DELETE FROM journal WHERE seq = ?", (e.seq,))
            conn.execute("COMMIT")

    # ---- taking a record

    def after(self, group: str, channel: str, events: Any) -> bool:
        try:
            kept = checked(events)
        except ValueError as exc:
            self._lost(channel, events, f"not a record Lighthouse keeps ({exc})")
            return False
        try:
            owned = self.owner(channel)
        except Exception:  # noqa: BLE001 - not read now: kept, and judged when it is
            owned = Owned(UNKNOWN)
        try:
            entries = [self._entry(group, channel, x, owned) for x in kept]
        except Exception as exc:  # noqa: BLE001 - where it may go is not known: not kept as if it were
            self._lost(channel, kept, f"where it may be kept could not be read ({exc})")
            return False
        try:                                   # one row an event, all of them or none
            with self.accepting:
                self._append(entries, kept)
        except (NotSaved, OSError, sqlite3.Error) as exc:
            self._lost(channel, kept, f"its journal did not take it ({exc})")
            return False
        self.wake.set()
        return True

    @staticmethod
    def _append_rows(conn: sqlite3.Connection, entries: List[_Entry], events: List[Dict[str, Any]]) -> None:
        for e, event in zip(entries, events):
            conn.execute("INSERT INTO journal (grp, channel, events, at, home, instance, copy, member, "
                         "under, scope, listed, discards) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                         (e.group, e.channel, e.raw, time.time(), e.home, e.instance, e.copy, e.member,
                          e.under, e.scope, e.listed, int(event.get("type") == event_types.SESSION_DISCARDED)))

    def _append(self, entries: List[_Entry], events: List[Dict[str, Any]]) -> None:
        with closing(self._open()) as conn:
            conn.execute("BEGIN IMMEDIATE")
            if conn.execute("SELECT 1 FROM discard_intents WHERE channel=?", (entries[0].channel,)).fetchone():
                raise NotSaved("its session's discard still waits for the server")
            self._append_rows(conn, entries, events)
            conn.execute("COMMIT")

    def _discard_intent(self, e: _Entry) -> Optional[Tuple[str, str, bool]]:
        if not self.file.exists():
            return None
        with closing(self._open()) as conn:
            row = conn.execute("SELECT receipt,entry,rejected FROM discard_intents WHERE copy=? AND instance=? "
                               "AND channel=?", (e.copy, e.instance, e.channel)).fetchone()
            return (str(row[0]), str(row[1]), bool(row[2])) if row is not None else None

    def discard_pending(self, channel: str) -> bool:
        if not self.file.exists():
            return False
        with closing(self._open()) as conn:
            return conn.execute("SELECT 1 FROM discard_intents WHERE channel=?", (channel,)).fetchone() is not None

    def seal_discard(self, group: str, channel: str) -> str:
        """Settle older records and fence the history before the runner asks the server to delete the session."""
        end = time.monotonic() + BEFORE_WAIT
        if not self.committing.acquire(timeout=max(0.0, end - time.monotonic())):
            raise NotSaved("earlier records are still being saved on this machine")
        try:
            with self.accepting:
                owned = self.owner(channel)
                if owned.state != OWN or owned.group != group:
                    raise NotSaved("the session's owner or group changed")
                e = self._entry(group, channel, {}, owned)
                pending = self._discard_intent(e)
                if pending is not None:
                    receipt, raw, rejected = pending
                    intent = _Entry(**json.loads(raw))
                    if rejected or (intent.group, intent.member, intent.under) != (e.group, e.member, e.under):
                        raise NotSaved("an earlier discard still waits for this session")
                    e = intent
                else:
                    why = self._drain(end, retry=True)
                    if why:
                        raise NotSaved(f"earlier records still wait to be saved on this machine: {why}")
                    receipt = f"{event_types.SESSION_DISCARDED}:{uuid.uuid4().hex}"
                    with closing(self._open()) as conn:
                        conn.execute("BEGIN IMMEDIATE")
                        if conn.execute("SELECT 1 FROM discard_intents WHERE channel=?", (channel,)).fetchone():
                            raise NotSaved("an earlier discard still waits for this session")
                        if conn.execute("SELECT 1 FROM journal WHERE copy=? AND instance=?",
                                        (e.copy, e.instance)).fetchone():
                            raise NotSaved("earlier records are still being saved on this machine")
                        conn.execute("INSERT INTO discard_intents (receipt,entry,copy,instance,channel) "
                                     "VALUES (?,?,?,?,?)", (receipt, json.dumps(e._asdict()), e.copy, e.instance,
                                                            e.channel))
                        conn.execute("COMMIT")
                self._commit(e, None, end, retry=True, sealing=receipt)
                if time.monotonic() >= end or self.stopping.is_set():
                    raise SavedAfterWait("the local discard barrier is saved and the action's wait ended")
                return receipt
        except _Judged as exc:
            raise NotSaved(exc.verdict[1]) from None
        except (_NotTaken, LookupError, OSError, sqlite3.Error) as exc:
            raise NotSaved(str(exc)) from None
        finally:
            self.committing.release()
            self.wake.set()

    def reject_discard(self, receipt: str) -> None:
        """The server confirmed that this exact operation did not delete its session."""
        with closing(self._open()) as conn:
            conn.execute("UPDATE discard_intents SET rejected=1 WHERE receipt=?", (receipt,))
        self.wake.set()

    def _recover_discards(self, generation: str, instance: str, end: float) -> None:
        with closing(self._open()) as conn:
            intents = conn.execute("SELECT receipt,entry,rejected FROM discard_intents WHERE copy=? AND instance=? "
                                   "ORDER BY rowid", (generation, instance)).fetchall()
        for receipt, raw, rejected in intents:
            if self.stopping.is_set() or time.monotonic() >= end:
                return
            e = _Entry(**json.loads(raw))
            if rejected:
                try:
                    self._commit(e, None, min(end, time.monotonic() + CONNECT_FOR), sealing=receipt, cancel_discard=True)
                except (_Judged, _NotTaken):
                    continue
                with closing(self._open()) as conn:
                    conn.execute("DELETE FROM discard_intents WHERE receipt=? AND rejected=1", (receipt,))
                continue
            event = {"type": event_types.SESSION_DISCARDED, "id": receipt, "payload": {"at": time.time()},
                     "discard_receipt": receipt}
            e = e._replace(raw=json.dumps(event))
            verdict, _ = self._judge(e)
            if verdict is not None:
                continue
            with closing(self._open()) as conn:
                conn.execute("BEGIN IMMEDIATE")
                if conn.execute("DELETE FROM discard_intents WHERE receipt=? AND rejected=0", (receipt,)).rowcount:
                    self._append_rows(conn, [e], [event])
                conn.execute("COMMIT")

    def before(self, group: str, channel: str, events: Any, *, followup: bool = False) -> List[Optional[int]]:
        """Commit a record. With a separate action still to take, reject a late acknowledgement as permission to act."""
        try:
            kept = checked(events)
        except ValueError as exc:
            raise NotSaved(f"not a record Lighthouse keeps ({exc})") from None
        try:                                   # (asked now, whatever was found a moment ago)
            owned = self.owner(channel) if home.copied(self.root) else Owned(OTHER)
        except Exception as exc:  # noqa: BLE001 - whose it is, not read now
            raise NotSaved(f"whose session it is could not be read ({exc})") from None
        if owned.state != OWN:
            self.own.pop(channel, None)
            raise NotSaved("whose session it is cannot be read now" if owned.state == UNKNOWN else
                           "not a session this Lighthouse runs on this machine")
        if len(kept) != 1:
            raise NotSaved("one record at a time, please")
        try:
            e = self._entry(group, channel, kept[0], owned)
        except Exception as exc:  # noqa: BLE001 - where it may go is not known
            raise NotSaved(f"where it may be kept could not be read ({exc})") from None
        end = time.monotonic() + BEFORE_WAIT
        if not self.committing.acquire(timeout=max(0.0, end - time.monotonic())):
            raise NotSaved("earlier records are still being saved on this machine")
        try:
            waits = self._drain(end, retry=True)
            if waits:
                raise NotSaved(f"earlier records still wait to be saved on this machine: {waits}")
            try:                               # (judged as it is written: after the waits above, and any below)
                rows = self._commit(e, kept[0], end, retry=True)
                if followup and (time.monotonic() >= end or self.stopping.is_set()):
                    raise SavedAfterWait("the record is saved on this machine. The action's wait ended")
                return rows
            except _Judged as judged:
                self.own.pop(channel, None)
                raise NotSaved(f"it may no longer be kept on this machine: {judged.verdict[1]}") from None
            except _NotTaken as exc:
                if exc.how == CHANGED:         # (the history's own check: nothing was written)
                    self.own.pop(channel, None)
                    raise NotSaved(f"it may no longer be kept on this machine: {exc.why}") from None
                raise NotSaved(exc.why, uncertain=exc.how == SENT) from None
        except (OSError, sqlite3.Error) as exc:
            raise NotSaved(f"its journal could not be checked ({exc})") from None
        finally:
            self.committing.release()

    # ---- committing (under `committing`)

    def _commit(self, e: _Entry, event: Optional[Dict[str, Any]], end: float, retry: bool = False,
                lane: Optional[str] = None, *, sealing: Optional[str] = None,
                cancel_discard: bool = False) -> List[Optional[int]]:
        """Commit an event by the caller's deadline. Recheck its route on the connection used for each attempt.
        A waitable action may retry a failed dial or the receiver's explicit pre-write membership refusal."""
        from lighthouse.agents.protocols import context_client

        connect_end: Optional[float] = None
        failure = _NotTaken("the wait to save on this machine ended", UNSENT)
        while not self.stopping.is_set():
            if connect_end is None:
                connect_end = min(end, time.monotonic() + CONNECT_FOR)
            left = connect_end - time.monotonic()
            if left <= 0:
                break
            try:
                client = context_client.connect(home.context_socket(self.root), name="local records", reconnect=False,
                                                connect_timeout=left)
            except (rpc.Error, OSError) as exc:
                failure = _NotTaken(f"this machine's history does not answer ({getattr(exc, 'message', None) or exc})",
                                    UNSENT)
            else:
                try:
                    verdict, expect = self._judge(e)
                    if verdict is not None:
                        raise _Judged(verdict)
                    if sealing is not None:
                        expect["discard"] = sealing
                        if cancel_discard:
                            expect["cancel_discard"] = True
                    elif (event is None or not event.get("discard_receipt")) and self.discard_pending(e.channel):
                        raise _Judged((HOLD, "its session's discard still waits for the server"))
                    left = end - time.monotonic()
                    if left <= 0 or self.stopping.is_set():
                        raise _NotTaken("the wait to save on this machine ended before writing", UNSENT)
                    got = client.insert_expected(e.under, event, expect, properties={"channel": e.channel}, lane=lane,
                                                 timeout=left)
                    return list(got.get("rows") or [])
                except rpc.Error as exc:
                    if not isinstance(exc, rpc.Refused) or exc.details.get("before_expected_insert") is not True:
                        raise _how(exc) from None
                    failure = _NotTaken(exc.message, UNSENT)
                except OSError as exc:
                    raise _NotTaken(f"this machine's history did not answer ({exc})", SENT) from None
                finally:
                    client.rpc.close()
                # The service answered. A later outage gets its own short dial budget within the action's deadline.
                connect_end = None
            left = (end if connect_end is None else connect_end) - time.monotonic()
            if not retry or left <= 0 or self.stopping.wait(min(TRY_AGAIN, left)):
                break
        raise failure

    def _drain(self, end: float, *, retry: bool = False) -> Optional[str]:
        """This generation's entries committed, oldest first, until none waits (None) or one cannot be now (why):
        none after it is touched then. Another generation's are left as they are (held)."""
        if not self.file.exists():
            return None
        while True:
            try:
                generation, instance = self._now()
            except Exception as exc:  # noqa: BLE001 - which copy this is, not read now: nothing committed
                return f"which copy of the home's data this is could not be read ({exc})"
            if not generation:
                return None                     # (the home's data is no copy: every entry held)
            try:
                self._recover_discards(generation, instance, end)
                batch = self._read(generation, instance)
            except (OSError, sqlite3.Error) as exc:
                return f"its journal {self.file} cannot be read ({exc}): nothing is saved here until it can be"
            if not batch:
                return None
            for e in batch:
                if self.stopping.is_set() or time.monotonic() >= end:
                    return "not done in time"
                verdict: Verdict = None
                try:
                    event = cast(Dict[str, Any], json.loads(e.raw))
                    self._commit(e, event, end, retry=retry, lane=RECORDS_LANE)
                except ValueError as exc:
                    verdict = (ASIDE, f"its journal's entry is not JSON ({exc})")
                except _Judged as judged:
                    verdict = judged.verdict
                except _NotTaken as exc:
                    if exc.how not in (INVALID, REFUSED):
                        return exc.why
                    verdict = (ASIDE if exc.how == INVALID else HOLD, exc.why)
                if verdict is not None:
                    which, why = verdict
                    if which != ASIDE:
                        return why
                    try:
                        self._quarantine(e, why)
                    except (OSError, sqlite3.Error) as exc:
                        return (f"a record that may not be kept here could not be set aside ({exc}): it and those "
                                f"after it wait")
                    self.aside += 1
                    try:
                        was: Any = json.loads(e.raw)
                    except ValueError:
                        was = e.raw
                    self._lost(e.channel, was, f"set aside: {why}")
                    continue
                try:
                    self._done(e.seq)
                except (OSError, sqlite3.Error) as exc:
                    return f"its journal could not be written ({exc})"     # (sent again after: stored once, by id)

    # ---- said

    def _lost(self, channel: str, events: Any, why: str) -> None:
        self.lost.append({"at": time.time(), "channel": channel, "types": _types(events), "why": why})
        del self.lost[:-LOST_KEPT]
        self.say(f"NOT SAVED: {_types(events)} for {channel or 'this Lighthouse'}: {why}")

    def _say_held(self) -> None:
        try:
            held = self.held()
        except Exception:  # noqa: BLE001 - not read now: said when it is
            return
        if held != self.held_said:
            self.say(f"{held} record(s) accepted under another copy of this home's data, or by another instance of "
                     f"it, are held in {self.file}: they are not saved here and not discarded" if held else
                     "no record is held in this machine's journal any more")
            self.held_said = held

    # ---- the thread

    def start(self) -> "LocalRecords":
        if self.thread is None or not self.thread.is_alive():
            self.stopping.clear()
            self.thread = threading.Thread(target=self._run, name="local-records", daemon=True)
            self.thread.start()
        return self

    def stop(self) -> None:
        self.stopping.set()
        self.wake.set()
        if self.thread is not None and self.thread is not threading.current_thread():
            self.thread.join(timeout=5)

    def _run(self) -> None:
        while not self.stopping.is_set():
            self.wake.clear()
            aside = self.aside
            why: Optional[str] = "earlier records are still being saved"     # (its lock not had: waiting, not saved)
            try:
                if self.committing.acquire(timeout=COMMIT_WAIT):
                    try:
                        why = self._drain(time.monotonic() + COMMIT_WAIT)
                    finally:
                        self.committing.release()
            except Exception as exc:  # noqa: BLE001 - tried again: the journal keeps what waits
                why = repr(exc)
            if why:
                if not self.said:
                    self.aside_as_it_waited, self.since, self.flagged = aside, time.monotonic(), False
                if why != self.said:
                    self.say(f"records wait to be saved on this machine: {why}")
                if not self.flagged and time.monotonic() - self.since >= PATIENCE:
                    self.flagged = True            # (held, however long: said again, never let go for it)
                    self.say(f"records have waited over {PATIENCE:g} s to be saved on this machine, and every one "
                             f"after them with them: {why}")
            elif self.said:
                gone = self.aside - self.aside_as_it_waited
                self.say("the records that waited are saved on this machine" if not gone else
                         f"of the records that waited, {gone} were set aside and are NOT saved (said above); "
                         f"the rest are saved on this machine")
            self.said = why or ""
            self._say_held()
            self.wake.wait(RETRY_SECONDS if why else IDLE_SECONDS)
