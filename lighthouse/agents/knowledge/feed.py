"""Knowing when the home changed, the moment it does: the agent layer's own change feed. What the page's streams and the
apps' subscriptions wait on is the platform's hub (lighthouse/platform/src/overview/hub.ts: since step 22.4c the only one
with streams), rung by this one's changes as AgentAPI's `rings` carries them (service/handlers/rings.py's RingsHub:
each change counted once all it does here is done).

    Hub        every change rung (`ring`): counted (`version`: what the state follower and `rings` are at), told to
               what the agent layer keeps of it (`on_change`: the actors kept between reads of the home, home.py's
               `Kept`; `on_llm`: the call log's cache) and to its listeners (`listen`: the state follower)
    LogFollower  the log service's `follow` (lighthouse/core/log/service.py), where the home runs one: each
               commit's new events, revived, withdrawn and counted rung on the hub as "events" and "counts" of
               the group their writer named, as the doorbell rang them before
    ContextFollower  the context side's feed (lighthouse/agents/context/feed.py), followed on the home's context server:
               what is written of the context side's database -- a read logged ("read"), its counts, a session
               claimed ("open"), the policy's builds, tasks and boundary checks -- and the context model's calls ("llm")
    Fallback   every FALLBACK_SECONDS, the time of the call log's folder: rung on a change;
               and every RECORD_SECONDS, each actor whose failed call would count as given up by now, with
               no word of it (`wake_at`), rung once then; and every PROCESS_SECONDS, each actor whose process the
               home last saw running (`watch_processes`), rung once it has ended -- an end nothing writes of

A message only says that something changed; a reader reads what from the database. So a lost message delays an update
and never makes one wrong. Standard library and lighthouse.core only."""

import os
import sqlite3
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple, cast

from lighthouse.agents.model.plain import is_object
from lighthouse.agents.knowledge.live_replies import LiveReplies
from lighthouse.agents.model.agent import GroupId

from lighthouse.core import home
from lighthouse.utils.processes import recorded

FALLBACK_SECONDS = 5.0
RECORD_SECONDS = 1.0
PROCESS_SECONDS = 2.0
HEARD_SECONDS = 2 * FALLBACK_SECONDS   # a group ag told of a change this lately: its files' change was told of
_WAKES: Dict[Tuple[str, str], float] = {}           # (group, channel) -> when to ring it
_RUNNING: Dict[Tuple[str, str], Tuple[Any, ...]] = {}         # (group, channel) -> its process seen running: (pid, started)
_RECORDS_LOCK = threading.Lock()


def group_key(group: Optional[GroupId]) -> str:
    """The gatherer's directory name, as ag names it (a message names the gatherer as ag was given it)."""
    return os.path.basename(home.group_dir(group or ""))


class Hub:
    def __init__(self):
        self.lock = threading.Lock()
        self.on_llm: Optional[Callable[[], None]] = None     # the call log changed (the server's cache)
        self.on_change: Optional[Callable[..., None]] = None   # an actor's data: (group, channel, what, row)
        self.live_replies = LiveReplies()
        self.version = 0                                     # the home's changes rung: one more each
        self.heard: Dict[str, float] = {}                    # group -> when ag last told of a change of it
        self.listeners: List[Any] = []                            # each told the group of every change (`listen`)

    def listen(self, fn: Callable[[Optional[str]], None]) -> None:
        """`fn(gatherer)` on every change rung (None: any gatherer): the state follower is woken so."""
        self.listeners.append(fn)

    def ring(self, group: Optional[GroupId], channel: Optional[str] = None, what: str = "",
             row: Optional[int] = None) -> None:
        """Something of `gatherer` changed (None: unknown, every group), for `channel` (None: unknown, every channel).
        `what` "llm": the call log, which the home does not show (not counted); "list": a change no actor need be read
        again for -- what the home shows besides its actors' data (sessions started here, what the reader hid or saved);
        "file": the group's files changed (the Fallback's) -- told of already, if ag told of a change of it lately,
        with the channel; else what ag wrote (lighthouse/agents/context/notify.py's, with its `row`), or "" (the
        platform's)."""
        if what == "llm" and self.on_llm:
            self.on_llm()
        g = group_key(group) if group else None
        now = time.time()
        if g and what not in ("", "file", "llm", "list"):
            self.heard[g] = now
        told = what == "file" and g is not None and now - self.heard.get(g, 0.0) < HEARD_SECONDS
        if what not in ("llm", "list") and not told and self.on_change:
            self.on_change(g, channel, what, row)            # before the count: a stream that reads it, reads this
        if what not in ("llm", "list"):
            for fn in self.listeners:
                fn(g)
        with self.lock:
            if what != "llm":
                self.version += 1


