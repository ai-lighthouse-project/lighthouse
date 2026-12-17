"""The home's agents as agents.py's `agents_of` reads them, kept for each database and brought up to date from what was
written to it since -- by row id, from where it last read -- so that what a read of the home costs grows with what
changed, not with the database (DESIGN.md, "The agent layer": the home's reads).

    of(conn)                  the index of the database `conn` is on: one per file, made the first time it is asked
                              for (read from where its snapshot left off, where one was kept)
    Index.agents(conn, only, now)
                              its agents -- `only` those channels, None every one -- each as `_agents` has it, newest
                              created first: caught up first (`catch_up`)
    counted(file, channel, row)
                              ag's "counts" (a read's sizes counted after its call, in place): that read's, or that
                              channel's, or -- neither named -- the newest reads' sizes read again at the next read
    newest(file, channel)     the channel's newest row, as the index of the database `file` has it as of its last
                              catch-up (None: no index of it caught up yet)
    looked(file, channel, call), look(file, channel, call, row, found)
                              what an answer of the channel's came to (status.py's `answer_result`), as of its newest row
                              then: kept with the channel, in the snapshot too
    KEEP, keep(on)            whether each index keeps its snapshot in agent.db (the daemon's, a live platform's: the
                              agent service's switch, `keep`); else it is in memory alone, for this process's reads
    save_all()                every index's snapshot kept now (as the agent layer shuts down)

What is kept of each channel, folded in from each new row of `events` and `_reads`: its newest row, how many events of
the conversation it has (not a record: log.py's NOT_RECORD) and when the first and the newest were stored; when its newest answer's
part or end came (`reply_part`, `reply_end`); its newest user messages (not a background agent's report), of which the
newest not withdrawn is its last; its newest recap, its harness (its newest `model_call` or `harness` record), its
names (the reader's newest and another's), whether it is discarded (`gone`: home_reads.py's `discarded`), who started it (its newest `started_by` record's `by`, and whether as a subagent); its reads, the newest read's sizes, where it ran and what it sent (`_sent`),
and the process of its newest read that named one, with when it first called (each process's first read kept). ag
never deletes a row of either, so nothing is counted twice or missed; a database made again (its newest row below the
last read, or another row there) is read from its start.

What changes in place, with no new row, is learnt so: the events withdrawn and sent again (`_withdrawn`, compared by its
count, newest row and sum each read -- the set read again when they change), the tasks (their table's count and newest
rowid), a read's sizes (ag's "counts", `counted`); and read again at every read, being small or the clock's: which
processes hold sessions open (the claims), the builds running (`_builds`), and whether each recorded process still runs
(none known ended is asked again). So nothing of the home is read whole again for what time alone changes: a process
that ends with no word is noticed by the processes the home reads watch (feed.py's `watch_processes`), which ring.

The snapshot: two tables of agent.db, each database's marks and each of its channels, by the database's file under the
home (`context.db`, `gatherers/<g>/context.db`), written at most every SAVE_SECONDS where KEEP, in one transaction."""

import sqlite3
import dataclasses
import json
import os
import threading
import time
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple, cast

from lighthouse.agents.model.plain import NO_OBJECT
from lighthouse.agents.execution import harnesses
from lighthouse.core import home as paths
from lighthouse.agents import db as store

from lighthouse.agents.knowledge.agents import home_reads
from lighthouse.agents.knowledge.history import senders
from lighthouse.agents import log as agent_log
from lighthouse.agents.knowledge.agents.home_reads import AgentRead, HolderRead, NameRead, Process, RecapRead
from lighthouse.core.log import query  # the log's read schema: direct reads (step 19)
from lighthouse.utils.processes import recorded
from lighthouse.agents.model import event_types
from lighthouse.agents.model import sender as sender_kinds

STATE, CHANNELS = "home_index", "home_index_channels"
store.table(STATE, "CREATE TABLE IF NOT EXISTS home_index (file TEXT PRIMARY KEY, kept TEXT NOT NULL, kept_at REAL NOT NULL)")
store.table(CHANNELS, "CREATE TABLE IF NOT EXISTS home_index_channels (file TEXT NOT NULL, channel TEXT NOT NULL, "
                      "kept TEXT NOT NULL, PRIMARY KEY (file, channel))")

