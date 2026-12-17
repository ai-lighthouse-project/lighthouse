"""The reducer (step.py) run over the home: each database's new events read after the last row read, each agent's
state stepped on, and kept (DESIGN.md, "Decisions": `state` keeps a snapshot and the last row read).

    Follower(keep, version, info)  `keep`: the snapshot kept in agent.db, so a restart reads only what came after;
                             `version`: the count a change's version never goes below (the hub's); `info`: each
                             harness's info by its name, for the reducer (step.py's `Lookup`: the agent service's,
                             from the harnesses' registry)
      catch_up(now)          every database's new events stepped on, then the clock (`now`, default the time) for each
                             agent due: the agents whose state changed, by id
      start(hub)             catching up in a thread of its own, woken by each change the hub rings and by the next
                             deadline -- the follower that answers the home's reads from then on (`states`); `after`
                             its callbacks, run after each catch-up
      close()                the thread stopped, the snapshot kept
      tracked(agent)         its state, with what the reducer remembers (the model's AgentState; None: not known)
      source(agent)          the source its state is read from (None: not known)
      changes(since)         the agents changed after version `since` (None: every one), each its state now, by version
                             (the model's StateChanged)
      at_row(source)         the last row read of a database
      say(line)              a line in the platform's log, the same one at most every ERROR_SECONDS

    states(source, agents, now, follower, info)   the states of some agents of a database (None: all), as a read of the home finds them:
                             the started follower's, caught up first, where one follows this home; else read for them
                             alone, from the database's start (`replayed`): a test's home, `lighthouse --out`, a
                             command's read
    replayed(conn, agents, info)   the states of some agents of a database (None: all), from its start: their events
                             alone

A source is a database of the home's events (lighthouse/agents/knowledge/state/tail.py's `sources`): "" for the home's one,
else a group's own. The snapshot is two tables of agent.db (the store's db.py): each agent's state (`agent_states`) and
each source's last row read (`agent_state_rows`), written together, so they always agree; one an older reducer kept,
which remembered less, is read again from the start. A catch-up steps each agent's events on its memory, and works its state out once. A database whose newest row is below the last
row read (made again) is read again from its start; one no longer in the home, forgotten.

A version is a count of this follower's: each change of an agent's state (what it says, not what it remembers)
takes the next, never below `version()`, so a command that answers the hub's count after its change finds its effect
at that version or later.
"""

import json
import os
import sqlite3
import sys
import threading
import time
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any, Callable, Dict, Generator, Iterable, List, Optional, Protocol, Set, Tuple

from lighthouse.agents.model.event import Event
from lighthouse.agents.model.state import Memory, StateChanged, says
from lighthouse.agents.knowledge.state import tail
from lighthouse.agents import db as store
from lighthouse.core import home
from lighthouse.core.db.copy import context_owner_folder

from lighthouse.agents.knowledge.state import step as reducer

STATES, ROWS = "agent_states", "agent_state_rows"
STATES_SCHEMA = ("CREATE TABLE IF NOT EXISTS agent_states (source TEXT NOT NULL, agent TEXT NOT NULL, "
                 "v INTEGER NOT NULL, state TEXT NOT NULL, PRIMARY KEY (source, agent))")
ROWS_SCHEMA = ("CREATE TABLE IF NOT EXISTS agent_state_rows (source TEXT PRIMARY KEY, last_row INTEGER NOT NULL, "
               "kept_at REAL NOT NULL)")
store.table(STATES, STATES_SCHEMA)
store.table(ROWS, ROWS_SCHEMA)

BATCH = 5000                 # events read at once
FEW = 40                     # agents read alone by their channel (its index); more: the database's events all read
SAVE_SECONDS = 5.0           # the snapshot written at most this often (and when the follower stops)
WAIT_SECONDS = 5.0           # caught up at least this often with no ring: a ring lost
SETTLE_SECONDS = 0.05        # after a ring, this long for the rest of a write's rings to come
ERROR_SECONDS = 60.0         # the same failure said again at most this often

Key = Tuple[str, str]        # (source, agent)
Gone = Tuple[str, Optional[str]]   # a key forgotten: (source, agent), or (source, None) for the source itself
Shown = Dict[str, Any]       # what a change of an agent's state is told by (`_shown`)
Touched = Dict[Key, Optional[Shown]]   # the agents a catch-up touched, each as it was shown before (None: new)


class Rings(Protocol):
    """What the follower is woken by (knowledge/feed.py's Hub): a listener on every change rung."""

    def listen(self, fn: Callable[[Optional[str]], None]) -> None: ...


