"""The context sources asked before a model call (DESIGN.md "Steps 16-21", 3.6; the user's choice 3, 2026-11-30): in a
context server's worker, for every read that has a conversation, the group's sources (found.py's `on_in`) that run
(their host's record in run/: hosting.py) are asked at once, each over a connection kept open (`Link`), and waited for
together up to DEADLINE. One that answers in time has its events stored before the policy builds the context, and its
mark (marks.py) moved to that ask. One that does not is LATE: its answer, when it comes, is stored then -- for the next
call -- and until it answers in time again it is asked without waiting. One asked while an earlier ask of the same
conversation is still unanswered is not asked again: that answer is stored when it comes. An error is skipped (said in
the group's log), and never fails a call; its mark stays, so the next ask covers what this one would have. Each
answer's time from ask to answer is logged.

An answer's events are stored as a poller's were: only of the types the source declares (`outputs`) and the group
has, with the properties their types declare (the source's name as `poller` where the type has it and the event names
none), belonging to no conversation unless they name one; the same event twice is stored once (its id).

Late answers are stored by a thread of the Asker's own, started with the first late answer (a worker whose sources
answer in time, and a test's Asker, have none), which lasts until `close`.

    Asker(home, log)           one per worker process
    .ask(manager, group, properties, cwd)   -> how many events were stored before the call
    .close()                   the late answers' thread ended, once what it has is stored (a test's; a worker's Asker
                               lasts its process)"""

import json
import os
import queue
import socket
import sqlite3
import threading
import time
from typing import TYPE_CHECKING, Any, BinaryIO, Callable, Dict, List, Optional, Tuple

from lighthouse.agents.model.plain import as_list, as_object

if TYPE_CHECKING:
    from lighthouse.agents.context.manager import Manager

from . import found, marks

DEADLINE = 0.2              # seconds a call waits for its sources, together (the user's choice 3)
CONNECT_WAIT = 0.05         # seconds a connection to a source is waited for: a source not there costs no more
CONFIG_CHECK = 2.0          # seconds between looks at the sources' records and the groups' files
WAITING, LATE, TAKEN = "waiting", "late", "taken"


class Link:
    """One connection to a source (its socket and token: its host's record), requests side by side, each answered by
    id: `ask` sends, and calls `done(answer, seconds)` from its reader once the answer comes (or {"error"} once the
    connection ends)."""

    def __init__(self, path: str, token: str):
        self.path, self.token = path, token
        self.sock: Optional[socket.socket] = None
        self.lock = threading.Lock()
        self.waiting: Dict[int, Tuple[float, Callable[[Dict[str, Any], float], None]]] = {}
        self.n = 0

    def _open(self) -> None:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            s.settimeout(CONNECT_WAIT)
            s.connect(self.path)
            s.settimeout(1.0)
            s.sendall((json.dumps({"id": 0, "op": "hello", "role": "ask", "token": self.token,
                                   "protocol": "1.5"}) + "\n").encode())
            reader = s.makefile("rb")
            line = reader.readline()
            hello: Dict[str, Any] = json.loads(line) if line else {}
            if not hello.get("ok"):
                raise ConnectionError(hello.get("error") or "no answer to hello")
            s.settimeout(None)
        except BaseException:
            s.close()
            raise
        self.sock = s
        threading.Thread(target=self._read, args=(s, reader), name="source-link", daemon=True).start()

    def _read(self, s: socket.socket, reader: BinaryIO) -> None:
        while True:
            try:
                line = reader.readline()
            except (OSError, ValueError):
                line = b""
            if not line:
                break
            try:
                msg: Dict[str, Any] = json.loads(line)
            except ValueError:
                continue
            with self.lock:
                said: Any = msg.get("id")
                got = self.waiting.pop(said, None)
            if got is not None:
                got[1](msg, time.time() - got[0])
        with self.lock:
            if self.sock is s:
                self.sock = None
            left, self.waiting = self.waiting, {}
        try:
            s.close()
        except OSError:
            pass
        for asked, done in left.values():
            done({"error": "its connection ended"}, time.time() - asked)

    def ask(self, op: str, args: Dict[str, Any], done: Callable[[Dict[str, Any], float], None]) -> None:
        data = None
        with self.lock:
            if self.sock is None:
                self._open()
            sock = self.sock
            if sock is None:
                raise OSError("no connection to the source")
            self.n += 1
            rid = self.n
            data = (json.dumps({"id": rid, "op": op, **args}, ensure_ascii=False, default=str) + "\n").encode("utf-8")
            self.waiting[rid] = (time.time(), done)
            try:
                sock.sendall(data)
            except OSError:
                self.waiting.pop(rid, None)
                try:
                    sock.close()
                finally:
                    self.sock = None
                raise


