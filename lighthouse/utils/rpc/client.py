"""The client, on threads (the package's doc, "Clients"): `connect(socket)` -> a Client whose calls may be made from any
thread at once, each waiting for its own answer. For asyncio's callers, aio.py's AsyncClient is the same. Standard
library only.

    connect(path, ...) -> Client     connected and said hello (Lost: nothing answers there within `connect_wait`;
                                     `connect_timeout` optionally caps dial and hello together. Mismatch: it refuses this client's interface or version)
    client.call(op, args, key=, lane=, timeout=)    its answer's value; a Feed where it answers with one. Raises the
                                     error it is answered with (errors.py's class of its kind, or the client's
                                     `errors`); Lost where the connection ends first; TimedOut after `timeout` seconds
                                     (the request cancelled on the way: the server's `stopped()` turns true)
    client.feed(op, args, ...)       a Feed: its items as they come (iterate); `close()` cancels it
    client.tell(op, args, ...)       a request answered by nothing
    client.ping()                    the server's hello, and that it answers
    client.close()
    ping(path, timeout)              a new connection's ping: the server's hello, or None (nothing answers there)

It connects again on the next call once its connection has ended (`reconnect`, by default): what waited then is Lost,
what is asked after goes over a new connection. `handlers` (and `callbacks`, their interface): it answers what the
server asks of it -- calls back -- each on a thread of its own, as the server's handlers are called.
"""

import socket
import threading
import time
from typing import Any, Callable, Dict, Generic, Iterator, Mapping, Optional, Type, TypeVar, Union, cast

from . import frames
from .errors import KINDS, Error, Invalid, Lost, Mismatch, TimedOut, raised
from .frames import Header
from .interface import Interface, compatible
from .link import Link, Waiting
from .server import Answerer, Handlers, Request, Threads

CALL_WAIT = 30.0            # how long a call waits for its answer, by default
CONNECT_WAIT = 2.0          # how long a connection is tried for before it is Lost

T = TypeVar("T")


def open_socket(path: str, wait: float = CONNECT_WAIT, *, bounded: bool = False) -> socket.socket:
    """A connection to the Unix socket `path`, tried for `wait` seconds. Lost: none."""
    end = time.monotonic() + wait
    while True:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            if bounded:
                left = end - time.monotonic()
                if left <= 0:
                    raise TimeoutError("the connection wait has ended")
                sock.settimeout(left)
            sock.connect(path)
            if bounded:
                sock.setblocking(True)
            return sock
        except OSError as exc:
            sock.close()
            left = end - time.monotonic()
            if left <= 0:
                raise Lost(f"nothing answers at {path}: {exc}") from None
            time.sleep(min(0.02, left) if bounded else 0.02)