class Follower:
    def __init__(self, keep: bool = True, version: Optional[Callable[[], int]] = None,
                 info: Optional[reducer.Lookup] = None):
        self.keep, self.version, self.info = keep, version, info
        self.lock = threading.RLock()
        self.states: Dict[Key, reducer.AgentState] = {}
        self.where: Dict[str, Key] = {}          # agent -> its key (its newest source's)
        self.rows: Dict[str, int] = {}           # source -> the last row read there
        self.v = 0
        self.dirty: Set[Key] = set()             # the keys changed since the snapshot was kept
        self.gone: Set[Gone] = set()             # the keys forgotten since
        self.saved_at = 0.0
        self.loaded = not keep
        self.caught_up = False                   # every source read to its end once
        self.after: List[Callable[[], None]] = []
        self.wakened = threading.Event()
        self.stopping = threading.Event()
        self.thread: Optional[threading.Thread] = None
        self.said: Dict[str, float] = {}         # a failure's words -> when last said
        self.home = home.HOME                    # the home it follows
        self.copy = home.copied(self.home)
        self.snapshot_key: Optional[str] = None

    def _cache(self) -> Path:
        return context_owner_folder(self.home) / "follower.db"

    def _key(self) -> Optional[str]:
        # Scope reductions and replica replacement replace these files.
        # Include the owner's pair too, whose row numbers the snapshot uses.
        current = self._cache().parent / "current"
        paths = (home.log_db(self.home), home.context_db(self.home), current / "log.db", current / "context.db")
        files: List[Optional[Tuple[int, int, float]]] = []
        for path in paths:
            try:
                stat = os.stat(path)
            except FileNotFoundError:
                files.append(None)
            else:
                files.append((stat.st_dev, stat.st_ino, getattr(stat, "st_birthtime", 0)))
        return json.dumps(files) if files[0] is not None else None

    @contextmanager
    def _snapshot(self, *, writing: bool = False) -> Generator[Optional[sqlite3.Connection], None, None]:
        if not self.copy:
            use = store.transaction(STATES, ROWS) if writing else store.reading()
            with use as conn:
                yield conn
            return
        file = self._cache()
        if self.snapshot_key is None or (not writing and not file.exists()):
            yield None
            return
        # Use the same transaction for the stored position, row cursors and states.
        with closing(sqlite3.connect(file, timeout=0.1)) as conn, conn:
            if writing:
                conn.execute("BEGIN IMMEDIATE")
                conn.execute(STATES_SCHEMA)
                conn.execute(ROWS_SCHEMA)
                conn.execute("CREATE TABLE IF NOT EXISTS snapshot_scope (key TEXT PRIMARY KEY)")
            old = conn.execute("SELECT key FROM snapshot_scope").fetchone() if store.has(conn, "snapshot_scope") else None
            if old != (self.snapshot_key,):
                if not writing:
                    yield None
                    return
                conn.execute(f"DELETE FROM {STATES}")
                conn.execute(f"DELETE FROM {ROWS}")
                conn.execute("DELETE FROM snapshot_scope")
                conn.execute("INSERT INTO snapshot_scope VALUES (?)", (self.snapshot_key,))
            yield conn

    # ---- reading

    def catch_up(self, now: Optional[float] = None) -> List[str]:
        """Every source's new events stepped on, then the clock at `now` for each agent due; the snapshot kept, at most
        every SAVE_SECONDS. The agents whose state changed."""
        with self.lock:
            touched: Touched = {}
            if self.copy:
                key = self._key()
                if key != self.snapshot_key:
                    for source in {s for s, _ in self.states} | self.rows.keys():
                        self._forget(source, touched)
                    self.snapshot_key = key
                    self.caught_up = False
            if not self.loaded:
                self._load()
            names = tail.sources()
            for source in [s for s in self.rows if s not in names]:
                self._forget(source, touched)
            for source in names:
                self._read(source, touched)
            if self.copy and self._key() != self.snapshot_key:
                # A source changed during the read. No memory or cursor from
                # that read can be used with the replacement on the next pass.
                for source in {s for s, _ in self.states} | self.rows.keys():
                    self._forget(source, touched)
                self.caught_up = False
                self.wake()
                return self._versioned(touched)
            now = time.time() if now is None else now
            for key, s in list(self.states.items()):
                if s.due is not None and s.due <= now:
                    self._step(key, [reducer.tick(now)], touched)
            changed = self._versioned(touched)
            self.caught_up = True
            if self.keep and (self.dirty or self.gone) and time.time() - self.saved_at >= SAVE_SECONDS:
                try:
                    self.save()
                except Exception as exc:  # noqa: BLE001 - kept the next time
                    self.say(f"state: its snapshot not kept: {exc!r}")
            return changed

    def _read(self, source: str, touched: Touched) -> None:
        conn = tail.opened(source)
        if conn is None:
            return
        try:
            after = self.rows.get(source, 0)
            if after and tail.newest_row(conn) < after:          # made again: read from its start
                self._forget(source, touched)
                after = 0
            working: Dict[Key, Memory] = {}      # each agent's memory stepped on, its state worked out once after
            while True:
                events = tail.events_after(conn, after, BATCH)
                for e in events:
                    if not e.agent:
                        continue
                    key = (source, e.agent)
                    memory = working.get(key)
                    if memory is None:
                        before = self.states.get(key)
                        touched.setdefault(key, _shown(before) if before is not None else None)
                        memory = working[key] = reducer.memory_of(before)
                    reducer.remember(memory, e)
                if events:
                    after = self.rows[source] = _last_row(events, after)
                if len(events) < BATCH:
                    break
        finally:
            conn.close()
        for key, memory in working.items():
            self.states[key] = reducer.worked_out(self.states.get(key), key[1], memory, self.info)
            self.where[key[1]] = key
            self.dirty.add(key)

    def _step(self, key: Key, events: List[Event], touched: Touched) -> None:
        """The agent's state stepped on `events`, in order, worked out once after them."""
        before = self.states.get(key)
        if key not in touched:
            touched[key] = _shown(before) if before is not None else None
        self.states[key] = reducer.step_all(before, events, self.info)
        self.where[key[1]] = key
        self.dirty.add(key)

    def _forget(self, source: str, touched: Touched) -> None:
        for key in [k for k in self.states if k[0] == source]:
            touched.setdefault(key, _shown(self.states[key]))
            del self.states[key]
            self.dirty.discard(key)
            self.gone.add(key)
            if self.where.get(key[1]) == key:
                del self.where[key[1]]
        self.rows.pop(source, None)
        self.gone.add((source, None))

    def _versioned(self, touched: Touched) -> List[str]:
        """Each touched agent whose shown state changed given the next version."""
        changed: List[str] = []
        for key, before in touched.items():
            s = self.states.get(key)
            if s is None:
                self.v += 1                          # forgotten: a deletion, with nothing kept to say it
                changed.append(key[1])
                continue
            if _shown(s) != before:
                self.v = max(self.v + 1, self.version() if self.version else 0)
                s.v = self.v
                changed.append(key[1])
        return changed

    def tick(self, now: float) -> None:
        """Every agent told the time is `now`."""
        with self.lock:
            touched: Touched = {}
            for key in list(self.states):
                self._step(key, [reducer.tick(now)], touched)
            self._versioned(touched)

    # ---- answering

    def current(self, source: str, agents: Iterable[str], through: int) -> Optional[Dict[str, reducer.AgentState]]:
        """Use the requested states if the follower is idle and has this snapshot."""
        if not self.lock.acquire(blocking=False):
            return None
        try:
            if (not self.caught_up or self.rows.get(source, 0) != through or
                    (self.copy and self._key() != self.snapshot_key)):
                return None
            return {agent: state for agent in agents if (state := self.states.get((source, agent))) is not None}
        finally:
            self.lock.release()

    def tracked(self, agent: str) -> Optional[reducer.AgentState]:
        with self.lock:
            if self.copy and self._key() != self.snapshot_key:
                return None
            key = self.where.get(agent)
            s = self.states.get(key) if key else None
            return s if s is not None and reducer.listed(s) else None

    def source(self, agent: str) -> Optional[str]:
        """The source its state is read from (None: not known): a group's own database, or "" for the home's one."""
        with self.lock:
            key = self.where.get(agent)
            return key[0] if key else None

    def agents(self) -> Dict[Key, reducer.AgentState]:
        with self.lock:
            return {} if self.copy and self._key() != self.snapshot_key else dict(self.states)

    def at_row(self, source: str) -> int:
        with self.lock:
            return self.rows.get(source, 0)

    def changes(self, since: Optional[int] = None) -> List[StateChanged]:
        """The agents whose state changed after version `since`, each as it is now, oldest change first: one discarded
        with no state. `since` None: every agent listed, a snapshot."""
        with self.lock:
            if self.copy and self._key() != self.snapshot_key:
                return []
            found = [(s.v, key, s) for key, s in self.states.items() if since is None or s.v > since]
        out: List[StateChanged] = []
        for v, key, s in sorted(found, key=lambda f: f[0]):
            if not reducer.listed(s):
                if since is not None and s.memory.discarded:
                    out.append(StateChanged(v=v, agent=key[1]))
                continue
            out.append(StateChanged(v=v, agent=key[1], state=s))
        return out

    # ---- the snapshot

    def _load(self) -> None:
        self.loaded = True
        try:
            with self._snapshot() as conn:
                if conn is None or not (store.has(conn, STATES) and store.has(conn, ROWS)):
                    return
                rows = {source: last for source, last in conn.execute(f"SELECT source, last_row FROM {ROWS}")}
                states = conn.execute(f"SELECT source, agent, v, state FROM {STATES}").fetchall()
        except Exception as exc:  # noqa: BLE001 - read from the start instead
            self.say(f"state: its snapshot not read ({exc}); reading the log from its start")
            return
        for source, agent, v, raw in states:
            if source not in rows:
                continue
            try:
                kept = json.loads(raw)
                s = reducer.AgentState.from_dict(kept)
            except (ValueError, TypeError, KeyError):
                rows.pop(source, None)                      # read that source again whole
                continue
            if not reducer.of_this_reducer(kept.get("memory") or {}):      # kept by a reducer that remembered less: all read again,
                self.say("state: its snapshot is an older reducer's; reading the log from its start")   # versions on
                self.states, self.where = {}, {}                                                        # from its own
                self.v = max([self.v] + [kept for _, _, kept, _ in states])
                self.gone |= {(src, kept) for src, kept, _, _ in states}
                return
            s.v = v
            self.states[(source, agent)] = s
            self.where[agent] = (source, agent)
            self.v = max(self.v, v)
        self.states = {k: s for k, s in self.states.items() if k[0] in rows}
        self.where = {a: k for a, k in self.where.items() if k in self.states}
        self.rows = rows

    def save(self) -> None:
        """The agents changed since, and the last row read of each source, kept in one transaction."""
        with self.lock:
            dirty, gone = list(self.dirty), list(self.gone)
            states = [(k[0], k[1], self.states[k].v, json.dumps(self.states[k].to_dict())) for k in dirty
                      if k in self.states]
            rows = list(self.rows.items())
            self.dirty, self.gone = set(), set()
        try:
            with self._snapshot(writing=True) as conn:
                if conn is None or (self.copy and self._key() != self.snapshot_key):
                    return
                for source, agent in gone:
                    if agent is None:
                        conn.execute(f"DELETE FROM {ROWS} WHERE source = ?", (source,))
                    conn.execute(f"DELETE FROM {STATES} WHERE source = ? AND (? IS NULL OR agent = ?)",
                                 (source, agent, agent))
                conn.executemany(f"INSERT OR REPLACE INTO {STATES} (source, agent, v, state) VALUES (?, ?, ?, ?)", states)
                conn.executemany(f"INSERT OR REPLACE INTO {ROWS} (source, last_row, kept_at) VALUES (?, ?, ?)",
                                 [(source, last, time.time()) for source, last in rows])
        except Exception:
            with self.lock:                                 # kept the next time
                self.dirty |= set(dirty)
                self.gone |= set(gone)
            raise
        self.saved_at = time.time()

    # ---- the thread

    def start(self, hub: Optional[Rings] = None) -> "Follower":
        """Caught up in a thread of its own from now on, woken by `hub`'s rings (knowledge/feed.py's Hub) and its
        deadlines."""
        if hub is not None:
            hub.listen(self.wake)
        self.thread = threading.Thread(target=self._run, name="agent-state", daemon=True)
        self.wake()                                         # caught up at once: before a page's first read, if it can
        self.thread.start()
        return self

    def wake(self, *_: Any) -> None:
        self.wakened.set()

    def _run(self) -> None:
        while not self.stopping.is_set():
            self.wakened.wait(self._wait())
            if self.stopping.is_set():
                break
            self.stopping.wait(SETTLE_SECONDS)
            self.wakened.clear()
            if not os.path.isdir(home.HOME):
                continue                                    # its home gone (a test's): nothing to read
            try:
                self.catch_up()
            except Exception as exc:  # noqa: BLE001 - the platform goes on without it
                self.say(f"state: the log not followed: {exc!r}")
                continue
            for fn in list(self.after):
                try:
                    fn()
                except Exception as exc:  # noqa: BLE001
                    self.say(f"state: {getattr(fn, '__qualname__', fn)} failed: {exc!r}")

    def _wait(self) -> float:
        with self.lock:
            due = min((s.due for s in self.states.values() if s.due is not None), default=None)
        if due is None:
            return WAIT_SECONDS
        return min(WAIT_SECONDS, max(0.0, due - time.time()))

    def close(self) -> None:
        self.stopping.set()
        self.wakened.set()
        if self.thread is not None and self.thread is not threading.current_thread():
            self.thread.join(timeout=10)
        if self.keep and self.loaded and (self.dirty or self.gone) and os.path.isdir(home.HOME):
            try:
                self.save()
            except Exception as exc:  # noqa: BLE001
                self.say(f"state: its snapshot not kept: {exc!r}")

    def say(self, line: str) -> None:
        """`line` in the platform's log -- the same line at most every ERROR_SECONDS."""
        now = time.time()
        if now - self.said.get(line, 0.0) >= ERROR_SECONDS:
            self.said[line] = now
            print(f"platform: {line}", file=sys.stderr, flush=True)


