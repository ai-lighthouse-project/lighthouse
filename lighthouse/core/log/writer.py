"""Events put in a group's log in this process, one insert at a time on a thread of its own (DESIGN.md, "The agent layer":
`log`'s `insert`, the one way the agent layer writes to the log; step 19b: core's, given the home): what `ag home insert`
did, without running ag as a command -- a quarter of a second a batch before, most of it a Python starting, seconds on
a busy machine. What the agent layer writes of its own (an agent's name: naming.py; what the platform did -- a message
sent from Chat, an answer, keys typed: actions.py; the runtime's facts, its groups' records) goes through it.

    insert(home, group, events, properties, types)   the events put in `group`'s log of Lighthouse's home `home`, each
                                               with `properties` and its own (an event's own `properties`, the call's
                                               winning), the `types` (each {name, properties: [{name, required,
                                               identifies}]}, as ag takes them) declared first -> each event's row
                                               (None: stored already). NoLog: the group has no log yet; NotWritten: it
                                               was refused, in its own words
    put(home, group, events, properties, types, then)   the same, not waited for: in its place in the order, `then(rows,
                                               error)` called once it is done (on the writing thread: what it does is
                                               short, and never waits on another insert); `group` may be a function
                                               that says it, asked on the writing thread (what it reads is not the
                                               caller's to wait for)
    NO_LOG                                     the words of NoLog, as `ag home insert` says them

Each insert is core's writes by group (lighthouse/core/log/writes.py; DESIGN.md, step 19): the group's database where ag
lays the home out (home.py's `log_db`) or NoLog (none is made: a name misspelled would make one), the types declared,
each event's type declared where it is not and the properties it carries declared on it (the rule ag's `events_of`
had), the events in one request to the home's log service where this process names one (LIGHTHOUSE_LOG_SOCKET: the agent
service does) -- its `follow` telling of them -- tried again while it is down (`_write`, RETRY_FOR); with none named,
written here by the log's own code, the doorbell rung after (which the agent layer's own listener hears). What JSON
would not carry is refused (ValueError), as the command's arguments were JSON.

Every insert of the process is done on one thread (`_writing`), one at a time in the order asked, the caller waiting
for it (WAIT at most) -- or not, `put`'s; nothing of the database is held open between them -- a migration, `ag home
merge`, a test's home removed.
One asked on the writing thread itself (from a `then`) is done there and then.
"""

import json
import os
import queue
import sys
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Sequence

from lighthouse.core.log import writes

NO_LOG = "no database for gatherer"     # what `ag home insert` said of a group with no log yet
WAIT = 120.0                            # how long a caller waits for its insert: then NotWritten, and one not begun yet
                                        # is not done
RETRY_FOR = 30.0                        # how long an insert is tried again while the log service is down (restarting)


class NoLog(LookupError):
    """The group has no log yet: its first agent's first event makes it."""


#: ag refused the insert (its words), or it could not be done: the log's one NotWritten (writes.py's, which ag's store's
#: store/log.py names too -- three classes before step 20c's phase 6).
NotWritten = writes.NotWritten


Then = Callable[[List[Optional[int]], Optional[BaseException]], None]


class _Insert:
    def __init__(self, home: str, group: str, events: list, properties: dict, types: list,
                 then: Optional[Then] = None):
        self.home, self.group, self.events, self.properties, self.types = home, group, events, properties, types
        self.then = then
        self.done = threading.Event()
        self.rows: List[Optional[int]] = []
        self.error: Optional[BaseException] = None
        self.dropped = False                # its caller stopped waiting before it began


_asked: "queue.Queue[_Insert]" = queue.Queue()
_thread: Optional[threading.Thread] = None
_starting = threading.Lock()


def _asking(home: str, group: str, events, properties, types, then: Optional[Then] = None) -> _Insert:
    try:                                    # as JSON carries them, as the command was given them
        given = json.loads(json.dumps([list(events), dict(properties or {}), list(types)]))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"not JSON: {exc}") from None
    return _Insert(home, group, *given, then=then)


def insert(home: str, group: str, events: Sequence[Dict[str, Any]], properties: Optional[Dict[str, Any]] = None,
           types: Sequence[Dict[str, Any]] = ()) -> List[Optional[int]]:
    """The events put in the group's log of Lighthouse's home `home` (module doc)."""
    asked = _asking(home, group, events, properties, types)
    if threading.current_thread() is _thread:     # asked from a `then`: here and now, not behind itself
        _run(asked)
    else:
        _start()
        _asked.put(asked)
    if not asked.done.wait(WAIT):
        asked.dropped = True
        raise NotWritten(f"{group}'s events not written in {WAIT:g} s")
    if asked.error is not None:
        raise asked.error
    return asked.rows


