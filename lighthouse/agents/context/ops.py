"""The context service's operations (lighthouse/agents/protocols/context.json, its doc and each op's): one handler per op,
each on the group's manager, made for the request from the group's settings and dropped after -- every request is
stateless -- and the lanes they run in. What each request came to goes to the group's server.log
(agents/logs/groups/<group>/), once.

    Ops(factory, log, describe, sources)   the handlers (context_client.Handlers): `factory(group)` -> a new manager;
                                           `describe(group)` what `open` answers besides the group; `sources` what asks
                                           the group's context sources before a read with a conversation
    ContextLanes(ops, interface)           where each request runs (rpc's LanePolicy): today's lanes exactly -- per
                                           group and its identifying properties, the records lane beside a session's,
                                           the group-wide hold when a group's identifying properties change
    log_line(group, line)                  a line in the group's server.log

LANES. A request's lane is its group and its values of the group's identifying properties (those its types declare
`identifies`: the harness's session, its `channel`), as its `properties` give them -- found when the group is first
seen and after each answer (`basis`), through the answering thread's connection where one is open, else a look at the
file. A lane's requests are answered one at a time, in the order they came; different lanes run side by side, so a read
that waits for its build holds up only its own session. An `insert` with `lane` "records" runs in a lane of its own
beside its session's. A request that names none runs in its group's lane for none: no read waits on one of them that
its sender has not waited for itself. A group with no identifying property, or none known yet (no database), has one
lane; when its identifying properties change -- a new group's, once its database has its types -- the group's
requests after the change are held until those placed before it are answered (rpc's hold: its `basis`). The ops not
ordered (`hung_up`, `complete`, `follow`, `changed`, the reads of the read log) run at once, in no lane.

STOPPING A READ. A read (READS) waits for its build at most the policy's `sync_seconds`, and less once its harness has
given up on it: `hung_up` -- the hook's word that the harness hung up (Esc) -- stops the read running in the session's
lane now (rpc's `Server.running(lane)`), and so does its client hanging up on it or cancelling it (rpc's `stopped()`);
it answers with what it has.

After each request, on its thread: a transaction it left open committed -- it would hold the database's write lock
until this thread's next write, every other writer waiting on it -- and a request slow to begin or to run
(SLOW_SECONDS) said in the log with its times, so a lane held up, or a write lock waited on, shows.
"""

import functools
import json
import os
import re
import sqlite3
import time
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Hashable, Iterator, List, Optional, Sequence, Set, Tuple, cast
from urllib.request import pathname2url

from lighthouse.agents.context.interface import Event, EventType, Property
from lighthouse.agents.context.interface.event_types import CHAT_STORED, GROUP, SESSION_DISCARDED, USER_MESSAGE
from lighthouse.core.db.client import DbDown, kept_columns
from lighthouse.utils import rpc
from lighthouse.utils.rpc.server import UNKNOWN

from . import feed as change_feed
from . import sends
from . import history
from .store import connection, paths, schema
from .store.measurements import Measurements

#: An insert's `lane` naming events no read depends on: run beside its session's lane (`ContextLanes`).
RECORDS_LANE = "records"
#: A request that waited this long in its lane for those before it, or ran this long, is said in the log, with both
#: times (seconds): what holds a lane, or the database's write lock, shows there.
SLOW_SECONDS = 1.0
#: The requests that read for a harness's call -- and may wait for the policy's work in the background, until the
#: harness hangs up on it (`hung_up`).
READS = ("read", "rewrite", "compaction")
#: A call that brings no events: no context, the harness's own messages sent.
NO_EVENTS = {"context": None, "note": "no events; messages unchanged"}

Manager = Any                       # a group's manager (lighthouse/agents/context/manager.py's, or a test's)
Factory = Callable[[str], Manager]
Log = Callable[[str, str], None]


def log_line(group: str, line: str) -> None:
    """A line in the group's server.log (agents/logs/groups/<group>/), written whole: lanes log at once."""
    path = paths.server_log(group)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(f"{datetime.now(timezone.utc).isoformat(timespec='seconds')} {line}\n")
    except OSError:
        pass


class BadEvent(ValueError):
    """An event that is not `{"type": <non-empty name>, "payload", ...}`, or an event type that is not one."""


# -------------------------------------------------------------------------------------------- a request's fields


def _type(t: EventType) -> Dict[str, Any]:
    return {"id": t.id, "name": t.name,
            "properties": [{"name": p.name, "required": p.required, "identifies": p.identifies}
                           for p in t.properties]}


def type_of(t: Any) -> EventType:
    """The EventType a request's TYPE ({"name", "properties"?: [{"name", "required"?, "identifies"?}]}) is. BadEvent:
    it is not one."""
    said = str(t)[:120]
    given = cast(Dict[str, Any], t) if isinstance(t, dict) else {}
    if not isinstance(given.get("name"), str) or not given["name"]:
        raise BadEvent(f"not an event type: {said}")
    props: Any = given.get("properties") or []
    listed: List[Dict[str, Any]] = []
    for p in cast(List[Any], props) if isinstance(props, list) else [None]:
        if not isinstance(p, dict) or not isinstance(cast(Dict[str, Any], p).get("name"), str):
            raise BadEvent(f"event type {given['name']!r}: properties must be [{{name, required?, identifies?}}], "
                           f"not {str(cast(Any, props))[:120]}")
        listed.append(cast(Dict[str, Any], p))
    return EventType(given["name"], tuple(Property(p["name"], bool(p.get("required")), bool(p.get("identifies")))
                                          for p in listed))