def hello_of(interface: Union[None, str, Interface], version: Optional[str], caller: Optional[str],
             more: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
    """A client's hello (the package's doc, "Hello")."""
    said: Dict[str, Any] = {"protocol": frames.PROTOCOL, **(more or {})}
    if isinstance(interface, Interface):
        said.update(interface=interface.name, version=interface.version)
    elif interface is not None:
        said["interface"] = interface
    if version is not None:
        said["version"] = version
    if caller is not None:
        said["caller"] = caller
    return said


class Feed(Generic[T]):
    """A feed's items as they come (module doc). Iterate; `close()` when no longer wanted (cancelled at the server)."""

    def __init__(self, client: "Client", link: Link, waiting: Waiting, op: str):
        self._client, self._link, self._waiting, self.op = client, link, waiting, op
        self.done = False

    def __iter__(self) -> "Feed[T]":
        return self

    def __next__(self) -> T:
        if self.done:
            raise StopIteration
        header, body = self._link.wait(self._waiting)
        if header.get("item"):
            return cast(T, frames.loads(body))
        self.done = True
        self._link.forget(self._waiting.id)
        if "error" in header:
            raise self._client.raised(header)
        raise StopIteration

    def close(self) -> None:
        if not self.done:
            self.done = True
            self._link.cancel(self._waiting.id)

    def __enter__(self) -> "Feed[T]":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()


class Client:
    """A connection to a server, connected again as needed (module doc)."""

    def __init__(self, path: str, *, interface: Union[None, str, Interface] = None, version: Optional[str] = None,
                 caller: Optional[str] = None, hello: Optional[Mapping[str, Any]] = None,
                 timeout: Optional[float] = CALL_WAIT, connect_wait: float = CONNECT_WAIT,
                 handlers: Optional[Handlers] = None, callbacks: Optional[Interface] = None,
                 errors: Optional[Mapping[str, Type[Error]]] = None, reconnect: bool = True, lazy: bool = False,
                 name: str = "rpc-client", open_connection: Callable[[str, float], socket.socket] = open_socket,
                 connect_timeout: Optional[float] = None, fail_fast: bool = False):
        self.path, self.timeout, self.connect_wait, self.reconnect, self.name = \
            path, timeout, connect_wait, reconnect, name
        # fail_fast: once nothing was found listening at `path`, each later connect asks it once and does not wait
        # `connect_wait` for it; and callers that waited behind such a try are told what it found, not made to try
        # one after another. Only "nothing listens" is ever shared, and only from a try made during the caller's own
        # wait: a server that answers -- its hello's refusal included -- is always asked by the caller itself.
        self.fail_fast = fail_fast
        self._down: Optional[str] = None                    # why the last try found nothing listening
        self._tries = 0                                     # tries that found nothing listening
        self._open_connection = open_connection
        self.connect_timeout = connect_timeout
        self.said = hello_of(interface, version, caller, hello)
        self.kinds: Dict[str, Type[Error]] = {**KINDS, **(errors or {})}
        self.server: Dict[str, Any] = {}                    # its hello, as the server answered it
        self._link: Optional[Link] = None
        self._connecting = threading.Lock()
        self._closed = False
        self._answerer = Answerer(callbacks, handlers) if handlers is not None else None
        self._threads = Threads(name=f"{name}-callbacks") if handlers is not None else None
        if not lazy:
            self.connect()

    # -- the connection

    def connect(self) -> Link:
        """Its connection, made and said hello on where there is none (or it has ended)."""
        link = self._link
        if link is not None and not link.closed.is_set():
            return link
        tries = self._tries
        with self._connecting:
            return self._connect(tries)

    def _connect(self, tries: int) -> Link:
        """`connect`, under `_connecting`; `tries`: those that had found nothing listening when its caller asked."""
        link = self._link
        if link is not None and not link.closed.is_set():
            return link
        if self._closed or (link is not None and not self.reconnect):
            raise Lost(link.why if link is not None else "closed")
        if self.fail_fast and self._tries != tries and self._down is not None:
            raise Lost(self._down)                      # (a try made while this caller waited for it)
        end = None if self.connect_timeout is None else time.monotonic() + self.connect_timeout
        dial_wait = self.connect_wait if end is None else min(self.connect_wait, end - time.monotonic())
        if self.fail_fast and self._down is not None:
            dial_wait = 0.0                                 # (found away before: asked once now, not waited for)
        try:
            sock = (open_socket(self.path, dial_wait, bounded=True)
                    if end is not None and self._open_connection is open_socket
                    else self._open_connection(self.path, dial_wait))
        except Lost as exc:
            self._down, self._tries = exc.message or str(exc), self._tries + 1
            raise
        self._down = None
        link = Link(sock, requests=self._incoming if self._answerer is not None else None, name=self.name)
        link.data["pending"] = {}
        try:
            if end is not None and time.monotonic() >= end:
                raise TimeoutError("the connection wait has ended")
            link.start()
            waiting = link.ask("hello", frames.dumps(self.said))
            hello_wait = max(self.connect_wait, 5.0) if end is None else max(0.0, end - time.monotonic())
            header, body = link.wait(waiting, hello_wait)
        except Exception:
            link.close("no answer to its hello")
            raise Lost(f"no answer to the hello at {self.path}") from None
        if "error" in header:
            link.close("refused")
            raise self.raised(header)
        self.server = cast(Dict[str, Any], frames.loads(body) or {})
        why = self.refusal(self.server)
        if why:
            link.close("refused")
            raise Mismatch(why, {"server": self.server})
        link.data["server"] = self.server
        self._link = link
        return link

    def refusal(self, server: Dict[str, Any]) -> Optional[str]:
        """Why this client refuses a server that did not refuse it (its hello's words, as a server's `refusal` says
        them): another protocol, another interface, or a version that does not serve this client's."""
        mine = self.said
        if server.get("protocol") != frames.PROTOCOL:
            return (f"the server at {self.path} (pid {server.get('pid')}) speaks rpc protocol "
                    f"{server.get('protocol')!r}, its client protocol {frames.PROTOCOL}: they refuse each other")
        wanted = mine.get("interface")
        if wanted is not None and server.get("interface") not in (None, wanted):
            return f"the server at {self.path} serves {server.get('interface')}, not {wanted}"
        version = mine.get("version")
        if version is not None and server.get("version") is not None and \
                not compatible(str(server["version"]), str(version)):
            return (f"the server at {self.path} (pid {server.get('pid')}) serves {server.get('interface')} "
                    f"{server['version']}, its client speaks {version}: they refuse each other (a server serves the "
                    f"same major, its minor or older)")
        return None

    def raised(self, header: Header) -> Error:
        return raised(header, self.kinds)

    @property
    def connected(self) -> bool:
        link = self._link
        return link is not None and not link.closed.is_set()

    def close(self) -> None:
        self._closed = True
        link = self._link
        if link is not None:
            link.close("closed by its client")
        if self._threads is not None:
            self._threads.close()

    def __enter__(self) -> "Client":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()

    # -- asking

    def _ask(self, op: str, args: Optional[Mapping[str, Any]], key: Optional[str], lane: Optional[str],
             tell: bool = False, connection: Optional[Link] = None) -> "tuple[Link, Waiting]":
        body = frames.dumps(args) if args else b""
        link = connection if connection is not None else self.connect()
        return link, link.ask(op, body, key=key, lane=lane, tell=tell)

    def _first(self, link: Link, waiting: Waiting, op: str, timeout: Optional[float]) -> Header:
        wait = self.timeout if timeout is None else timeout
        try:
            header, body = link.wait(waiting, wait)
        except Exception:
            link.cancel(waiting.id)
            raise TimedOut(f"{op}: no answer in {wait:g} s") from None
        header["_body"] = body
        return header

    def call(self, op: str, args: Optional[Mapping[str, Any]] = None, *, key: Optional[str] = None,
             lane: Optional[str] = None, timeout: Optional[float] = None,
             connection: Optional[Link] = None) -> Any:
        """`op` asked with `args` (module doc): its answer's value, or a Feed."""
        link, waiting = self._ask(op, args, key, lane, connection=connection)
        header = self._first(link, waiting, op, timeout)
        body: bytes = header.pop("_body")
        if header.get("feed"):
            return Feed[Any](self, link, waiting, op)
        if "error" in header:
            raise self.raised(header)
        return frames.loads(body)

    def feed(self, op: str, args: Optional[Mapping[str, Any]] = None, *, key: Optional[str] = None,
             lane: Optional[str] = None, timeout: Optional[float] = None) -> Feed[Any]:
        """`op` asked, answered by a feed: its items as they come. Invalid where it is answered otherwise."""
        got = self.call(op, args, key=key, lane=lane, timeout=timeout)
        if not isinstance(got, Feed):
            raise Invalid(f"{op} answered no feed")
        return cast(Feed[Any], got)

    def tell(self, op: str, args: Optional[Mapping[str, Any]] = None, *, key: Optional[str] = None,
             lane: Optional[str] = None) -> None:
        """`op` asked, answered by nothing."""
        self._ask(op, args, key, lane, tell=True)

    def ping(self, timeout: Optional[float] = None) -> Dict[str, Any]:
        return cast(Dict[str, Any], self.call("ping", timeout=timeout))

    # -- what the server asks of it

    def _incoming(self, link: Link, header: Header, body: bytes) -> None:
        pending: Dict[Any, Request] = link.data["pending"]
        if "cancel" in header:
            request = pending.get(header["cancel"])
            if request is not None:
                request.stop("cancelled")
            return
        answerer, threads = self._answerer, self._threads
        assert answerer is not None and threads is not None
        request = Request(link, header, body)
        pending[request.id] = request

        def answer() -> None:
            try:
                answerer.run(request)
            finally:
                pending.pop(request.id, None)
        try:
            threads.run(answer)
        except RuntimeError as exc:
            answerer.fail(request, f"no thread to answer it: {exc}")
            pending.pop(request.id, None)


def connect(path: str, **options: Any) -> Client:
    """A Client of the server at `path`, connected (module doc). Options: Client's."""
    return Client(path, **options)


def ping(path: str, timeout: float = 1.0) -> Optional[Dict[str, Any]]:
    """A new connection's ping of the server at `path`: its hello, or None -- nothing answers there in `timeout`."""
    try:
        client = Client(path, timeout=timeout, connect_wait=min(timeout, CONNECT_WAIT), reconnect=False,
                        name="rpc-ping")
    except Error:
        return None
    try:
        return client.ping(timeout)
    except Error:
        return None
    finally:
        client.close()


def items(feed: Feed[T]) -> Iterator[T]:
    """A feed's items, the feed closed after (a `for` that may stop early)."""
    try:
        yield from feed
    finally:
        feed.close()