class _Asked:
    """One ask under way (module doc)."""
    __slots__ = ("source", "group", "manager", "mark", "at", "start", "last", "kept", "event", "answer", "took",
                 "state", "since")

    def __init__(self, source: found.Source, group: str, manager: "Manager", mark: str, at: float, start: Optional[int],
                 last: Optional[int], kept: Optional[int], waited: bool):
        self.source, self.group, self.manager, self.mark = source, group, manager, mark
        self.at, self.start, self.last, self.kept = at, start, last, kept
        self.event = threading.Event()
        self.answer: Optional[Dict[str, Any]] = None
        self.took = 0.0
        self.state = WAITING if waited else LATE
        self.since: Optional[float] = None


class Asker:
    """A worker's asks of its groups' sources (module doc)."""

    def __init__(self, home: str, log: Callable[[str, str], None] = lambda group, line: None):
        self.home, self.log = home, log
        self.ag_home = home
        self.lock = threading.Lock()
        self.links: Dict[str, Link] = {}
        self.late: Dict[str, bool] = {}                  # a source that missed the deadline last time
        self.under_way: Dict[str, _Asked] = {}           # by mark: an ask whose answer has not come
        self.checked = 0.0
        self.records: Dict[str, Dict[str, Any]] = {}     # each running source's record (its host's)
        # (32.3d2) each source's copies on clients, by the agents each serves: {name: {agent: its record}}, off or not
        self.on_clients: Dict[str, Dict[str, Dict[str, Any]]] = {}
        self.sources: Dict[str, found.Source] = {}
        self.configs: Dict[str, Optional[found.GroupSettings]] = {}   # each group's settings, as the settings read them
        self.later: "queue.Queue[Optional[_Asked]]" = queue.Queue()   # late answers, stored in order by one thread
        self.storer: Optional[threading.Thread] = None   # that thread: started with the first late answer

    # -- what runs, and what a group has on

    def _look(self) -> None:
        now = time.time()
        if now - self.checked < CONFIG_CHECK:
            return
        self.checked = now
        from lighthouse.core import home as homes
        records: Dict[str, Dict[str, Any]] = {}
        on_clients: Dict[str, Dict[str, Dict[str, Any]]] = {}
        for path in homes.source_records(self.home):
            try:
                with open(path) as fh:
                    r = as_object(json.load(fh))
            except (OSError, ValueError):
                continue
            if r is None or not r.get("name") or not r.get("socket"):
                continue
            if r.get("machine"):                         # a copy on a client: its agents' (`_for`), off or not
                for agent in as_list(r.get("agents")) or []:
                    on_clients.setdefault(str(r["name"]), {})[str(agent)] = r
            elif not r.get("off"):
                records[r["name"]] = r
        self.records, self.on_clients = records, on_clients
        self.sources = found.runnable(self.home) if records else {}
        self.configs = {}

    def on_in(self, group: str) -> List[Tuple[found.Source, Dict[str, Any]]]:
        with self.lock:
            self._look()
            if not self.records:
                return []
            if group not in self.configs:
                self.configs[group] = found.group_config(group)
            names = found.on_in(self.configs[group], self.sources)
            return [(self.sources[n], self.records[n]) for n in names
                    if n in self.records and self.sources[n].before_call]

    def _link(self, record: Dict[str, Any]) -> Link:
        with self.lock:
            key = f"{record['name']}@{record.get('machine') or ''}"   # (a copy on a client its own: 32.3d2)
            link = self.links.get(key)
            if link is None or link.path != record["socket"] or link.token != record.get("token"):
                link = self.links[key] = Link(record["socket"], record.get("token") or "")
            return link

    def _for(self, name: str, agent: str, home: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """(32.3d2) The copy of source `name` a call of `agent` is asked of: its client's, where it runs on one -- None
        while that copy is off (never the home's instead: it looks at the home's files) -- else the home's."""
        with self.lock:
            there = self.on_clients.get(name, {}).get(agent)
        if there is None:
            return home
        return None if there.get("off") else there

    # -- asking

    def ask(self, manager: "Manager", group: str, properties: Optional[Dict[str, Any]], cwd: Optional[str]) -> int:
        on = self.on_in(group)
        if not on:
            return 0
        conn = manager._conn(group)  # pyright: ignore[reportPrivateUsage] - the manager's own connection to the group
        own = marks.store.own_properties(conn, properties)
        if not own:
            return 0                                     # a read of no conversation: no source is asked
        raw = None
        high = marks.store.high_water(conn)
        asked: List[_Asked] = []
        agent = str(own.get("channel") or "")
        for source, home_record in on:
            record = self._for(source.name, agent, home_record)
            if record is None:
                continue                                 # (its client's copy off: not asked, as a source off is not)
            mark = marks.name(source.name, own)
            with self.lock:
                if mark in self.under_way:
                    continue                             # its answer to an earlier ask is still to come
                waited = not self.late.get(source.name)
            kept = marks.get(conn, mark)
            since = kept.at if kept is not None else marks.pollers_mark(conn, own)
            call: Dict[str, Any] = {"group": group, "agent": str(own.get("channel") or ""), "conversation": own,
                    "cwd": os.path.abspath(cwd) if cwd else "", "since": since, "mark": mark}
            start: Optional[int] = None
            last: Optional[int] = None
            count: Optional[int] = None
            if source.texts:
                raw = raw or marks.Raw(conn, own)
                texts, reset, count = marks.told(conn, raw, kept, high, source.outputs)
                call.update(texts=texts, reset=reset or kept is None)
                start, last = raw.start, high
            a = _Asked(source, group, manager, mark, time.time(), start, last, count, waited)
            a.since = since
            call["asked"] = a.at
            with self.lock:
                self.under_way[mark] = a
            try:
                self._link(record).ask("before_call", {"call": call},
                                       lambda msg, took, a=a: self._answered(a, msg, took))
            except (OSError, ValueError, ConnectionError) as exc:
                with self.lock:
                    self.under_way.pop(mark, None)
                self.log(group, f"source {source.name}: not asked ({exc!r})")
                continue
            asked.append(a)
        end = time.time() + DEADLINE
        for a in asked:
            if a.state == WAITING:
                a.event.wait(max(0.0, end - time.time()))
        stored = 0
        for a in asked:
            with self.lock:
                if a.state != WAITING:
                    continue
                if a.answer is None:                     # not in time: stored when it comes, for the next call
                    a.state = LATE
                    self.late[a.source.name] = True
                    mine = False
                else:
                    a.state, mine = TAKEN, True
            if mine:
                stored += self._store(a)
            else:
                self.log(group, f"source {a.source.name}: late (no answer in {DEADLINE * 1000:.0f} ms): its "
                                   f"answer is stored when it comes, for the next call; asked without waiting until "
                                   f"it answers in time again")
        return stored

    def _answered(self, a: _Asked, msg: Dict[str, Any], took: float) -> None:
        """The link's reader's: an answer came. Taken by the call waiting for it, else stored by the late thread."""
        with self.lock:
            a.answer, a.took = msg, took
            if took <= DEADLINE and "error" not in msg:
                self.late.pop(a.source.name, None)
            late = a.state == LATE
            if late:
                a.state = TAKEN
        a.event.set()
        if late:
            with self.lock:
                if self.storer is None:
                    self.storer = threading.Thread(target=self._storing, name="source-late", daemon=True)
                    self.storer.start()
            self.later.put(a)

    def _storing(self) -> None:
        """The late answers stored, each as it comes, until `close`; this thread's connections closed as it ends."""
        from lighthouse.agents.context.store import connection
        try:
            while True:
                a = self.later.get()
                if a is None:
                    return
                try:
                    self._store(a)
                except Exception as exc:  # noqa: BLE001
                    self.log(a.group, f"source {a.source.name}: its late answer not stored ({exc!r})")
        finally:
            connection.release()

    def close(self, wait: float = 5.0) -> None:
        """The late answers' thread ended, once the answers it has are stored (module doc)."""
        with self.lock:
            storer, self.storer = self.storer, None
        if storer is not None:
            self.later.put(None)
            storer.join(wait)

    def _store(self, a: _Asked) -> int:
        """`a`'s answer stored, its mark moved; how many events were newly stored."""
        with self.lock:
            if self.under_way.get(a.mark) is a:
                del self.under_way[a.mark]
        msg: Dict[str, Any] = a.answer or {}
        ms = f"{a.took * 1000:.1f} ms"
        if "error" in msg or not msg.get("ok"):
            self.log(a.group, f"source {a.source.name}: {msg.get('error') or 'no answer'} after {ms}: skipped")
            return 0
        conn = a.manager._conn(a.group)  # pyright: ignore[reportPrivateUsage] - as `ask`'s
        if msg.get("reset"):                             # it knows nothing of what it was last told: told all of it
            marks.keep(conn, a.mark, a.since if a.since is not None else a.at, None, None, None)   # next, from the
            self.log(a.group, f"source {a.source.name}: asks to be told the whole conversation: next call")  # same since
            return 0
        listed: List[Any] = msg.get("events") or []
        events = [o for o in (as_object(e) for e in listed) if o is not None]
        stored = insert(a.manager, conn, a.group, a.source, events, self.log)
        marks.keep(conn, a.mark, a.at, a.start, a.last, a.kept)
        late = "" if a.took <= DEADLINE else ", late: for the next call"
        self.log(a.group, f"source {a.source.name}: answered in {ms}, {stored} stored{late}")
        return stored


def insert(manager: "Manager", conn: sqlite3.Connection, group: str, source: found.Source, events: List[Dict[str, Any]],
           log: Callable[[str, str], None]) -> int:
    """A source's events stored in the gatherer (module doc): how many were newly stored."""
    from lighthouse.agents.context.interface import Event
    from lighthouse.agents.context.store import operations as store
    from lighthouse.agents.context.feed import changed as notify
    types = {t.name: t for t in store.event_types(conn)}
    stored, last = 0, None
    for e in events:
        t = types.get(str(e.get("type") or ""))
        if t is None or t.id is None or t.name not in source.outputs:
            log(group, f"source {source.name}: an event of type {e.get('type')!r}, which "
                          + ("it does not declare" if t is not None else "the group does not have") + "; dropped")
            continue
        declared = {p.name for p in t.properties}
        given: Dict[str, Any] = e.get("properties") or {}
        props = {k: v for k, v in given.items() if v is not None}
        if "poller" in declared and "poller" not in props:
            props["poller"] = source.name
        undeclared = sorted(k for k in props if k not in declared)
        if undeclared:
            log(group, f"source {source.name}: an event with the properties {', '.join(undeclared)}, which its "
                          f"type does not declare; dropped")
            continue
        try:
            row = store.insert_events(conn, [Event(t.id, e.get("payload"), id=str(e.get("id") or ""),
                                                   properties=props, text=e.get("text"))], manager.tokenizer,
                                      tag={"gatherer": group})[0][0]
        except (TypeError, LookupError, ValueError, RuntimeError) as exc:     # (RuntimeError: the log service's)
            log(group, f"source {source.name}: event refused: {exc}")
            continue
        if row is not None:
            stored, last = stored + 1, row
    if last is not None and not manager.remote:
        notify(group, "events", None, last)
    return stored