class LogFollower:
    """The log service's feed (module doc), rung on `hub` from a thread of its own until `close()`; each time it follows
    again (the service restarted), every group rung once: what was written meanwhile is read. `ok`: whether the
    home names a log service to follow (LIGHTHOUSE_LOG_SOCKET). What it was told, for the Fallback's check (`told`):
    `changes` (how many), `told_row` (the newest row of them), `breaks` (how many times its feed was lost)."""

    def __init__(self, hub: Hub, path: Optional[str] = None):
        from lighthouse.core.clients import log as log_client
        self.hub = hub
        self.path = path or log_client.socket_of()
        self.ok = bool(self.path)
        self.lost = False
        self.changes = self.told_row = self.breaks = 0
        self.feed = log_client.follow(self.path, self._change, self._lost) if self.path else None

    @property
    def following(self) -> bool:
        """Whether its feed follows the log service now."""
        return self.feed is not None and self.feed.following.is_set()

    def _change(self, c: Dict[str, Any]) -> None:
        if self.lost:
            self.lost = False
            self.hub.ring(None)                          # followed again: whatever was written meanwhile
        tag = _obj(c.get("tag"))
        group = tag.get("gatherer") if isinstance(tag.get("gatherer"), str) else None
        props = _obj(c.get("properties"))
        channel = props.get("channel") if isinstance(props.get("channel"), str) else None
        kind = c.get("kind")
        if kind in ("rows", "revived") and isinstance(c.get("row"), int):
            self.told_row = max(self.told_row, c["row"])
        self.changes += 1
        if kind in ("rows", "revived", "withdrawn"):
            self.hub.ring(group, channel, "events", c.get("row") if isinstance(c.get("row"), int) else None)
        elif kind == "counts":
            self.hub.ring(group, channel, "counts")

    def _lost(self, why: str) -> None:
        self.lost = True
        self.breaks += 1

    def close(self) -> None:
        if self.feed is not None:
            self.feed.close()


class ContextFollower:
    """The context side's feed (lighthouse/agents/context/feed.py), followed on the home's context service (its `follow`,
    lighthouse/agents/protocols/context.json): each change told rung on `hub`, from a thread of its own until `close()` --
    {"group", "what", "properties": {"channel"}, "row"}: a read logged, its counts, a session claimed ("open"), the
    policy's builds, tasks and boundary checks, a context source's events, the context model's calls ("llm"). While
    the service does not answer (it restarts; none on a test's home) it tries again every RETRY seconds; what is written
    meanwhile is read at the next change, or the fallback's check. What it was told, for the Fallback's check: `changes`
    (how many), `breaks` (how many times its feed ended)."""

    RETRY = 1.0

    def __init__(self, hub: Hub):
        self.hub = hub
        self.closed = False
        self.client: Optional[Any] = None
        self.changes = self.breaks = 0
        self.path = home.context_socket(home.lighthouse())
        threading.Thread(target=self._run, name="context-follower", daemon=True).start()

    @property
    def following(self) -> bool:
        """Whether it follows the context service now."""
        return self.client is not None

    def _run(self) -> None:
        from lighthouse.utils import rpc
        while not self.closed:
            try:
                self._follow()
            except (OSError, rpc.Error):
                pass
            if not self.closed:
                time.sleep(self.RETRY)

    def _follow(self) -> None:
        if not os.path.exists(self.path):
            return
        from lighthouse.agents.protocols import context_client
        client = context_client.connect(self.path, connect_wait=2.0, reconnect=False, name="context-follower")
        self.client = client
        try:
            if self.closed:
                return
            for said in client.follow():
                if self.closed:
                    return
                if not is_object(said):
                    continue
                props = _obj(said.get("properties"))
                if said.get("what") == "live_reply":
                    group, channel = said.get("group"), props.get("channel")
                    if isinstance(group, str) and isinstance(channel, str):
                        self.hub.live_replies.update(group_key(group), channel, props)
                    continue
                self.changes += 1
                self.hub.ring(said.get("group") if isinstance(said.get("group"), str) else None,
                              props.get("channel") if isinstance(props.get("channel"), str) else None,
                              str(said.get("what") or ""), said.get("row") if isinstance(said.get("row"), int) else None)
        finally:
            self.client = None
            self.breaks += 1
            self.hub.live_replies.reset()
            client.rpc.close()

    def close(self) -> None:
        self.closed = True
        client = self.client
        if client is not None:
            client.rpc.close()


def _stat(path: str):
    try:
        s = os.stat(path)
        return s.st_mtime_ns, s.st_size
    except OSError:
        return None


def _high_water(db: str) -> Optional[int]:
    """The newest row of the log `db` (0: none); None where it cannot be read now (not known: rung)."""
    try:
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=2)
    except sqlite3.Error:
        return None
    try:
        return conn.execute("SELECT max(row_id) FROM events").fetchone()[0] or 0
    except sqlite3.Error:
        return None
    finally:
        conn.close()


def wake_at(found: Dict[Tuple[str, str], float]) -> None:
    """The actors to ring at a time of their own, from now on in place of those before: {(group, channel): when}
    -- whose status changes then with nothing written (the reducer's `due`: a failed call given up, a turn gone
    stale)."""
    with _RECORDS_LOCK:
        _WAKES.clear()
        _WAKES.update(found)


def watch_processes(found: Dict[Tuple[str, str], Tuple[Any, ...]]) -> None:
    """The actors whose process the home saw running, from now on in place of those before: {(group, channel): (pid,
    started)} -- rung once it has ended (lighthouse/utils/processes/recorded.py's `alive` False), which nothing writes of."""
    with _RECORDS_LOCK:
        _RUNNING.clear()
        _RUNNING.update(found)