VERSION = 6                  # what a snapshot was kept by: another's is read again from the start (3: who started each
#                              agent, its `started_by` record, kept too; 4: and whether as a subagent; 5: what it was
#                              last asked, no notice -- a message kept as its newest's of before, read again; 6: whether
#                              it is discarded, `gone`)
BATCH = 20000                # rows read at once
USERS_KEPT = home_reads.USERS_KEPT   # a channel's newest user messages kept: one withdrawn, the one before is there; what it was last asked looked for among them
NEWEST_COUNTED = 20          # "counts" naming nothing: the sizes of the channels of this many newest reads read again
SAVE_SECONDS = 10.0          # the snapshot kept at most this often
KEPT = 64                    # the most databases indexed in one process (a test suite's homes): the oldest let go
KEEP = False
#: LIGHTHOUSE_HOME_INDEX_CHECK=1: every answer compared with `_agents`' read of the database, AssertionError if they differ
#: (the test suite's check that the two agree).
CHECK = os.environ.get("LIGHTHOUSE_HOME_INDEX_CHECK") == "1"

ANSWERED = (event_types.REPLY_PART, event_types.REPLY_END)
HARNESS = (event_types.MODEL_CALL, event_types.HARNESS)
REVIVED = home_reads.REVIVED         # the runtime's facts after which a discarded channel is an agent again
HAND_BACK = "[subagent hand-back]"   # a background agent's report, which comes as a user message (LIKE: any case)

_lock = threading.Lock()
_indexes: Dict[Tuple[Any, ...], "Index"] = {}
_told: Dict[str, Dict[str, Any]] = {}          # a database's file -> what "counts" told of it, not yet read again


def _file_of(conn: sqlite3.Connection) -> str:
    return conn.execute("PRAGMA database_list").fetchone()[2]


def _key(path: str) -> Optional[Tuple[Any, ...]]:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return os.path.realpath(path), st.st_dev, st.st_ino


#: The index's times as agent_log.seconds makes them of their text, by the text: every read of the home turns each
#: agent's same few times into seconds again (`_seconds`). Let go of whole past SECONDS_KEPT.
_SECONDS: Dict[str, Optional[float]] = {}
SECONDS_KEPT = 65536
_NOT_YET = object()


def _seconds(value: Any) -> Optional[float]:
    """agent_log.seconds of `value`, its text's turned once (one look: another thread may let go of them meanwhile)."""
    if not isinstance(value, str):
        return agent_log.seconds(value)
    got = _SECONDS.get(value, _NOT_YET)
    if got is _NOT_YET:
        if len(_SECONDS) >= SECONDS_KEPT:
            _SECONDS.clear()
        got = _SECONDS[value] = agent_log.seconds(value)
    return cast(Optional[float], got)


def of(conn: sqlite3.Connection) -> "Index":
    """The index of `conn`'s database (module doc)."""
    path = _file_of(conn)
    key = _key(path) or (path, 0, 0)
    with _lock:
        got = _indexes.get(key)
        if got is None:
            got = _indexes[key] = Index(path)
            while len(_indexes) > KEPT:
                del _indexes[next(iter(_indexes))]
        else:                                          # the newest asked last: let go of last
            _indexes[key] = _indexes.pop(key)
    return got


def counted(file: Optional[str], channel: Optional[str], row: Optional[int]) -> None:
    """ag's "counts" of the database `file` (None: any): a read's sizes counted after its call -- that of read `row`,
    or of `channel`'s newest read, or, neither named, of the newest reads -- read again at the next read."""
    with _lock:
        files = [file] if file else list({i.path for i in _indexes.values()})
        for f in files:
            told = _told.setdefault(os.path.realpath(f), {"reads": set(), "channels": set(), "newest": False})
            if row is not None:
                told["reads"].add(row)
            elif channel:
                told["channels"].add(channel)
            else:
                told["newest"] = True


def newest(file: str, channel: str) -> Optional[int]:
    """The channel's newest row in the database `file`, as its index has it as of its last catch-up -- a read of the
    home's, which catches it up as it begins (module doc); None where no index of it was caught up yet, or it has no
    row of the channel."""
    index = _of_file(file)
    if index is None:
        return None
    with index.lock:
        c = index.channels.get(channel) if index.caught_now is not None else None
        return c.get("row") or None if c else None


LOOKS_KEPT = 4               # a channel's answers whose lookups are kept (the newest is the one the home asks)


def looked(file: str, channel: str, call: str) -> Optional[List[Any]]:
    """[the channel's newest row then, what was found then or None] of the last `look` of `call` in the channel, where
    the index of `file` keeps one; else None."""
    index = _of_file(file)
    if index is None:
        return None
    with index.lock:
        c = index.channels.get(channel)
        got = (c.get("looked") or NO_OBJECT).get(call) if c else None
        return list(got) if got else None


