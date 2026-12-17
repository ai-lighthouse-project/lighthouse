"""The context side's change feed (DESIGN.md, "Steps 16-21", 3.4 and 3.5; step 22.2): what was written of the context
side's database -- a read logged ("read"), its counts ("counts"), a session claimed ("open"), the policy's builds, tasks
and boundary checks ("build", "tasks", "boundary", or a name of its own), a context source's events ("events") -- and
each call of the context model logged ("llm"), told to the home's context service (lighthouse/agents/protocols/
context.json's `changed`, a tell), which tells each process that follows it (`follow`, a feed: the agent service's
ContextFollower, lighthouse/agents/knowledge/feed.py, what AgentAPI's watchers and the home's streams wait on).

    changed(group, what, properties, row, home)   one change told: True where the context service took it
    Hub                                           the followers of one worker of the service (its `follow` and
                                                  `changed`; the pool's front sends every follower and every change
                                                  to one worker, by the feed's key)

A change says only that something was written, after it committed, never what: the follower reads that from the
databases. So one lost (the context service starting again, none running: a test's home) delays an update and never
makes one wrong; the agent service's fallback check (the files' sizes and times) covers it. `changed` never raises and
never waits long: a tell over one connection kept per process, connected (at most WAIT for it) on its first change and
again after one lost.
"""

import os
import queue
import threading
import time
from typing import Any, Callable, Dict, Iterator, List, Optional, Set

VERSION = 1
WAIT = 0.25                     # the longest a change waits to be told: a connection's try
TICK = 1.0                      # how often a follower's feed looks whether it is still wanted
KEPT = 10_000                   # the most changes a follower that does not read keeps; past it the oldest go

_clients: Dict[str, Any] = {}   # socket path -> this process's client of it
_lock = threading.Lock()


def _client(path: str) -> Any:
    from lighthouse.agents.protocols import context_client
    with _lock:
        client = _clients.get(path)
        if client is None:
            client = _clients[path] = context_client.connect(path, lazy=True, connect_wait=WAIT, timeout=WAIT,
                                                             name="context-changes")
        return client


def changed(group: Optional[str], what: str, properties: Optional[Dict[str, Any]] = None, row: Optional[int] = None,
            home: Optional[str] = None) -> bool:
    try:
        from lighthouse.core import home as homes
        if home is None:
            from .store import paths
            home = paths.home()
        path = homes.context_socket(home)
        if not os.path.exists(path):
            return False
        from lighthouse.utils import rpc
        try:
            _client(path).changed(what=what, group=group, properties={k: v for k, v in (properties or {}).items()
                                                                       if v is not None},
                                  row=row, at=time.time(), v=VERSION)
        except rpc.Error:
            return False
        return True
    except (OSError, ValueError, TypeError):
        return False


class Hub:
    """One worker's followers (module doc): each a queue of the changes told since it began following."""

    def __init__(self):
        self.lock = threading.Lock()
        self.followers: Set["queue.Queue[Dict[str, Any]]"] = set()

    def tell(self, change: Dict[str, Any]) -> None:
        with self.lock:
            followers = list(self.followers)
        for q in followers:
            if q.qsize() >= KEPT:
                try:
                    q.get_nowait()
                except queue.Empty:
                    pass
            q.put(change)

    def follow(self, stopping: Callable[[], bool]) -> Iterator[Dict[str, Any]]:
        """Each change told from now on, as it comes, until its follower hangs up (rpc's `stopped()`) or the server
        stops (`stopping`): then it ends, and the follower follows again (elsewhere)."""
        from lighthouse.utils import rpc
        request = rpc.current()
        q: "queue.Queue[Dict[str, Any]]" = queue.Queue()
        with self.lock:
            self.followers.add(q)
        try:
            while not stopping() and not (request is not None and request.stopped()):
                try:
                    yield q.get(timeout=TICK)
                except queue.Empty:
                    continue
        finally:
            with self.lock:
                self.followers.discard(q)

    def count(self) -> int:
        with self.lock:
            return len(self.followers)


def closed() -> List[str]:
    """(for tests) this process's clients closed, each to connect again at its next change: their sockets."""
    with _lock:
        paths = list(_clients)
        for c in _clients.values():
            c.rpc.close()
        _clients.clear()
    return paths