def files() -> Dict[Optional[str], Any]:
    """What the fallback compares: the call log's folder (a new file changes its time), and the home's two databases,
    each with its -wal: the log (log.db) and the context side's (agents/context.db), every group's since step 21 --
    the log service's feed tells of every event, the context side's of every other write, and this finds what neither
    told (the context server restarting, or none running: a write the context side's feed could not tell), within
    FALLBACK_SECONDS. A change of a database rings every group (hub.ring's None)."""
    seen: Dict[Optional[str], Any] = {None: _stat(home.llm_log_dir())}
    databases = [home.home_db(), home.context_db(home.HOME)]
    if home.copied(home.HOME):
        from lighthouse.core.db.copy import context_owner_folder
        pair = context_owner_folder(home.HOME) / "current"
        databases.extend(str(pair / name) for name in ("log.db", "context.db"))
    for db in databases:
        seen[db] = (_stat(db), _stat(db + "-wal"))
    return seen


class Fallback:
    """Every `seconds`, `files()` compared with the last: a database that changed rings every gatherer on `hub` --
    unless its own feed told of all of it (`told`): the log's (`log`, a LogFollower), followed with no break since the
    last check, told of a change in that time, and of every row the log now holds; the context side's (`context`, a
    ContextFollower) likewise, its rows not asked. So what neither feed told is still found, as before: a feed not
    followed (no service, one restarting, a follower not connected), lost or followed again since, a change with none
    told (a write made outside the service, one of no row), rows past those told (a writer outside the service, or
    told after the check: rung, as unknown). With no followers given, every change rings, as before (the tests')."""

    def __init__(self, hub: Hub, seconds: float = FALLBACK_SECONDS, log: Optional["LogFollower"] = None,
                 context: Optional["ContextFollower"] = None):
        self.hub, self.seconds = hub, seconds
        self.log, self.context = log, context
        self.stop = threading.Event()
        self.counted = self._counts()
        self.last = files()
        threading.Thread(target=self._run, name="ag-fallback", daemon=True).start()
        threading.Thread(target=self._records, name="ag-records", daemon=True).start()

    def _counts(self) -> Dict[str, Tuple[int, int]]:
        """What each feed had told by now: (its breaks, its changes)."""
        return {name: (f.breaks, f.changes) for name, f in (("log", self.log), ("context", self.context))
                if f is not None}

    def told(self, db: str, before: Dict[str, Tuple[int, int]], now: Dict[str, Tuple[int, int]]) -> bool:
        """Whether the change of the database `db` since the last check (`before`: the feeds' counts then; `now`:
        theirs as this check began) was all told by its own feed (the class doc)."""
        if db == home.home_db():
            f, name = self.log, "log"
        elif db == home.context_db(home.HOME):
            f, name = self.context, "context"
        else:
            return False
        if f is None or not f.following or name not in before or name not in now:
            return False
        (breaks, changes), (breaks_now, changes_now) = before[name], now[name]
        if breaks_now != breaks or changes_now == changes:
            return False
        if name != "log":
            return True
        newest = _high_water(db)
        return newest is not None and newest <= cast(LogFollower, f).told_row

    def check(self) -> None:
        counted = self._counts()                    # (before the files: a change told after them is rung, as unknown)
        now = files()
        for name in set(now) | set(self.last):
            if now.get(name) != self.last.get(name):
                if name is None:
                    self.hub.ring(None, None, "llm")
                elif not self.told(name, self.counted, counted):
                    self.hub.ring(None, what="file")          # (a database: which group's, it does not say)
        self.last, self.counted = now, counted

    def check_records(self) -> None:
        with _RECORDS_LOCK:
            due = [k for k, when in _WAKES.items() if when <= time.time()]
            for k in due:
                del _WAKES[k]
        for group, channel in due:
            self.hub.ring(group, channel)

    def check_processes(self) -> None:
        with _RECORDS_LOCK:
            running = list(_RUNNING.items())
        ended = [k for k, (pid, started) in running if cast(Any, recorded).alive(pid, started) is False]   # (untyped there)
        with _RECORDS_LOCK:
            for k in ended:
                _RUNNING.pop(k, None)
        for group, channel in ended:
            self.hub.ring(group, channel)

    def _records(self) -> None:
        asked = 0.0
        while not self.stop.wait(RECORD_SECONDS):
            try:
                self.check_records()
                if time.time() - asked >= PROCESS_SECONDS:
                    asked = time.time()
                    self.check_processes()
            except Exception:  # noqa: BLE001 - never stop watching
                pass

    def _run(self) -> None:
        while not self.stop.wait(self.seconds):
            try:
                self.check()
            except Exception:  # noqa: BLE001 - never stop watching
                pass

    def close(self) -> None:
        self.stop.set()


def _obj(value: Any) -> Dict[str, Any]:
    """`value` where it is a JSON object, else {} (log.py's `obj`: this module imports none of the store)."""
    return value if is_object(value) else {}
