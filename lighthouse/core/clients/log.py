"""The log service's Python client (lighthouse/core/log/service.py; its interface lighthouse/core/log/log.json, its typed
client generated beside it, log_client.py): one connection a process shares (utils/rpc's client: its requests side by
side, each answered by id, connected again on the next call once lost), and `follow`, a feed on a connection of its
own. Standard library, lighthouse.core and lighthouse.utils alone.

    ENV                  LIGHTHOUSE_LOG_SOCKET: where a process of a home with a log service finds it -- set by the
                         processes that run under one (the agent service, the context service's workers, the web
                         server), and inherited by what they start. Unset: no log service (written in the process)
    socket_of(env)       the socket the environment names, or None
    shared(path)         the process's client of the service at `path` (one each)
    Client(path)         .call(op, timeout=, **args) -> the answer (log.json's op's); LogDown where the service cannot
                         be reached or went away before it answered (at once where its socket is not there; else
                         within CONNECT_WAIT), LogRefused where it answered an error (its words). A write (WRITES)
                         waits WRITE_WAIT by default, any other call CALL_WAIT
    follow(path, on_change, on_lost)   a thread that follows the service: each change told, `on_lost(why)` when the
                         feed ends (the service restarted: followed again; `Feed.close` ends it)
    ping(path)           whether a service answers there
    wait_for(path, s)    whether one comes to answer there within `s` seconds
"""

import os
import threading
import time
from typing import Any, Callable, Dict, List, Mapping, Optional

from lighthouse.core import home as homes
from lighthouse.utils import rpc
from lighthouse.utils.rpc import frames
from lighthouse.utils.rpc.client import open_socket
from lighthouse.utils.rpc.link import Link

ENV = "LIGHTHOUSE_LOG_SOCKET"
CONNECT_WAIT = 0.5          # how long a connect may take: a service down is told at once, never waited for
CALL_WAIT = 60.0            # how long a call waits for its answer (a commit waits for the write lock: 8 s at most)
#: How long a write waits for its answer: a commit waits for the write lock (8 s at most) -- and, once, for an index
#: built on a log from before it (schema.py's `create`: the log service's first commit after a restart that brings one;
#: step 39's, 10-15 s on a log of 5.5 GB, more as it grows): at least 3x that, so that no write times out meanwhile and
#: is sent again -- a request answered too late is still committed (utils/rpc's server runs it on), and a writer that
#: tries again (the agent service's writer, `RETRY_FOR`) would write an event with no id twice.
WRITE_WAIT = 120.0
MOVE_WAIT = 30.0            # only for writes the service said it refused during a cutover
WRITES = frozenset({"open", "declare", "insert", "withdraw", "counts", "sync_events"})
INTERFACE, VERSION = "log", "2.0"      # log.json's (log_client.py's: named here, so a writer loads no more)
#: The errors that say the service was not there for the request (nothing known to be written): LogDown.
DOWN = (rpc.Lost, rpc.Unavailable, rpc.Mismatch)


class LogDown(RuntimeError):
    """The log service could not be reached, or went away before it answered: nothing known to be written."""


class LogRefused(RuntimeError):
    """The log service refused the request, in its own words."""


def socket_of(env: Optional[Mapping[str, str]] = None) -> Optional[str]:
    env = os.environ if env is None else env
    named = (env.get(ENV) or "").strip() or None
    return homes.refused_socket(named, ENV) if named else None


def ping(path: str, timeout: float = 1.0) -> bool:
    return os.path.exists(path) and rpc.ping(path, timeout) is not None