def states(source: str, agents: Optional[Iterable[str]] = None, now: Optional[float] = None,
           follower: Optional[Follower] = None, info: Optional[reducer.Lookup] = None, *, selected: bool = False) -> Dict[str, reducer.AgentState]:
    """The states of `agents` of the database `source` (None: every one it has), by agent, as a read of the home finds
    them (module doc): `follower`'s, the agent service's (the reader is given it), where it follows this home --
    caught up first, so it has read at least what the database held as the read began -- else read for them alone
    (`replayed`). An agent nothing is known of is left out. sqlite3.Error: the database could not be read."""
    wanted = None if agents is None else set(agents)
    if follower is not None and (follower.home != home.HOME or follower.stopping.is_set()):
        follower = None
    if follower is not None and not selected:
        try:
            follower.catch_up(now)
        except Exception as exc:  # noqa: BLE001 - this read works them out itself
            follower.say(f"state: the log not followed: {exc!r}")
        else:
            with follower.lock:
                return {agent: s for (src, agent), s in follower.states.items()
                        if src == source and (wanted is None or agent in wanted)}
    conn = tail.opened(source)
    if conn is None:
        return {}
    try:
        cached = (follower.current(source, wanted, tail.newest_row(conn))
                  if selected and follower is not None and wanted is not None else None)
        got = replayed(conn, wanted, info) if cached is None else cached
    finally:
        conn.close()
    if now is not None:
        got = {agent: reducer.step(s, reducer.tick(now), info)
               if s.due is not None and s.due <= now else s
               for agent, s in got.items()}
    return got