def look(file: str, channel: str, call: str, row: int, found: Optional[str]) -> None:
    """What `call`'s answer came to in the channel as of its newest row `row`, kept with it (`looked`)."""
    index = _of_file(file)
    if index is None:
        return
    with index.lock:
        c = index.channels.get(channel)
        if c is None:
            return
        kept = dict(c.get("looked") or {})
        kept.pop(call, None)
        kept[call] = [row, found]
        c["looked"] = dict(list(kept.items())[-LOOKS_KEPT:])
        index.dirty.add(channel)


def _of_file(file: str) -> Optional["Index"]:
    key = _key(file)
    with _lock:
        return _indexes.get(key) if key else None


def keep(on: bool) -> bool:
    """Each index's snapshot kept in agent.db from now on (`on`), or in memory alone -> whether it was (KEEP): the agent
    service's switch, as it starts following ag and as it stops (service/process.py's `start_watching`, `shutdown`)."""
    global KEEP
    was, KEEP = KEEP, bool(on)  # pyright: ignore[reportConstantRedefinition] - a switch, set as the service starts
    if on:
        _saver.start()
    return was


class _Saver:
    """The indexes whose snapshot is due, kept one at a time on a thread of its own: a read of the home asks (`ask`)
    and goes on -- it never waits for agent.db's write, which on a copy of the home's data is the server's, and waits
    as long as the server is silent (a stalled link: every reader of the index waited with it, holding its lock).
    One entry an index, however often it is asked (at most KEPT of them); an index's writes one after another
    (`Index.save`'s `saving`). What a write could not keep stays the index's to keep (its `dirty`, its `reset`):
    asked for again by a later read, written then as the index is at that moment -- never the statements of before
    sent again."""

    def __init__(self) -> None:
        self.cond = threading.Condition()
        self.due: List["Index"] = []
        self.thread: Optional[threading.Thread] = None
        self.stopping = False

    def ask(self, index: "Index") -> None:
        with self.cond:
            if self.stopping or index.asked:
                return                                   # (kept as it shuts down, `save_all`; or asked already)
            index.asked = True
            self.due.append(index)
            if self.thread is None or not self.thread.is_alive():
                self.thread = threading.Thread(target=self._run, name="ag-home-index-save", daemon=True)
                self.thread.start()
            self.cond.notify()

    def _run(self) -> None:
        while True:
            with self.cond:
                while not self.due and not self.stopping:
                    self.cond.wait()
                if self.stopping:
                    return
                index = self.due.pop(0)
            try:
                index.save()
            except Exception as exc:  # noqa: BLE001 - kept the next time it is asked
                agent_log.say(f"the home's index of {index.path} not kept: {exc!r}")
            finally:
                index.asked = False                      # (after its write: one of it at a time is asked for)

    def stop(self) -> None:
        """No more asked for (the agent layer shuts down: `save_all` keeps each itself); one being written now is
        left to end -- `save_all` waits its turn behind it."""
        with self.cond:
            self.stopping = True
            for index in self.due:
                index.asked = False
            self.due.clear()
            self.cond.notify_all()

    def start(self) -> None:
        with self.cond:
            self.stopping = False


_saver = _Saver()


def save_all() -> None:
    """Every index's snapshot kept now, by its caller (the agent layer shutting down): the saver stopped first, each
    index's write behind any it has under way."""
    _saver.stop()
    with _lock:
        indexes = list(_indexes.values())
    for index in indexes:
        try:
            index.save()
        except Exception as exc:  # noqa: BLE001 - kept the next time
            agent_log.say(f"the home's index of {index.path} not kept: {exc!r}")


def _new() -> Dict[str, Any]:
    return {"row": 0, "n": 0, "first": None, "last": None, "ans": None, "users": [], "recap": None, "harness": None,
            "uname": None, "oname": None, "reads": 0, "read_at": None, "read": 0, "sizes": {}, "cwd": None,
            "sent": None, "prow": 0, "pid": None, "pstart": None, "firsts": [], "msg": None, "by": None, "gone": False}


def _max(a: Optional[str], b: Optional[str]) -> Optional[str]:
    return b if a is None or (b is not None and b > a) else a


def _min(a: Optional[str], b: Optional[str]) -> Optional[str]:
    return b if a is None or (b is not None and b < a) else a