class Client:
    """The service at `path` (module doc): connected on the first call, again after one finds it lost."""

    def __init__(self, path: str, connect_wait: float = CONNECT_WAIT):
        self.path, self.connect_wait = path, connect_wait
        self.rpc = rpc.Client(path, interface=INTERFACE, version=VERSION, timeout=CALL_WAIT,
                              connect_wait=connect_wait, lazy=True, name="log-client")

    def call(self, op: str, timeout: Optional[float] = None, **args: Any) -> Dict[str, Any]:
        if timeout is None:
            timeout = WRITE_WAIT if op in WRITES else CALL_WAIT
        move_until: Optional[float] = None
        while True:
            if not self.rpc.connected and not os.path.exists(self.path):
                if move_until is not None and time.monotonic() < move_until:
                    time.sleep(0.1)
                    continue
                raise LogDown(f"the log service does not answer at {self.path}: no socket")
            try:
                if move_until is not None:
                    # Reconnecting is safe. Once a write was sent and its answer
                    # was lost, its result is uncertain and it must not be replayed.
                    self.rpc.connect()
            except (rpc.Unavailable, OSError):
                if move_until is not None and time.monotonic() < move_until:
                    time.sleep(0.1)
                    continue
                raise LogDown(f"the log service does not answer at {self.path}") from None
            try:
                return self.rpc.call(op, args, timeout=timeout)
            except rpc.TimedOut:
                raise LogDown(f"the log service did not answer {op} in {timeout:g} s") from None
            except DOWN as exc:
                raise LogDown(f"the log service does not answer at {self.path}: {exc.message}") from None
            except rpc.Error as exc:
                if exc.kind == "refused" and exc.details.get("server_move") is True and op in WRITES:
                    if move_until is None:
                        move_until = time.monotonic() + MOVE_WAIT
                    left = move_until - time.monotonic()
                    if left > 0:
                        time.sleep(min(left, 0.1))
                        continue
                if exc.kind not in rpc.KINDS:
                    raise LogDown(f"the log service at {self.path} speaks another protocol: {exc.message}") from None
                raise LogRefused(exc.message) from None

    def close(self) -> None:
        self.rpc.close()


_SHARED: Dict[str, Client] = {}
_SHARED_LOCK = threading.Lock()


def shared(path: str) -> Client:
    with _SHARED_LOCK:
        c = _SHARED.get(path)
        if c is None:
            c = _SHARED[path] = Client(path)
        return c


class Feed:
    """`follow`'s: a connection of its own, each change told as it comes -- on the connection's own reading thread, as
    the frame is read, no thread between (module doc)."""

    def __init__(self, path: str, on_change: Callable[[Dict[str, Any]], None], on_lost: Callable[[str], None],
                 again: float = 0.5):
        self.path, self.on_change, self.on_lost, self.again = path, on_change, on_lost, again
        self.closed = threading.Event()
        self.link: Optional[Link] = None
        self.following = threading.Event()             # set while it follows
        self.thread = threading.Thread(target=self._run, name="log-follow", daemon=True)
        self.thread.start()

    def _once(self) -> str:
        if not os.path.exists(self.path):
            return f"the log service does not answer at {self.path}: no socket"
        try:
            sock = open_socket(self.path, CONNECT_WAIT)
        except rpc.Error as exc:
            return f"the log service does not answer at {self.path}: {exc.message}"
        ended = threading.Event()
        why: List[str] = []
        state = {"hello": 0, "follow": 0}

        def answered(link: Link, header: Dict[str, Any], body: bytes) -> None:
            rid = header.get("id")
            if rid == state["hello"]:
                if "error" in header:
                    why.append(str(header.get("message") or header["error"]))
                    link.close("refused")
                    return
                state["follow"] = link.ask("follow", b"").id
                return
            if rid != state["follow"]:
                return
            if header.get("item"):
                try:
                    self.on_change(frames.loads(body))
                except Exception:  # noqa: BLE001 - one change's trouble never ends the feed
                    pass
            elif header.get("feed"):
                self.following.set()
            else:                                       # its end, or an error
                why.append(str(header.get("message") or "the log service ended the feed"))
                link.close("ended")

        link = Link(sock, answers=answered, closed=lambda _: ended.set(), name="log-follow")
        self.link = link
        try:
            link.start()
            state["hello"] = link.ask("hello", frames.dumps({"protocol": frames.PROTOCOL, "interface": INTERFACE,
                                                             "version": VERSION})).id
            if self.closed.is_set():
                return "closed"
            ended.wait()
            return why[0] if why else link.why or "the log service ended the feed"
        except rpc.Error as exc:
            return exc.message or exc.kind
        finally:
            self.following.clear()
            self.link = None
            link.close("done")

    def _run(self) -> None:
        while not self.closed.is_set():
            why = self._once()
            if self.closed.is_set():
                break
            try:
                self.on_lost(why)
            except Exception:  # noqa: BLE001
                pass
            self.closed.wait(self.again)

    def close(self) -> None:
        self.closed.set()
        link = self.link
        if link is not None:
            link.close("closed by its follower")


def follow(path: str, on_change: Callable[[Dict[str, Any]], None],
           on_lost: Callable[[str], None] = lambda why: None) -> Feed:
    return Feed(path, on_change, on_lost)


def wait_for(path: str, seconds: float) -> bool:
    """Whether a service comes to answer at `path` within `seconds`."""
    end = time.time() + seconds
    while time.time() < end:
        if ping(path):
            return True
        time.sleep(0.05)
    return False