def put(home: str, group: Any, events: Sequence[Dict[str, Any]], properties: Optional[Dict[str, Any]] = None,
        types: Sequence[Dict[str, Any]] = (), then: Optional[Then] = None) -> None:
    """The events put in the group's log in their place in the order, not waited for: `then(rows, error)` once done
    (module doc). ValueError at once for what JSON would not carry."""
    asked = _asking(home, group, events, properties, types, then)
    _start()
    _asked.put(asked)


def _start() -> None:
    global _thread
    with _starting:
        if _thread is None or not _thread.is_alive():
            _thread = threading.Thread(target=_writing, name="agent-log-writer", daemon=True)
            _thread.start()


def _writing() -> None:
    while True:
        asked = _asked.get()
        if asked.dropped:
            asked.done.set()
            continue
        _run(asked)


def _run(asked: _Insert) -> None:
    """One insert done, its waiter told, its `then` called."""
    try:
        if callable(asked.group):
            asked.group = asked.group()
        asked.rows = _write(asked)
    except NoLog as exc:
        asked.error = exc
    except Exception as exc:  # noqa: BLE001 - ag's refusal, or anything else of it: the caller's to hear
        asked.error = NotWritten(str(exc) or type(exc).__name__)
    finally:
        asked.done.set()
    if asked.then is not None:
        try:
            asked.then(asked.rows, asked.error)
        except Exception as exc:  # noqa: BLE001 - its own trouble, never the writer's
            print(f"agent layer: what came after an insert of {asked.group}'s failed: {exc!r}", file=sys.stderr,
                  flush=True)


def _write(asked: _Insert) -> List[Optional[int]]:
    """One insert, on the writing thread (`_write_once`), tried again while the home's log service is down -- being
    restarted -- for RETRY_FOR seconds at most: the runtime's facts wait for it, in their order, never lost to a
    restart of it."""
    from lighthouse.core.clients import log as log_client
    end, wait = time.monotonic() + RETRY_FOR, 0.05
    while True:
        try:
            return _write_once(asked)
        except log_client.LogDown:
            if time.monotonic() + wait > end:
                raise
            time.sleep(wait)
            wait = min(wait * 2, 1.0)


def _write_once(asked: _Insert) -> List[Optional[int]]:
    """One insert, on the writing thread: core's writes by group (lighthouse/core/log/writes.py) -- to the home's log
    service where this process names one (LIGHTHOUSE_LOG_SOCKET: the agent service does), else the file written here by
    the log's code, the doorbell rung -- into the group's database as ag lays the home out (home.py's `log_db`), or
    NoLog: none is made (a name misspelled would make one)."""
    from lighthouse.core.clients import log as log_client
    from lighthouse.core.log import writes
    from lighthouse.core import home as homes
    lighthouse = asked.home
    path = homes.log_db(lighthouse, asked.group)
    if not os.path.exists(path):
        raise NoLog(f"{NO_LOG} {asked.group}")
    for t in asked.types:
        _event_type(t)
    named = log_client.socket_of()
    w = writes.Writes(lighthouse, service=bool(named) and named == homes.log_socket(lighthouse))
    try:
        return w.insert(asked.group, asked.events, asked.properties, asked.types, db=path)
    except writes.NoLog as exc:
        raise NoLog(str(exc)) from None
    except writes.NotWritten as exc:
        if writes.LOG_DOWN in str(exc):
            raise log_client.LogDown(str(exc)) from None
        raise NotWritten(str(exc)) from None


def _event_type(t: Any) -> None:
    """A type as `insert` is given it: {name, properties: [{name, required?, identifies?}]}; NotWritten otherwise."""
    if not isinstance(t, dict) or not isinstance(t.get("name"), str) or not t["name"]:
        raise NotWritten(f"not an event type: {str(t)[:120]}")
    props = t.get("properties") or []
    if not isinstance(props, list) or not all(isinstance(p, dict) and isinstance(p.get("name"), str) for p in props):
        raise NotWritten(f"{t['name']}: properties are a list of {{name, required?, identifies?}}")