def properties_of(props: Any) -> Dict[str, Any]:
    """A request's properties: {} for none. BadEvent: they are not an object."""
    if props is None:
        return {}
    if not isinstance(props, dict):
        raise BadEvent(f"properties must be an object, not {str(props)[:120]}")
    return cast(Dict[str, Any], props)


def limit_of(value: Any) -> Optional[int]:
    """A harness's stated limit: a positive int, else None (none stated)."""
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def preamble_of(value: Any) -> Optional[List[Dict[str, Any]]]:
    """A harness's stated preamble: the [{"name", "text"}] whose name and text are non-empty strings; None for none."""
    if not isinstance(value, list):
        return None
    out: List[Dict[str, Any]] = []
    for p in cast(List[Any], value):
        part = cast(Dict[str, Any], p) if isinstance(p, dict) else {}
        name, text = part.get("name"), part.get("text")
        if isinstance(name, str) and name and isinstance(text, str) and text:
            out.append({"name": name, "text": text})
    return out or None


def process_of(value: Any) -> Optional[Dict[str, Any]]:
    """A harness's process, as the hook server found it: {"pid": a positive int, "started": a non-empty string}; None
    if it is not one."""
    if not isinstance(value, dict):
        return None
    value = cast(Dict[str, Any], value)
    pid, started = value.get("pid"), value.get("started")
    if isinstance(pid, int) and not isinstance(pid, bool) and pid > 0 and isinstance(started, str) and started:
        return {"pid": pid, "started": started[:200]}
    return None


def types_of(value: Any) -> Optional[List[str]]:
    """Event type names, as a request lists them (`latest_types`): its strings; None if it is not a list of any."""
    names = [t for t in cast(List[Any], value) if isinstance(t, str) and t] if isinstance(value, list) else []
    return names or None


def run_of(value: Any) -> Optional[str]:
    """A harness's run, as its launcher named it: letters, digits, `.`, `_` and `-`; None if it is not one."""
    return value if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9._-]{1,64}", value) else None