class Index:
    def __init__(self, path: str):
        self.path = path
        self.lock = threading.RLock()
        self.saving = threading.Lock()                # one write of its snapshot at a time (`save`): never held by a read
        self.asked = False                            # its snapshot is asked of the saver, or being written by it
        self.loaded = False
        self._reset()

    def _reset(self) -> None:
        self.channels: Dict[str, Dict[str, Any]] = {}
        self.events_after = self.reads_after = 0
        self.mark: Optional[List[Any]] = None              # [row, inserted_at, event_id] of events_after: the same file
        self.types: Dict[int, str] = {}
        self.withdrawn: Set[int] = set()
        self.withdrawn_mark: Optional[List[Any]] = None
        self.tasks: Dict[str, int] = {}
        self.tasks_mark: Optional[List[Any]] = None
        self.ended: Set[Tuple[Any, Any]] = set()                # (pid, started) known to have ended: never asked again
        self.epoch = getattr(self, "epoch", 0) + 1    # which reading from the start this is (`save`: one written
        #                                               across another is of the one before)
        self.dirty: Set[str] = set()                  # channels changed since the snapshot was kept
        self.reset = True                             # the snapshot to be kept whole
        self.saved_at = 0.0
        self.caught_now: Optional[float] = None       # the read of the home (its `now`) it last caught up for
        self.holders: Dict[str, Tuple[Any, ...]] = {}
        self.building: Set[Any] = set()
        self.reads_by_channel = False

    # ---- catching up

    def agents(self, conn: sqlite3.Connection, only: Optional[Iterable[str]], now: float) -> List[AgentRead]:
        """The agents of `only` (None: every channel), each as `_agents` has it, newest created first; with `watch`
        where its process is seen running (home()'s: feed.py's `watch_processes`). sqlite3.Error: the database could
        not be read (what was caught up before kept)."""
        begun = not conn.in_transaction             # what it reads, as of one moment: a read transaction, its
        #                                             snapshot taken at its first read, under the lock -- so never older
        #                                             than one another read has caught the index up to
        if begun:
            conn.execute("BEGIN")
        try:
            return self._agents(conn, only, now)
        finally:
            if begun and conn.in_transaction:
                conn.rollback()

    def _agents(self, conn: sqlite3.Connection, only: Optional[Iterable[str]], now: float) -> List[AgentRead]:
        with self.lock:
            if not self.loaded:
                self.loaded = True
                self._load()
            if agent_log.CHANNEL not in agent_log.columns(conn, "events"):
                return []
            if CHECK or now != self.caught_now:            # once for a read of the home: each group's at that moment
                self.catch_up(conn)
                self.holders = self._holders()
                self.building = home_reads.running_builds(conn)
                self.reads_by_channel = agent_log.CHANNEL in agent_log.columns(conn, "_reads")
                self.caught_now = now
            wanted = None if only is None else set(only)
            chans = sorted(ch for ch, c in self.channels.items()
                           if c["n"] and not c.get("gone") and (wanted is None or ch in wanted))
            out = [self._agent(conn, ch, self.channels[ch]) for ch in chans]
            if KEEP and (self.dirty or self.reset) and time.time() - self.saved_at >= SAVE_SECONDS:
                _saver.ask(self)                      # (kept off this read: it waits on nothing of agent.db's write)
        out.sort(key=lambda a: a.created or 0, reverse=True)
        if CHECK:
            self._check(conn, wanted, out, now)
        return out

    def catch_up(self, conn: sqlite3.Connection) -> None:
        """What was written since folded in (module doc)."""
        with self.lock:
            if self.mark is not None:
                found = conn.execute("SELECT inserted_at, event_id FROM events WHERE row_id = ?", (self.mark[0],)).fetchone()
                if found is None or [found[0], found[1]] != self.mark[1:]:   # made again: from its start
                    self._reset()
            self._events(conn)
            if agent_log.CHANNEL in agent_log.columns(conn, "_reads"):
                self._reads(conn)
            tables = agent_log.tables(conn)
            self._withdrawals(conn, tables)
            self._tasks(conn, tables)
            self._counts(conn)

    def _types(self, conn: sqlite3.Connection) -> None:
        self.types = query.type_names(conn)

    def _events(self, conn: sqlite3.Connection) -> None:
        if not self.types:
            self._types(conn)
        while True:
            user = [t for t, n in self.types.items() if n == "user_message"]
            payload = [t for t, n in self.types.items() if n in HARNESS + ("recap", "name", event_types.STARTED_BY)]
            rows = conn.execute(
                f"SELECT row_id, event_type_id, {agent_log.CHANNEL}, inserted_at, "
                f"CASE WHEN event_type_id IN ({', '.join(map(str, user)) or 'NULL'}) THEN text END, "
                f"CASE WHEN event_type_id IN ({', '.join(map(str, payload)) or 'NULL'}) THEN payload_json END, event_id "
                f"FROM events WHERE row_id > ? ORDER BY row_id LIMIT ?", (self.events_after, BATCH)).fetchall()
            if not rows:
                return
            if any(r[1] not in self.types for r in rows):     # a type added since: read again with it
                self._types(conn)
                if any(r[1] not in self.types for r in rows):
                    self.types.update({r[1]: "" for r in rows if r[1] not in self.types})
                continue
            for row, tid, ch, at, text, raw, _ in rows:
                if ch is not None:
                    self._event(row, self.types[tid], ch, at, text, raw)
            last = rows[-1]
            self.events_after, self.mark = last[0], [last[0], last[3], last[6]]
            if len(rows) < BATCH:
                return

    def _event(self, row: int, name: str, ch: str, at: str, text: Optional[str], raw: Optional[str]) -> None:
        c = self.channels.get(ch)
        if c is None:
            c = self.channels[ch] = _new()
        self.dirty.add(ch)
        if row > c["row"]:
            c["row"] = row
        if name not in agent_log.RECORDS and name not in agent_log.APP_RECORDS and "." not in name:
            c["n"] += 1
            c["first"], c["last"] = _min(c["first"], at), _max(c["last"], at)
            c["gone"] = False                         # its conversation goes on: an agent of the list again
        elif name == event_types.SESSION_DISCARDED:   # discarded (home_reads.py's `discarded`): no agent of the list
            c["gone"] = True
        elif name in REVIVED:
            c["gone"] = False
        if name in ANSWERED:
            c["ans"] = _max(c["ans"], at)
        elif name == "user_message":
            if HAND_BACK not in (text or "").lower():
                c["users"].append(row)
                del c["users"][:-USERS_KEPT]
        elif name == "recap":
            if ch and (c["recap"] is None or row > c["recap"][0]):
                c["recap"] = [row, (agent_log.parsed(raw) or NO_OBJECT).get("text"), at]
        elif name in HARNESS:
            if c["harness"] is None or row > c["harness"][0]:
                c["harness"] = [row, (agent_log.parsed(raw) or NO_OBJECT).get("harness")]
        elif name == event_types.STARTED_BY and ch:
            got = agent_log.parsed(raw) or NO_OBJECT
            if got.get("by") and (c.get("by") is None or row > c["by"][0]):
                c["by"] = [row, str(got["by"]), bool(got.get("subagent"))]
        elif name == "name" and ch:
            got = agent_log.parsed(raw) or {}
            key = [agent_log.seconds(at) or 0, row]
            mine = "uname" if got.get("by") == "user" else "oname"
            if c[mine] is None or key >= c[mine][:2]:
                c[mine] = key + [" ".join((got.get("text") or "").split())[:120], got.get("by")]

    def _reads(self, conn: sqlite3.Connection) -> None:
        cols = agent_log.columns(conn, "_reads")
        process = "pid, pid_started" if {"pid", "pid_started"} <= cols else "NULL, NULL"
        while True:
            rows = conn.execute(f"SELECT read_id, {agent_log.CHANNEL}, read_at, {process} FROM _reads WHERE read_id > ? "
                                f"ORDER BY read_id LIMIT ?", (self.reads_after, BATCH)).fetchall()
            for read, ch, at, pid, started in rows:
                if ch is None:
                    continue
                c = self.channels.get(ch)
                if c is None:
                    c = self.channels[ch] = _new()
                self.dirty.add(ch)
                c["reads"] += 1
                c["read_at"] = _max(c["read_at"], at)
                if read > c["read"]:
                    c["read"], c["sent"] = read, None            # its sizes read for it (`_agent`)
                if pid is not None and read > c["prow"]:
                    c["prow"], c["pid"], c["pstart"] = read, pid, started
                if pid is not None:                              # each process's first call: when it began having it
                    firsts = c["firsts"]
                    k = next((i for i, f in enumerate(firsts) if f[0] == pid and f[1] == started), None)
                    if k is None:
                        firsts.append([pid, started, at])
                        del firsts[:-16]
                    else:
                        firsts[k][2] = _min(firsts[k][2], at)
            if rows:
                self.reads_after = rows[-1][0]
            if len(rows) < BATCH:
                return

    def _withdrawals(self, conn: sqlite3.Connection, tables: Set[Any]) -> None:
        if "_withdrawn" not in tables:
            self.withdrawn, self.withdrawn_mark = set(), None
            return
        mark = list(conn.execute("SELECT count(*), max(row_id), total(row_id) FROM _withdrawn").fetchone())
        if mark != self.withdrawn_mark:
            self.withdrawn = {r for (r,) in conn.execute("SELECT row_id FROM _withdrawn")}
            self.withdrawn_mark = mark

    def _tasks(self, conn: sqlite3.Connection, tables: Set[Any]) -> None:
        if "tasks" not in tables:
            self.tasks, self.tasks_mark = {}, None
            return
        mark = list(conn.execute("SELECT count(*), max(rowid) FROM tasks").fetchone())
        if mark != self.tasks_mark:
            self.tasks = dict(conn.execute("SELECT channel_key, count(*) FROM tasks GROUP BY channel_key"))
            self.tasks_mark = mark
            self.dirty.update(ch for ch in self.tasks if ch in self.channels)

    def _counts(self, conn: sqlite3.Connection) -> None:
        """What "counts" told of: those reads' sizes read again (`_agent` reads a newest read's when its `sent` is None)."""
        with _lock:
            told = _told.pop(os.path.realpath(self.path), None)
        if not told:
            return
        by_read = {c["read"]: c for c in self.channels.values() if c["read"]}
        for read in told["reads"]:
            if read in by_read:
                by_read[read]["sent"] = None
        for ch in told["channels"]:
            if ch in self.channels:
                self.channels[ch]["sent"] = None
        if told["newest"]:
            for read in sorted(by_read)[-NEWEST_COUNTED:]:
                by_read[read]["sent"] = None

    # ---- each agent

    def _holders(self) -> Dict[str, Tuple[Any, ...]]:
        """{session: (pid, started, opened_by, opened_at, alive)} of execution's claims (home_reads.py's `claimed`)
        whose process is not known ended."""
        out: Dict[str, Tuple[Any, ...]] = {}
        for ch, pid, started, by, opened in home_reads.claimed():
            alive = self._alive(pid, started)
            if alive is not False:
                out[ch] = (pid, started, by, opened, alive)
        return out

    def _alive(self, pid: Any, started: Any) -> Optional[bool]:
        if (pid, started) in self.ended:
            return False
        alive: Optional[bool] = cast(Any, recorded).alive(pid, started)      # (the library's, untyped there)
        if alive is False:
            self.ended.add((pid, started))
        return alive

    def _agent(self, conn: sqlite3.Connection, ch: str, c: Dict[str, Any]) -> AgentRead:
        if c["read"] and c["sent"] is None:          # its newest read's sizes, read once for it
            self._sizes(conn, c)
        a = AgentRead(channel=ch, events=c["n"], created=_seconds(c["first"]),
                      last_event=_seconds(c["last"]))
        watch = None
        if self.reads_by_channel:
            if c["reads"]:
                a.reads, a.last_read = c["reads"], _seconds(c["read_at"])
            if c["read"]:
                for k, v in c["sizes"].items():
                    setattr(a, k, v)
                a.cwd, a.sent_tokens = c["cwd"], c["sent"]
            if c["pid"] is not None:
                since = next((f[2] for f in c["firsts"] if f[0] == c["pid"] and f[1] == c["pstart"]), None)
                alive = self._alive(c["pid"], c["pstart"])
                a.took(Process(pid=c["pid"], alive=alive, called=True,
                               since=_seconds(since) if c["pstart"] is not None else None))
                if alive:
                    watch = (c["pid"], c["pstart"])
        held = self.holders.get(ch)
        if held is not None:
            pid, started, by, opened, alive = held
            a.took(Process(pid=pid, alive=True, since=_seconds(opened), holder=HolderRead(pid=pid, by=by)))
            watch = (pid, started) if alive else None
        if ch in self.tasks:
            a.tasks = self.tasks[ch]
        harness = c["harness"][1] if c["harness"] else None
        a.harness = harness
        said, said_at, a.last_user_by = self._said(conn, ch, c, harness)
        a.last_user_message = said
        a.recap = RecapRead(text=" ".join((c["recap"][1] or "").split())[:600], at=_seconds(c["recap"][2])) \
            if c["recap"] else None
        user, other = c["uname"], c["oname"]
        a.name = NameRead(text=user[2], by=user[3]) if user and user[2] else \
            (NameRead(text=other[2], by=other[3]) if other else None)
        answered = _seconds(c["ans"]) or None if c["ans"] else None
        a.last = max(a.last_read or 0, answered or 0) or (None if a.reads else a.last_event)
        a.building = ch in self.building
        a.said_at = said_at
        a.watch = watch
        a.started_by, a.subagent = (c["by"][1], bool(c["by"][2:3] and c["by"][2])) if c.get("by") else (None, False)
        return a

    def _sizes(self, conn: sqlite3.Connection, c: Dict[str, Any]) -> None:
        cols = agent_log.columns(conn, "_reads")
        sizes = [k for k in ("est_tokens", "real_tokens", "limit_tokens") if k in cols]
        got = conn.execute(f"SELECT {', '.join(['read_id'] + sizes + (['p_cwd'] if 'p_cwd' in cols else []))} FROM _reads "
                           f"WHERE read_id = ?", (c["read"],)).fetchone()
        if got is None:
            return
        c["sizes"] = {k: got[k] for k in sizes}
        c["cwd"] = got["p_cwd"] if "p_cwd" in cols else None
        c["sent"] = home_reads.read_sent(conn, c["read"])

    def _said(self, conn: sqlite3.Connection, ch: str, c: Dict[str, Any],
              harness: Optional[str]) -> Tuple[Optional[str], Optional[float], Optional[Dict[str, Any]]]:
        """(what the agent was last ASKED, as it was typed, clipped -- the newest user message not withdrawn that is no
        notice (model/sender.py's `is_notice`: a watch's news, an app's own message, which wake an agent but ask it
        nothing), among those kept (USERS_KEPT); every one a notice, the newest; when ag stored the newest of them all,
        notice or not (`said_at`: a message came); who the one asked is from -- another actor, a coordinator agent, an
        app carrying the user's words: its delivery's Sender (step 30), None: the user's own), kept by the newest row:
        its senders looked up once, as it is new (a delivery is recorded before it is typed)."""
        users = [r for r in c["users"] if r not in self.withdrawn]
        if not users and c["users"]:                 # all kept withdrawn: the ones before them
            c["users"] = self._users_before(conn, c["users"][0])
            users = [r for r in c["users"] if r not in self.withdrawn]
        row = users[-1] if users else 0
        if c["msg"] is not None and len(c["msg"]) == 5 and c["msg"][:2] == [row, harness]:   # (one kept before
            return c["msg"][2], c["msg"][3], c["msg"][4]                                        # its sender: again)
        said, stored, by = "", None, None
        if row:
            delivered = senders.deliveries(conn, [ch]).get(ch, {})
            by_row = senders.delivered_rows(conn, [ch]).get(ch)
            fired = senders.firings(conn, [ch]).get(ch)
            newest: Optional[Tuple[str, Optional[Dict[str, Any]]]] = None
            for r in reversed(users):
                words, at = self._words(conn, r, harness)
                who = senders.sender(words, delivered, r, by_row, fired, at) if words else None
                if newest is None:
                    newest, stored = (words, who), at
                if not sender_kinds.is_notice(who):
                    said, by = words, who
                    break
            else:
                said, by = newest if newest is not None else ("", None)
        msg: List[Any] = [row, harness, " ".join(said.split())[:600] or None, stored, by]
        c["msg"] = msg
        return msg[2], msg[3], msg[4]

    @staticmethod
    def _words(conn: sqlite3.Connection, row: int, harness: Optional[str]) -> Tuple[str, Optional[float]]:
        """The user message stored as `row`: its words as the user typed them (its harness's rules read them where
        none were kept), and when ag stored it."""
        words = "p_words" if "p_words" in agent_log.columns(conn, "events") else "NULL"
        got = conn.execute(f"SELECT text, payload_json, {words}, inserted_at FROM events WHERE row_id = ?",
                           (row,)).fetchone()
        if got is None:
            return "", None
        typed = got[2]
        text = "" if typed is not None else ((got[0] if got[0] else agent_log.readable(got[1])) or "")
        return (typed if typed is not None else harnesses.words(text, harness)[1]), agent_log.seconds(got[3])

    def _users_before(self, conn: sqlite3.Connection, row: int) -> List[int]:
        ch = next((k for k, v in self.channels.items() if v["users"] and v["users"][0] == row), None)
        if ch is None:
            return []
        got = conn.execute(f"SELECT e.row_id, e.text FROM events e JOIN event_types t ON {agent_log.BY_CHANNEL} "
                           f"WHERE ifnull(e.{agent_log.CHANNEL}, '') = ? AND t.name = 'user_message' AND e.row_id < ? "
                           f"ORDER BY e.row_id DESC LIMIT ?", (ch, row, 4 * USERS_KEPT)).fetchall()
        kept = [r for r, text in got if HAND_BACK not in (text or "").lower() and r not in self.withdrawn]
        return sorted(kept)[-USERS_KEPT:]

    def _check(self, conn: sqlite3.Connection, wanted: Optional[Set[Any]], out: List[AgentRead], now: float) -> None:
        mine = [dataclasses.replace(a, watch=None) for a in out]
        theirs = home_reads.agents_of(conn, now, wanted)
        if mine != theirs:
            diff = [(a.channel, {f.name: (getattr(a, f.name), getattr(b, f.name)) for f in dataclasses.fields(a)
                                 if getattr(a, f.name) != getattr(b, f.name)})
                    for a, b in zip(mine, theirs) if a != b]
            raise AssertionError(f"the home's index differs from _agents: {diff[:5]} "
                                 f"({len(mine)} and {len(theirs)} agents)")

    # ---- the snapshot

    def _file(self) -> str:
        return os.path.relpath(os.path.realpath(self.path), os.path.realpath(paths.HOME))

    def _load(self) -> None:
        try:
            with store.reading() as conn:
                if conn is None or not (store.has(conn, STATE) and store.has(conn, CHANNELS)):
                    return
                got = conn.execute(f"SELECT kept FROM {STATE} WHERE file = ?", (self._file(),)).fetchone()
                if got is None:
                    return
                kept = json.loads(got[0])
                if kept.get("version") != VERSION:
                    return
                rows = conn.execute(f"SELECT channel, kept FROM {CHANNELS} WHERE file = ?", (self._file(),)).fetchall()
        except Exception as exc:  # noqa: BLE001 - read from the start instead
            agent_log.say(f"the home's index of {self.path} not read ({exc!r}): read from its start")
            return
        self.channels = {ch: json.loads(raw) for ch, raw in rows}
        self.events_after, self.reads_after, self.mark = kept["events_after"], kept["reads_after"], kept["mark"]
        self.ended = {tuple(e) for e in kept.get("ended", [])}
        self.reset, self.dirty = False, set()

    def save(self) -> None:
        """Its snapshot kept: the channels changed since, its marks; whole after a start from the beginning. What is
        written is taken under its lock -- the index as it is at that moment, its marks with it -- and written with
        the lock let go: a read of the home never waits for the write (the server's, on a copy of the home's data).
        One write at a time (`saving`), so an older snapshot is never written after a newer. Not written: what it
        took is the index's to keep again, with whatever changed meanwhile."""
        with self.saving:
            with self.lock:
                if not self.loaded:
                    return
                whole = self.reset
                dirty = list(self.channels) if whole else [ch for ch in self.dirty if ch in self.channels]
                file = self._file()
                rows = [(file, ch, json.dumps(self.channels[ch])) for ch in dirty]
                kept = json.dumps({"version": VERSION, "events_after": self.events_after,
                                   "reads_after": self.reads_after, "mark": self.mark,
                                   "ended": sorted(list(e) for e in self.ended)[-256:]})
                epoch = self.epoch
                self.dirty, self.reset = set(), False
            try:
                with store.transaction(STATE, CHANNELS) as db:
                    if whole:
                        db.execute(f"DELETE FROM {CHANNELS} WHERE file = ?", (file,))
                    db.executemany(f"INSERT OR REPLACE INTO {CHANNELS} (file, channel, kept) VALUES (?, ?, ?)", rows)
                    db.execute(f"INSERT OR REPLACE INTO {STATE} (file, kept, kept_at) VALUES (?, ?, ?)",
                               (file, kept, time.time()))
            except Exception:
                with self.lock:                        # kept the next time
                    self.dirty |= set(dirty)
                    self.reset = self.reset or whole
                raise
            with self.lock:
                if self.epoch != epoch:                # read from its start again while this was written: what is
                    self.reset = True                  # kept is of before -- kept whole the next time
                self.saved_at = time.time()