def replayed(conn: sqlite3.Connection, agents: Optional[Iterable[str]] = None,
             info: Optional[reducer.Lookup] = None) -> Dict[str, reducer.AgentState]:
    """The states of `agents` (None: every one) from the events of the database `conn`, from its start: by their
    channel's index where they are FEW, else every event read, the rest passed over."""
    wanted = None if agents is None else set(agents)
    if wanted is not None and not wanted:
        return {}
    by_channel = wanted is not None and len(wanted) <= FEW
    memories: Dict[str, Memory] = {}
    after = 0
    while True:
        events = tail.events_after(conn, after, BATCH, sorted(wanted) if by_channel and wanted is not None else None)
        for e in events:
            agent = e.agent
            if agent and (wanted is None or agent in wanted):
                memory = memories.get(agent)
                if memory is None:
                    memory = memories[agent] = reducer.memory_of(None)
                reducer.remember(memory, e)
        if events:
            after = _last_row(events, after)
        if len(events) < BATCH:
            return {agent: reducer.worked_out(None, agent, memory, info) for agent, memory in memories.items()}


def by_agent(events: List[Event]) -> Dict[str, List[Event]]:
    """Events by their agent, each agent's in order; those of no agent left out."""
    out: Dict[str, List[Event]] = {}
    for e in events:
        if e.agent:
            out.setdefault(e.agent, []).append(e)
    return out


def _last_row(events: List[Event], before: int) -> int:
    """The row of the last of `events`, read from the log (each of a row): `before` for none."""
    row = events[-1].row
    return row if row is not None else before


def _shown(s: reducer.AgentState) -> Shown:
    """What a change of an agent's state is told by: what it says but its version, and whether it is listed."""
    shown = says(s)
    shown.pop("v", None)
    shown["listed"] = reducer.listed(s)
    return shown