def _size(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v >= 0


def counted_of(counts: Any, made: Any, preamble_counts: Any, left_out: Any) -> Optional[Tuple[Any, ...]]:
    """(events {id: tokens}, made {made_id: tokens}, preamble [(name, text, tokens)], left_out {read_id: tokens}) of a
    `counted` request, what is not a whole number of tokens left out; None if it holds none."""
    events = {k: v for k, v in cast(Dict[Any, Any], counts).items() if isinstance(k, str) and _size(v)} \
        if isinstance(counts, dict) else {}
    by_made: Dict[int, int] = {}
    for k, v in cast(Dict[Any, Any], made).items() if isinstance(made, dict) else ():
        if str(k).isdigit() and _size(v):
            by_made[int(k)] = v
    parts: List[Tuple[str, str, int]] = []
    for p in cast(List[Any], preamble_counts) if isinstance(preamble_counts, (list, tuple)) else ():
        part = cast(Dict[str, Any], p) if isinstance(p, dict) else {}
        name, text, tokens = part.get("name"), part.get("text"), part.get("tokens")
        if isinstance(name, str) and isinstance(text, str) and _size(tokens):
            parts.append((name, text, cast(int, tokens)))
    by_read: Dict[int, int] = {}
    for k, v in cast(Dict[Any, Any], left_out).items() if isinstance(left_out, dict) else ():
        if str(k).isdigit() and _size(v):
            by_read[int(k)] = v
    return (events, by_made, parts, by_read) if events or by_made or parts or by_read else None


def measured_of(value: Any) -> Optional[Dict[str, int]]:
    """{"read_id", "tokens"} from a `measured`, both positive ints; None if it is not one -- a size that is not given,
    or not one, is no size."""
    if not isinstance(value, dict):
        return None
    value = cast(Dict[str, Any], value)
    read_id, tokens = value.get("read_id"), value.get("tokens")
    ok = all(isinstance(v, int) and not isinstance(v, bool) and v > 0 for v in (read_id, tokens))
    return {"read_id": cast(int, read_id), "tokens": cast(int, tokens)} if ok else None


def tag(properties: Dict[str, Any]) -> str:
    """How the log shows a request's properties: `[v1/v2] `, or nothing."""
    values = [str(v) for v in properties.values() if v is not None]
    return f"[{'/'.join(values)}] " if values else ""


def _stopped() -> Optional[Callable[[], bool]]:
    """Whether the read being answered on this thread has been given up on (module doc, "Stopping a read")."""
    request = rpc.current()
    return request.stopped if request is not None else None


# -------------------------------------------------------------------------------------------- the handlers


def _settled(fn: Callable[..., Any]) -> Callable[..., Any]:
    """A handler, and after it, on its thread, what it left open committed and a slow request said (module doc)."""
    @functools.wraps(fn)
    def run(self: "Ops", **args: Any) -> Any:
        begun = time.monotonic()
        try:
            return fn(self, **args)
        finally:
            self.settled(fn.__name__, args, begun)
    return run


class Ops:
    """The context service's handlers (module doc): context_client.Handlers."""

    def __init__(self, factory: Factory, log: Log = lambda group, line: None,
                 describe: Callable[[str], Dict[str, Any]] = lambda group: {}, sources: Any = None):
        self.factory, self.log, self.describe = factory, log, describe
        self.measurements: Optional[Measurements] = None
        self.sources = sources              # the context sources' Asker (lighthouse/agents/context/sources/), or None
        self.grouped_seen: Set[Tuple[str, Tuple[Any, ...]]] = set()   # (group, its identifying values) known to have
        #                                                               a `group` record (`grouped`)
        self.server: Optional[rpc.Server] = None        # the server answering (`served`): for `hung_up`
        self.lanes: Optional["ContextLanes"] = None
        self.hub = change_feed.Hub()                    # the change feed's followers (`follow`, `changed`)

    def served(self, server: rpc.Server, lanes: "ContextLanes") -> None:
        self.server, self.lanes = server, lanes

    # ---- a group's manager

    def manager(self, group: str) -> Manager:
        """A manager for one request, made from the group's settings (`factory`, then `init`)."""
        created = not os.path.exists(paths.db_path(group))
        manager = self.factory(group)
        manager.init(group)
        if created:
            self.log(group, f"group {group} created ({manager.name})")
        return manager

    def identifying(self, group: Optional[str]) -> Optional[Tuple[str, ...]]:
        """The names of the group's identifying properties (`schema.identifying_names`) as its database has them:
        through this thread's connection to it, if one is open, else a look at the file, read only. None when it has
        no database yet. sqlite3.Error: the file cannot be read."""
        if not group:
            return None
        conn = connection.opened(group)
        if conn is not None:
            return tuple(schema.identifying_names(conn))
        path = paths.log_db()
        from .store import owner
        if owner.active_log(paths.home()):
            path = str(owner.seed(paths.home()) / "log.db")
        if not os.path.exists(path):
            return None
        conn = sqlite3.connect(f"file:{pathname2url(path)}?mode=ro", uri=True, timeout=8)
        try:
            return tuple(schema.identifying_names(conn))
        finally:
            conn.close()

    def with_sources(self, manager: Manager, cwd: Optional[str]) -> Manager:
        """The manager, with the context sources to ask before its read, and the call's folder they are told."""
        manager.sources, manager.cwd = self.sources, cwd
        return manager

    @staticmethod
    def events_of(manager: Manager, group: str, events: Sequence[Any], properties: Dict[str, Any]) -> List[Event]:
        """The Events `events` are, their types named, each with `properties` -- and with the properties it carries of
        its own (its `properties`; the request's win): a name the group does not have is added, declaring each of
        `properties` as optional; a property an event carries that its type does not declare is declared on it, as
        optional (what a harness's rules read of each event: its kind, the user's words, ...)."""
        types: Dict[str, EventType] = {t.name: t for t in manager.event_types(group)}
        out: List[Event] = []
        for e in events:
            if not isinstance(e, dict) or not isinstance(cast(Dict[str, Any], e).get("type"), str) or not e["type"] \
                    or "payload" not in e:
                raise BadEvent(f"not an event: {str(cast(Any, e))[:120]}")
            e = cast(Dict[str, Any], e)
            name: str = e["type"]
            own: Any = e.get("properties") if isinstance(e.get("properties"), dict) else {}
            own = {k: v for k, v in cast(Dict[Any, Any], own).items()
                   if isinstance(k, str) and k not in properties and v is not None}
            if name not in types:
                types[name] = EventType(name, tuple(Property(p) for p in (*properties, *own)))
                types[name] = EventType(name, types[name].properties, id=manager.add_event_type(group, types[name]))
            missing = [k for k in own if k not in {p.name for p in types[name].properties}]
            if missing:
                more = EventType(name, types[name].properties + tuple(Property(k) for k in missing))
                manager.add_event_type(group, more)
                types[name] = EventType(name, more.properties, id=types[name].id)
            tokens, text = e.get("tokens"), e.get("text")
            out.append(Event(cast(int, types[name].id), e["payload"], id=e.get("id") or None,
                             tokens=tokens if isinstance(tokens, int) else None, properties={**own, **properties},
                             text=text if isinstance(text, str) else None))
        return out

    def stored(self, group: str, properties: Dict[str, Any], events: Sequence[Any],
               manager: Optional[Manager] = None) -> Dict[str, Any]:
        """The events stored: each one's row (None: stored already), the one to respond to (`last`), and the rows of
        those the harness had taken back and sends again (`kept`), in reads again. A user's message stored, or stored
        again, linked to the send it came of (`link_sends`)."""
        made: Manager = manager if manager is not None else self.manager(group)
        if not any(isinstance(e, dict) and cast(Dict[str, Any], e).get("type") == GROUP for e in events):
            self.grouped(made, group, properties)             # one it is given: its first, if it has none (an actor
        stored = self.events_of(made, group, events, properties)      # started on its own: the platform's)
        rows, kept = made.insert_events(group, stored) if hasattr(made, "insert_events") else \
            self._one_by_one(made, group, stored)               # (in one request: the log service's)
        self.link_sends(made, group, properties, events, rows, kept)
        last = rows[-1] if rows else None
        if stored and last is None and stored[-1].id:           # the last one was already stored
            last = made.locate(group, stored[-1].id, properties=properties)
        return {"rows": rows, "last": last, "kept": kept}

    def link_sends(self, manager: Manager, group: str, properties: Dict[str, Any], events: Sequence[Any],
                   rows: Sequence[Optional[int]], kept: Sequence[int]) -> None:
        """Each user's message a call stored (`events` and their `rows`), or stored again (`kept`), linked to the send
        it came of, a `chat_stored` record put in beside it (sends.py) -- looked for only where the call stored one.
        Never raises: a message not linked is matched by its words, as before links were."""
        if not kept and not any(r is not None and isinstance(e, dict) and cast(Dict[str, Any], e).get("type") ==
                                USER_MESSAGE for e, r in zip(events, rows)):
            return
        try:
            own = {name: properties.get(name) for name in self.identifying(group) or ()}   # whose conversation
            if not own or any(v is None for v in own.values()):
                return
            conn = connection.connection(group)
            got = sends.links(conn, own, sends.stored_messages(conn, events, rows, kept))
            if got:
                made = self.events_of(manager, group, [{"type": CHAT_STORED, "id": f"{CHAT_STORED}:{x['cid']}:{x['row']}",
                                                        "payload": x} for x in got], properties)
                if hasattr(manager, "insert_events"):
                    manager.insert_events(group, made)
                else:
                    self._one_by_one(manager, group, made)
        except Exception as exc:  # noqa: BLE001 - a link never blocks the model call
            self.log(group, tag(properties) + f"messages not linked to their sends: {exc!r}")

    @staticmethod
    def _one_by_one(manager: Manager, group: str, events: List[Event]) -> Tuple[List[Optional[int]], List[int]]:
        """A manager with no `insert_events` (a test's): each event inserted alone."""
        kept: List[int] = []
        return [manager.insert_kept(group, e, kept) for e in events], kept

    def grouped(self, manager: Manager, group: str, properties: Dict[str, Any]) -> None:
        """Before a conversation's first event: a `group` record in the log -- {group: the group its request names, the
        one it was started under} -- so that every conversation there is in a group, none by default. Never over a
        record it has (the platform's, moving it); once per process for each conversation (its values of the group's
        identifying properties)."""
        names = self.identifying(group) or ()
        values = tuple(properties.get(n) for n in names)
        if not names or any(v is None for v in values) or (group, values) in self.grouped_seen:
            return
        own = dict(zip(names, values))
        if not manager.latest(group, own, 1, types=[GROUP]):
            # its id names the conversation: a read returns an id once, where it was first stored, whatever its channel
            first = f"{GROUP}:{':'.join(str(v) for v in values)}:first"
            for e in self.events_of(manager, group, [{"type": GROUP, "id": first, "payload": {"group": group}}], own):
                manager.insert(group, e)
        self.grouped_seen.add((group, values))

    def _read(self, group: str, properties: Dict[str, Any], cwd: Optional[str], row: int,
              manager: Optional[Manager] = None, limit: Optional[int] = None,
              preamble: Optional[List[Dict[str, Any]]] = None, process: Optional[Dict[str, Any]] = None,
              run: Optional[str] = None, stopped: Optional[Callable[[], bool]] = None) -> Dict[str, Any]:
        made: Manager = self.with_sources(manager if manager is not None else self.manager(group), cwd)
        more = {"stopped": stopped} if stopped is not None else {}
        with kept_columns(connection.connection(group)):           # (the log's columns asked once a read, not ~35 times: step 38.4)
            context, read_id, sizes = made.read_logged(group, row, properties=properties, limit=limit,
                                                          preamble=preamble, process=process, run=run, **more)
        return {"context": context, "read_id": read_id, **sizes}

    def _rewrite(self, group: str, properties: Dict[str, Any], cwd: Optional[str], events: Sequence[Any],
                 measured: Optional[Dict[str, int]] = None, limit: Optional[int] = None,
                 preamble: Optional[List[Dict[str, Any]]] = None, read_only: bool = False, compacted: bool = False,
                 process: Optional[Dict[str, Any]] = None, run: Optional[str] = None,
                 stopped: Optional[Callable[[], bool]] = None,
                 latest_types: Optional[List[str]] = None) -> Dict[str, Any]:
        """Insert `events`, then read in response to the last. `measured`, {"read_id", "tokens"}, is the provider's
        count of an earlier read's context, recorded first, so this read sees it. With `read_only`, the context only
        (`Manager.context_only`): nothing else of the group's state changes, and there is no read_id. With `compacted`
        (read only too), the harness compacted its history: the policy builds first, and waits for it
        (`Manager.compacted`). `stopped`: whether the harness has given up on the call -- a read or a compaction
        waiting for a build stops waiting then (`Read.stopped`). With no events and `latest_types`, the read responds
        to the conversation's newest stored event of those types (a call that only restates what is stored). Never
        raises: a failure anywhere answers a null context."""
        prefix = tag(properties)
        if measured is not None:
            try:
                self._measure(group, measured["read_id"], measured["tokens"])
            except Exception as exc:  # noqa: BLE001 - a lost count never blocks the call
                self.log(group, prefix + f"could not record the measured size: {exc!r}")
        try:
            manager = self.manager(group)
            inserted = self.stored(group, properties, events, manager)
            last = inserted["last"]
            carried = None
            if last is None and not events and latest_types and not compacted:
                last = carried = manager.latest_row(group, properties, latest_types)
        except Exception as exc:  # noqa: BLE001 - never block the model call
            note = f"insert failed: {exc!r}; messages unchanged"
            self.log(group, prefix + note)
            from .store import log_writes
            if isinstance(exc, (log_writes.LogDown, DbDown)):   # the log service down (the database service with it,
                #                                                 in its process): nothing built, said as an error
                return {"error": f"the log service is down: {exc}", "context": None, "note": note}
            return {"context": None, "note": note}
        if last is None:
            note = f"{len(events)} events in, no event to respond to; messages unchanged"
            self.log(group, prefix + note)
            return {"context": None, "note": note}
        built = ""
        if compacted:
            try:
                built = manager.compacted(group, last, properties=properties, limit=limit, preamble=preamble,
                                          **({"stopped": stopped} if stopped is not None else {}))
            except Exception as exc:  # noqa: BLE001 - a failed build never blocks the call
                built = f"failed: {exc!r}"
        try:
            if read_only:
                context, sizes = manager.context_only(group, last, properties=properties, limit=limit,
                                                      preamble=preamble)
                answer: Dict[str, Any] = {"context": context, "read_id": None, **sizes}
            else:
                answer = self._read(group, properties, cwd, last, manager, limit, preamble, process, run, stopped)
        except Exception as exc:  # noqa: BLE001
            note = f"read failed: {exc!r}; messages unchanged"
            self.log(group, prefix + note)
            return {"context": None, "note": note}
        context: List[Dict[str, Any]] = answer["context"]
        ags = sum(1 for e in context if e.get("type") == "ag")
        note = (f"no events in, the conversation's last (event {last})" if carried is not None else
                f"{len(events)} events in (event {last})") + f", {len(context)} out ({ags} ag)" \
            + (" read only" if read_only else "") \
            + (f", compaction build: {built or 'none'}" if compacted else "")
        self.log(group, prefix + note)
        try:
            uncounted = manager.uncounted(group, properties, [cast(Dict[str, Any], e).get("id") for e in events
                                                              if isinstance(e, dict)])
        except Exception as exc:  # noqa: BLE001 - a harness that does not know counts them again
            self.log(group, prefix + f"could not tell which events are counted: {exc!r}")
            uncounted = None
        rows: List[Optional[int]] = inserted["rows"]
        return {"context": context, "note": note, "read_id": answer["read_id"], "uncounted": uncounted,
                "inserted": [r for r in rows if r is not None] + inserted["kept"],
                **{k: answer.get(k) for k in ("tokens", "budget", "sent_tokens", "basis")}}

    # ---- the ops (context.json's): a model call's

    @_settled
    def rewrite(self, group: str, events: Optional[Sequence[Any]] = None, properties: Optional[Dict[str, Any]] = None,
                cwd: Optional[str] = None, measured: Any = None, limit: Any = None, preamble: Any = None,
                process: Any = None, run: Any = None, latest_types: Any = None) -> Dict[str, Any]:
        if events is None:
            return dict(NO_EVENTS)
        return self._rewrite(group, properties_of(properties), cwd, events, measured_of(measured), limit_of(limit),
                             preamble_of(preamble), process=process_of(process), run=run_of(run), stopped=_stopped(),
                             latest_types=types_of(latest_types))

    @_settled
    def context(self, group: str, events: Optional[Sequence[Any]] = None, properties: Optional[Dict[str, Any]] = None,
                cwd: Optional[str] = None, limit: Any = None, preamble: Any = None,
                latest_types: Any = None) -> Dict[str, Any]:
        if events is None:
            return dict(NO_EVENTS)
        return self._rewrite(group, properties_of(properties), cwd, events, None, limit_of(limit),
                             preamble_of(preamble), read_only=True, latest_types=types_of(latest_types))

    @_settled
    def compaction(self, group: str, events: Optional[Sequence[Any]] = None,
                   properties: Optional[Dict[str, Any]] = None, cwd: Optional[str] = None, limit: Any = None,
                   preamble: Any = None, latest_types: Any = None) -> Dict[str, Any]:
        if events is None:
            return dict(NO_EVENTS)
        return self._rewrite(group, properties_of(properties), cwd, events, None, limit_of(limit),
                             preamble_of(preamble), read_only=True, compacted=True, stopped=_stopped(),
                             latest_types=types_of(latest_types))

    @_settled
    def read(self, group: str, row: int, properties: Optional[Dict[str, Any]] = None, cwd: Optional[str] = None,
             limit: Any = None, process: Any = None, run: Any = None) -> Dict[str, Any]:
        return self._read(group, properties_of(properties), cwd, row, limit=limit_of(limit),
                          process=process_of(process), run=run_of(run), stopped=_stopped())

    def _measure(self, group: str, read_id: int, tokens: int) -> bool:
        from .store import owner
        if owner.owns_read(paths.home(), read_id):
            return self.manager(group).record_real_tokens(group, read_id, tokens)
        queue = self.measurements
        if queue is not None and queue.enabled() and queue.record(group, read_id, tokens):
            return True
        return self.manager(group).record_real_tokens(group, read_id, tokens)

    @_settled
    def measured(self, group: str, read_id: int, tokens: int) -> Dict[str, Any]:
        """The provider's count of the context read `read_id` returned, recorded."""
        got = measured_of({"read_id": read_id, "tokens": tokens})
        if got is None:
            raise rpc.Invalid("no read_id and tokens")
        return {"recorded": self._measure(group, got["read_id"], got["tokens"])}

    @_settled
    def withdraw(self, group: str, rows: Sequence[int], properties: Optional[Dict[str, Any]] = None,
                 read_id: Optional[int] = None) -> Dict[str, Any]:
        """The events of `rows` withdrawn: the harness took them back (`Manager.withdraw`)."""
        props = properties_of(properties)
        n = self.manager(group).withdraw(group, props, list(rows), read_id)
        if n:
            self.log(group, tag(props) + f"{n} events withdrawn: the harness took them back"
                     + (f" (read {read_id})" if read_id is not None else ""))
        return {"withdrawn": n}

    @_settled
    def counted(self, group: str, properties: Optional[Dict[str, Any]] = None, counts: Any = None, made: Any = None,
                preamble_counts: Any = None, left_out: Any = None) -> Dict[str, Any]:
        """Sizes the model's provider counted after the fact, recorded in place of the tokenizer's."""
        sizes = counted_of(counts, made, preamble_counts, left_out)
        if sizes is None:
            raise rpc.Invalid("no counts")
        return self.manager(group).record_counts(group, properties_of(properties), *sizes)

    @_settled
    def insert(self, group: str, events: Sequence[Any], properties: Optional[Dict[str, Any]] = None,
               lane: Optional[str] = None) -> Dict[str, Any]:
        return self.stored(group, properties_of(properties), events)

    @_settled
    def insert_expected(self, group: str, event: Any, expect: Any, properties: Optional[Dict[str, Any]] = None,
                        lane: Optional[str] = None) -> Dict[str, Any]:
        return self.expected(group, properties_of(properties), event, expect)

    def expected(self, group: str, properties: Dict[str, Any], event: Any, expect: Any) -> Dict[str, Any]:
        """`insert_expected` (context.json): one event stored only while what its caller checked still holds here --
        read when the request runs (after its lane's wait), and again in the transaction that stores it -- refused,
        nothing written, where it does not, and where this history cannot check it (no owner's: the home's data no
        copy here; or its conversations not told apart yet). What is checked: the conversation is one -- the
        request's identifying properties, the event's own and the one expected; this copy's history and membership
        (owner.py's `expect`); and the group the conversation is in (its latest `group` record's; with none, the
        group asked). All that `stored` does for one event is done in that one transaction -- its conversation's
        first `group` record (`grouped`), the event, or, stored already, its rows kept again -- so a refusal leaves
        none of it, and one sent again is refused too where it no longer holds. (An event type the group had none of
        the name of is declared before it: a name, no event.)"""
        from .store import events as stored_events, owner, owner_scope
        event_store: Any = stored_events
        if not isinstance(expect, dict) or (event is not None and not isinstance(event, dict)):
            raise rpc.Invalid("an expected insert takes one event, and what it expects")
        want = cast(Dict[str, Any], expect)
        receipt = want.get("discard")
        sealing = event is None
        cancelling = want.get("cancel_discard") is True
        if cancelling and not sealing:
            raise rpc.Invalid("a discard barrier can only be lifted without an event")
        given = cast(Dict[str, Any], event) if event is not None else {}
        if receipt is not None and (not isinstance(receipt, str) or not receipt.startswith(f"{SESSION_DISCARDED}:")):
            raise rpc.Invalid("the discard's receipt id is invalid")
        if sealing and (not receipt or want.get("group") is None):
            raise rpc.Invalid("a discard barrier needs a receipt id and the session's current group")
        if receipt is not None and not sealing and (given.get("type") != SESSION_DISCARDED or
                                                    given.get("id") != receipt):
            raise rpc.Invalid("a discard receipt is only for its own session_discarded record")
        its: Any = given.get("properties") if isinstance(given.get("properties"), dict) else {}
        try:
            made: Any = self.manager(group)
            conn = connection.connection(group)     # this thread's, now: which history it is, its membership applied
        except owner_scope.MembershipChanging as exc:
            raise rpc.Refused(f"this history cannot open its checked connection yet: {exc}",
                              {"before_expected_insert": True}) from None
        except sqlite3.OperationalError as exc:
            raise rpc.Refused(f"this history cannot open its checked connection yet: {exc}") from None
        if not isinstance(conn, owner.Connection):
            raise rpc.Refused("this history checks no expected insert: the home's data is no copy here",
                              {"expectation": "owner"})
        names = self.identifying(group) or ()
        own = {n: properties.get(n) for n in names}
        if not names or any(v is None for v in own.values()):
            raise rpc.Refused("this history cannot tell which conversation an expected insert is of",
                              {"expectation": "conversation"})
        if want.get("conversation") != own or any(cast(Dict[str, Any], its).get(n, own[n]) != own[n] for n in names):
            raise rpc.Invalid("an expected insert is of one conversation: its event's, its request's and the one "
                              "expected")

        channel = own.get("channel")
        if not isinstance(channel, str):
            raise rpc.Invalid("an expected insert needs a channel")

        def held() -> List[Any]:
            """What it expects, read now -> the conversation's latest `group` record ([]: none)."""
            owner.expect(conn, want, list(own.values()))
            barrier = owner.discard_barrier(conn, channel)
            if barrier != receipt and (barrier is not None or not sealing):
                raise rpc.Refused("this history has a discard barrier for the channel",
                                  {"expectation": "discard"})
            last: List[Any] = event_store.latest(conn, own, 1, types=[GROUP])
            said: Any = last[-1][1] if last else None
            now: Any = cast(Dict[str, Any], said).get("group") if isinstance(said, dict) else group
            if want.get("group") is not None and now != want["group"]:
                raise rpc.Refused(f"what this insert expects no longer holds here: its conversation is in the group "
                                  f"{now} now", {"expectation": "group"})
            return last
        try:
            held()                                  # before anything is declared or written
        except rpc.Refused as exc:
            if exc.details.get("expectation") != "listed":
                raise
            # Whether the copy lists the conversation is the server's word, which reaches this machine's copy of
            # the log first and this history's own note of it only at its next sync (store/owner.py's pull, a
            # second apart): a caller that read the copy is ahead of this history for that long -- every new
            # session's first record was refused in it. So the note is brought up to the copy now (the sync's own
            # step: owner_scope.py's `check`), and what is expected asked once more. Where they still differ -- the
            # copies mid-change, or the caller the one behind -- nothing is written, and the caller is told it may
            # read again and ask again (`before_expected_insert`): what it expects is checked afresh each time,
            # here and in the transaction that stores.
            try:
                owner_scope.check(paths.home(), refresh=True)
                held()
            except rpc.Refused as again:
                if again.details.get("expectation") != "listed":
                    raise
                raise rpc.Refused(again.message, {**again.details, "before_expected_insert": True}) from None
            except owner_scope.MembershipChanging as lag:     # (the copies not settled on one membership yet, or
                #                                                not there to read: its two known passing states --
                #                                                any other database fault is raised as it is)
                raise rpc.Refused(f"this history's membership is being brought up to its copy's: {lag}",
                                  {"expectation": "listed", "before_expected_insert": True}) from None
        if sealing:
            with conn:
                if not conn.in_transaction:
                    conn.execute("BEGIN IMMEDIATE")
                held()
                if cancelling:
                    owner.clear_discard(conn, channel, cast(str, receipt))
                else:
                    owner.seal_discard(conn, channel, cast(str, receipt))
            return {"rows": []}
        first = self.events_of(made, group, [{"type": GROUP, "id": f"{GROUP}:{':'.join(str(v) for v in own.values())}"
                                                                  f":first", "payload": {"group": group}}],
                               own)[0] if given.get("type") != GROUP else None   # (as `stored`: none made up
        #                                                                          beside a `group` record given)
        stored = self.events_of(made, group, [given], properties)[0]
        spec = made._spec(group, stored.type_id)
        event_store.check(stored)
        values = event_store.property_values(stored, spec)
        kept: List[int] = []
        row: Optional[int] = None
        told: List[Tuple[Any, Optional[int]]] = []
        with conn:
            if not conn.in_transaction:
                conn.execute("BEGIN IMMEDIATE")
            if not held() and first is not None:    # under the write lock: what is checked is what is written to
                first_spec = made._spec(group, first.type_id)
                at = event_store.row_of(first, event_store.property_values(first, first_spec), made.tokenizer)
                told.append((first.properties, event_store._insert_local(conn, first_spec, first, at)))
            if stored.id and event_store.stored(conn, spec, values, stored.id):
                kept = event_store.sent_again(conn, spec, values, stored.id)
                told += [(stored.properties, None)] if kept else []
            else:
                row = event_store._insert_local(conn, spec, stored,
                                                event_store.row_of(stored, values, made.tokenizer))
                told.append((stored.properties, row))
        self.grouped_seen.add((group, tuple(own.values())))
        for props, at_row in told:
            change_feed.changed(group, "events", props, at_row)
        last = row if row is not None else made.locate(group, stored.id, properties=properties) if stored.id else None
        return {"rows": [row], "last": last, "kept": kept}

    @_settled
    def locate(self, group: str, event_id: str, properties: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        return {"row": self.manager(group).locate(group, event_id, properties=properties_of(properties))}

    @_settled
    def latest(self, group: str, n: int, properties: Optional[Dict[str, Any]] = None, types: Any = None,
               counted: Any = None) -> Dict[str, Any]:
        if n < 0:
            raise rpc.Invalid("no n")
        named, counting = ([t for t in cast(List[Any], v) if isinstance(t, str)] if isinstance(v, list) else None
                           for v in (types, counted))
        if counting is not None and not counting:      # n events of no type: the channel's whole history read
            raise rpc.Invalid("`counted` names no event type: `n` would count none, and every event since the first "
                              "be read -- name the types `n` counts, or leave `counted` out to count every one")
        manager = self.factory(group)        # read only, and on every model call: no `init`
        return {"events": [{"id": i, "payload": p} for i, p in manager.latest(group, properties_of(properties), n,
                                                                              named, counting)]}

    @_settled
    def init(self, group: str, event_types: Optional[Sequence[Any]] = None) -> Dict[str, Any]:
        manager = self.manager(group)
        for t in event_types or ():
            manager.add_event_type(group, type_of(t))
        return {"event_types": [_type(t) for t in manager.event_types(group)]}

    @_settled
    def event_types(self, group: str) -> Dict[str, Any]:
        return {"event_types": [_type(t) for t in self.manager(group).event_types(group)]}

    @_settled
    def add_event_type(self, group: str, name: str, properties: Optional[Sequence[Any]] = None) -> Dict[str, Any]:
        if not name:
            raise rpc.Invalid("no name")
        return {"type_id": self.manager(group).add_event_type(group, type_of({"name": name,
                                                                                "properties": properties}))}

    @_settled
    def open(self, group: str, properties: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        self.manager(group)
        return dict({"group": group, "properties": properties_of(properties)},
                    **self.describe(group))

    @_settled
    def build(self, group: str, properties: Optional[Dict[str, Any]] = None, min_messages: Any = None
              ) -> Dict[str, Any]:
        if not os.path.exists(paths.db_path(group)):
            raise rpc.NotFound(f"no database for gatherer {group}")
        return self.manager(group).requested(group, properties=properties_of(properties),
                                             min_messages=min_messages if isinstance(min_messages, int) else 0)

    @_settled
    def gap(self, group: str, properties: Optional[Dict[str, Any]] = None, at: Any = None, process: Any = None,
            run: Any = None, lost: Any = None) -> Dict[str, Any]:
        if not os.path.exists(paths.db_path(group)):
            raise rpc.NotFound(f"no database for gatherer {group}")
        props = properties_of(properties)
        read_id = self.manager(group).record_gap(group, props, at=at if isinstance(at, str) else None,
                                                 process=process_of(process), run=run_of(run))
        self.log(group, f"{tag(props)}a read cut off ({lost or 'read'}): the harness's own messages sent; logged as "
                        f"read {read_id}")
        return {"read_id": read_id}

    def complete(self, group: str, prompt: str, system: str = "", purpose: str = "complete", effort: str = "",
                 seconds: float = 900, properties: Optional[Dict[str, Any]] = None,
                 job: Optional[str] = None) -> Dict[str, Any]:
        """The context model asked once, as a job of the service's own (jobs.py's `complete`), waited for -- stopped
        when its client hangs up or cancels: its answer."""
        from . import jobs
        props = properties_of(properties)
        got = jobs.complete(group, prompt, system=system, purpose=purpose, effort=effort, timeout=seconds,
                            properties=props, job=job, stopped=_stopped())
        self.log(group, f"{tag(props)}complete ({purpose}): " + (f"failed: {got['error']}"[:300] if got["error"] else
                                                                 f"answered, {len(got['text'])} characters"))
        return dict(got)

    def hung_up(self, group: str, properties: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """The read running in the session's lane told that its harness hung up on its call: whether one runs there.
        One queued behind it is not: the harness says it again while it waits."""
        server, lanes = self.server, self.lanes
        if server is None or lanes is None:
            return {"stopped": False}
        lane = lanes.lane_of(group, "hung_up", properties_of(properties), None, server.lanes.found.get(group))
        running = server.running(lane)
        if running is None or running.op not in READS:
            return {"stopped": False}
        running.stop("hung up")
        return {"stopped": True}

    # ---- the change feed (feed.py)

    def follow(self, hub: str = "home") -> Iterator[Dict[str, Any]]:
        server = self.server
        return self.hub.follow(lambda: server is not None and server.stopping)

    def changed(self, what: str, group: Optional[str] = None, properties: Optional[Dict[str, Any]] = None,
                row: Optional[int] = None, at: Optional[float] = None, v: int = 1, hub: str = "home") -> None:
        said: Dict[str, Any] = {"v": v, "group": group, "what": what, "properties": dict(properties or {}),
                                "at": at if at is not None else time.time()}
        if row is not None:
            said["row"] = row
        self.hub.tell(said)

    # ---- the read log, as the view reads it (history.py)

    def tasks(self, group: str, agent: Optional[str] = None, agents: Optional[Sequence[str]] = None
              ) -> Dict[str, Any]:
        return history.tasks(group, agent, list(agents) if agents is not None else None)

    def reads(self, group: str, agent: str) -> Dict[str, Any]:
        return history.reads(group, agent)

    def read_items(self, group: str, read_id: int) -> Dict[str, Any]:
        return history.read_items(group, read_id)

    # ---- after each request

    def settled(self, op: str, args: Dict[str, Any], begun: float) -> None:
        """After a request is answered, on its thread (module doc): a transaction it left open committed, and a request
        slow to begin or to run said in the log."""
        request = rpc.current()
        waited = begun - request.read if request is not None else 0.0
        ran = time.monotonic() - begun
        left = connection.left_open()
        for conn in left:
            try:
                conn.commit()
            except sqlite3.Error:
                pass
        if left or waited >= SLOW_SECONDS or ran >= SLOW_SECONDS:
            try:
                props = properties_of(args.get("properties"))
            except BadEvent:
                props = {}
            self.log(str(args.get("group") or "-"), f"{tag(props)}{op}: waited {waited:.2f} s in its lane, ran "
                                                     f"{ran:.2f} s" + ("; it left a transaction open (committed)"
                                                                       if left else ""))


# -------------------------------------------------------------------------------------------- the lanes


def _hashable(value: Any) -> Hashable:
    if value is None or isinstance(value, (str, int, float)):
        return value
    return json.dumps(value, sort_keys=True, default=str)          # not a property's value: refused in its lane


class ContextLanes:
    """Where each request runs (module doc, "Lanes"): rpc's LanePolicy, the group (the header's key) placed by its
    identifying properties (`basis`)."""

    needs_args = True

    def __init__(self, ops: Ops, interface: Optional[rpc.Interface] = None):
        self.ops = ops
        self.unordered: Set[str] = {n for n, op in interface.ops.items() if not op.ordered} if interface else \
            {"hung_up", "complete", "follow", "changed", "tasks", "reads", "read_items"}

    def basis(self, key: Optional[str]) -> Hashable:
        """The group's identifying properties' names; UNKNOWN while it has no database (asked again at its next
        request, and its lane then the group's one), or they cannot be read."""
        names = self.ops.identifying(key)
        return UNKNOWN if names is None else names

    @staticmethod
    def lane_of(group: Optional[str], op: str, properties: Any, lane: Any, basis: Any) -> Tuple[Any, ...]:
        """The lane a request of `group` runs in when the group's identifying properties are `basis`: its group, and
        its values of them (None: not given) -- and, for an insert of records, a lane of their own beside those."""
        names = cast(Tuple[str, ...], basis) if isinstance(basis, tuple) else ()
        props: Dict[str, Any] = cast(Dict[str, Any], properties) if isinstance(properties, dict) else {}
        key: Tuple[Any, ...] = (group, tuple((n, _hashable(props.get(n))) for n in names))
        if op in ("insert", "insert_expected") and lane == RECORDS_LANE:
            return key + (RECORDS_LANE,)
        return key

    def lane(self, request: rpc.Request, basis: Hashable) -> Optional[Hashable]:
        if request.op in self.unordered:
            return None
        args: Any = request.args
        args = cast(Dict[str, Any], args) if isinstance(args, dict) else {}
        return self.lane_of(request.key, request.op, args.get("properties"), args.get("lane"), basis)

