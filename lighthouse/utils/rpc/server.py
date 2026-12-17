"""The server (the package's doc, "Serving"): `serve(socket, interface, handlers)` answers an interface's requests on a
Unix socket. Threads, not asyncio -- measured: a small request there and back took 17 µs on threads against 43 µs
through an asyncio loop handing it to a thread and back, and a large body the same either way -- with a thread per
connection reading its frames, and the requests answered on threads of a pool, each lane's in order. Standard library
only.

    serve(path, interface, handlers, ...) -> Server     started: listening, answering
    Server.wait(timeout) / .stop(wait, feeds)           until stopped / stopped gracefully: no new connection; each
                                                        request already read told to end (its `ending()`) and answered
                                                        (`wait` seconds at most) -- `feeds` False: its feeds ended at
                                                        once, not waited for -- every later one Unavailable; then the
                                                        connections closed
    Server.running(lane)                                the request being answered in a lane now (to stop it: `stop`)
    Server.adopt(sock, buffered)                        a connection accepted elsewhere, served
    Server(..., on_closed=f)                            f(link) told as each connection ends (what a service kept
                                                        for it let go of)
    Server.incoming(link, header, body) / .ended(link)  a message of a connection that speaks another protocol, made
                                                        a request; that connection's end
    current()                                           the request being answered on this thread: its `stopped()`,
                                                        `ending()`,
                                                        `key`, `lane`, `caller`, its connection (`link`: a call back)
    Request                                             one request: header, body, args (parsed once, when first read)
    LanePolicy, HeaderLanes                             which lane a request runs in (below)
    Answerer                                            a request answered by its handler: the server's, and a
                                                        client's that answers calls back

Handlers: a mapping {op: function}, or an object whose methods are named by the ops; each called with the request's
arguments by name (the interface's check passed, its defaults put in) and answering a JSON value -- or, for a feed, an
iterator of them. What it raises is the answer: an rpc Error its own kind, anything else the kind "error". With no
interface (None), the mapping's ops are served, their arguments unchecked.

LANES. Each request runs in the lane its server's policy gives it, `policy.lane(request, basis)`: one lane's requests
one at a time, in the order they were read -- from any connection -- and lanes side by side; None, no lane: at once, on
a thread of its own. The default policy (HeaderLanes) takes the lane from the header: a request with a key or a lane
runs in the lane (key, lane); one with neither, or of an op declared `"ordered": false`, in none. A policy may place a
key's requests by what it knows of the key (`basis(key)`: the context's group's identifying properties): asked when
the key is first seen and after each of its requests is answered, and when it changes, the key's requests read after
it are held until those placed before it are all answered -- a lane by the new basis never runs ahead of one by the
old. A policy whose `lane` reads a request's arguments says `needs_args`, and they are parsed before the lanes' lock
is taken. Threads are kept LINGER seconds once idle, for the next lane or request (`thread_end`: told as one ends --
what it held, a database's connections, let go of).

RELAYS. A pool's front (lighthouse/core/services) passes its clients' requests on over a connection of its own, its
hello saying {"relay": true}: a server made with `relays=True` takes each request's caller from its header ("caller":
what the front's own client said in its hello), as its `caller` makes it of a hello saying so; a server made without
takes a relay's caller from its hello, as any connection's.

INLINE AND LATER. An op declared `"inline": true` runs on its connection's reading thread, as it is read, in no lane:
for a handler that never waits -- it hands its work on, and returns `current().later()`; whoever does the work answers
the request (`Request.answer`, `Request.fail`) from its own thread. A log service's write: queued for the commit that
takes it, answered by the thread that commits, no thread between (one handed a request and waiting on another).

HANGING UP. A request is told when its client is no longer there for its answer -- the connection closed, or the
request cancelled ({"cancel": id}) -- by `stopped()` turning true; it runs on regardless (a write still made), its
answer dropped. ENDING: `ending()` turns true too once its server stops gracefully (`stop`) -- a handler that waits on
something (an agent service's actors_wait) ends where it is and answers, its answer sent: what a graceful stop of the
server waits for. A feed ends at its next item once stopped. Every request but a tell is answered by exactly one last
message -- an answer, an error, a feed's end or error -- whatever came of it: what routes requests (a pool's front)
counts on it.
"""

import collections.abc
import os
import socket
import threading
import time
from collections import deque
from typing import Any, Callable, Deque, Dict, Hashable, Iterator, List, Mapping, Optional, Protocol, Set, Union, cast

from . import frames
from .errors import Error, Invalid, Mismatch, Refused, Unavailable, failure, raised
from .frames import Header
from .interface import Interface, Op, compatible
from .link import Link

LINGER = 60.0               # how long an idle thread waits for more work before it ends
STOP_WAIT = 10.0            # how long a graceful stop waits for the requests already read
MAX_CONNECTIONS = 1024
HELLO_WAIT = 30.0           # how long a client waits for the server's answer to its hello
ACCEPT_TICK = 0.25          # how soon the accepting thread sees a stop

Handler = Callable[..., Any]
Handlers = Union[Mapping[str, Handler], object]
Caller = Callable[[Dict[str, Any], Link], Optional[str]]

_local = threading.local()


class _Later:
    def __repr__(self) -> str:
        return "LATER"


LATER: Any = _Later()           # what a handler returns whose request is answered later (Request.later)


def current() -> Optional["Request"]:
    """The request being answered on this thread, if one is."""
    return getattr(_local, "request", None)


class _Unknown:
    def __repr__(self) -> str:
        return "UNKNOWN"


UNKNOWN: Any = _Unknown()       # a basis that could not be told (the lanes stay as they were)


class Request:
    """One request read: its header, its body, and what the server knows of it (module doc)."""

    __slots__ = ("id", "op", "key", "lane", "header", "body", "link", "caller", "tell", "read", "_args", "_stop",
                 "why", "_answerer", "_later", "_end")

    def __init__(self, link: Link, header: Header, body: bytes, caller: Optional[str] = None):
        self.id: Any = header.get("id")
        self.op: str = header["op"]
        self.key: Optional[str] = header.get("key")
        self.lane: Optional[str] = header.get("lane")
        self.header, self.body, self.link, self.caller = header, body, link, caller
        self.tell = bool(header.get("tell"))
        self.read = time.monotonic()
        self._args: Any = None
        self._stop = False                          # (a flag: read where the request runs, set by its connection)
        self._end = False                           # (its server stopping gracefully: `ending`)
        self.why = ""
        self._answerer: Optional["Answerer"] = None
        self._later = False

    def later(self) -> Any:
        """This request answered later, by `answer` or `fail` -- from any thread: its handler returns what this
        returns (LATER), and its thread goes on to other work. For a handler that hands its work on (a log service's
        write, queued for the commit that takes it) rather than waiting for it."""
        self._later = True
        return LATER

    def answer(self, value: Any) -> None:
        """Its answer, `value`, sent now (a request answered `later`)."""
        answerer = self._answerer
        if answerer is not None:
            answerer.answered(self, value)

    def fail(self, exc: BaseException) -> None:
        """Its error sent now (a request answered `later`)."""
        answerer = self._answerer
        if answerer is not None:
            answerer.failed(self, exc)
    @property
    def args(self) -> Any:
        """Its body's value (an object, for an op's arguments), parsed once. Invalid: not JSON."""
        if self._args is None:
            try:
                self._args = frames.loads(self.body) if self.body else {}
            except ValueError as exc:
                raise Invalid(f"{self.op}: its body is not JSON: {exc}") from None
        return self._args

    def stopped(self) -> bool:
        """Whether its client is no longer there for its answer: hung up, or cancelled it."""
        return self._stop

    def ending(self) -> bool:
        """Whether it should end now, where it is: its client no longer there (`stopped`), or its server stopping
        gracefully (Server.stop) -- its answer then still sent (module doc, ENDING)."""
        return self._stop or self._end

    def stop(self, why: str = "stopped") -> None:
        if not self._stop:
            self.why = why
            self._stop = True

    def ask(self, op: str, args: Optional[Mapping[str, Any]] = None, timeout: Optional[float] = 30.0) -> Any:
        """`op` of its client's -- a call back, over the connection it came by -- answered (its value). Raises the
        error it is answered with; Lost: the connection ends first; TimedOut after `timeout` seconds."""
        header, body = self.link.call(op, frames.dumps(args) if args else b"", timeout)
        if "error" in header:
            raise raised(header)
        return frames.loads(body)


# -------------------------------------------------------------------------------------------- threads and lanes


class Threads:
    """Threads for the work handed in (`run`): an idle one takes it, else a new one starts; an idle one ends after
    `linger` seconds without work (`ended` told, on it, as it does)."""

    def __init__(self, linger: float = LINGER, name: str = "rpc", ended: Optional[Callable[[], None]] = None):
        self.linger, self.name, self.ended = linger, name, ended
        self._lock = threading.Lock()
        self._idle: List[List[Any]] = []            # each idle thread's [event, its next work]
        self.alive = 0
        self.closed = False

    def run(self, work: Callable[[], None]) -> None:
        """`work` done on a thread. RuntimeError: no thread to be had."""
        with self._lock:
            if self._idle:
                cell = self._idle.pop()
                cell[1] = work
                cell[0].set()
                return
            self.alive += 1
        try:
            threading.Thread(target=self._work, args=(work,), name=f"{self.name}-worker", daemon=True).start()
        except RuntimeError:
            with self._lock:
                self.alive -= 1
            raise

    def _work(self, work: Optional[Callable[[], None]]) -> None:
        cell: List[Any] = [threading.Event(), None]
        try:
            while work is not None:
                try:
                    work()
                except BaseException:  # noqa: BLE001 - the work answers its own errors; the thread goes on
                    pass
                cell[0].clear()
                with self._lock:
                    if self.closed:
                        break
                    self._idle.append(cell)
                cell[0].wait(self.linger)
                with self._lock:
                    work, cell[1] = cell[1], None
                    if work is None and cell in self._idle:
                        self._idle.remove(cell)
        finally:
            try:
                if self.ended is not None:
                    self.ended()
            except Exception:  # noqa: BLE001
                pass
            finally:
                with self._lock:
                    self.alive -= 1

    def close(self) -> None:
        """No more work: the idle threads end (those working, once done)."""
        with self._lock:
            self.closed = True
            idle, self._idle = self._idle, []
        for cell in idle:
            cell[0].set()


class LanePolicy(Protocol):
    """Which lane a request runs in (module doc, "Lanes")."""

    needs_args: bool

    def basis(self, key: Optional[str]) -> Hashable:
        """What `key`'s requests are placed by now (UNKNOWN: it could not be told)."""
        ...

    def lane(self, request: Request, basis: Hashable) -> Optional[Hashable]:
        """The lane `request` runs in, its key's basis being `basis` (None: none known); None: no lane."""
        ...


class HeaderLanes:
    """The default policy: the header's key and lane; an op that is not ordered, or a request with neither, in none."""

    needs_args = False

    def __init__(self, interface: Optional[Interface] = None):
        self.unordered: Set[str] = {n for n, op in interface.ops.items() if not op.ordered} if interface else set()

    def basis(self, key: Optional[str]) -> Hashable:
        return None

    def lane(self, request: Request, basis: Hashable) -> Optional[Hashable]:
        if request.op in self.unordered or (request.key is None and request.lane is None):
            return None
        return (request.key, request.lane)


class Lanes:
    """The requests read, each run in its lane (module doc): `submit(request)`; `run(request)` answers one."""

    def __init__(self, threads: Threads, policy: LanePolicy, run: Callable[[Request], None],
                 fail: Callable[[Request, str], None]):
        self.threads, self.policy, self.run, self.fail = threads, policy, run, fail
        self.lock = threading.Lock()
        self.queues: Dict[Hashable, Deque[Request]] = {}    # each lane with a request waiting or running
        self.now: Dict[Hashable, Request] = {}              # the request each lane runs now
        self.found: Dict[Optional[str], Hashable] = {}      # each key's basis, as last found
        self.placed: Dict[Optional[str], Hashable] = {}     # the basis its requests not yet answered were placed by
        self.busy: Dict[Optional[str], int] = {}            # how many of its requests are placed and not answered
        self.held: Dict[Optional[str], Deque[Request]] = {} # its requests waiting for those to be answered
        self.loose = 0                                      # requests running in no lane

    def _basis(self, key: Optional[str]) -> Hashable:
        try:
            return self.policy.basis(key)
        except Exception:  # noqa: BLE001 - the lanes stay as they were
            return UNKNOWN

    def submit(self, request: Request) -> None:
        key = request.key
        if self.policy.needs_args:
            try:
                request.args
            except Invalid:
                pass                                        # (answered so where it runs)
        with self.lock:
            seen = key in self.found
        basis = UNKNOWN if seen else self._basis(key)
        with self.lock:
            if basis is not UNKNOWN:
                self.found.setdefault(key, basis)
            if key in self.held:
                self.held[key].append(request)
            else:
                self._place(key, request)

    def _place(self, key: Optional[str], request: Request) -> None:
        """Under the lock: `request` in its lane, held, or run in none."""
        basis = self.found.get(key)
        try:
            lane = self.policy.lane(request, basis)
        except Exception:  # noqa: BLE001 - a policy's trouble: in no lane, its handler answers what is wrong
            lane = None
        if lane is None:
            self.loose += 1
            self._start(lambda: self._loose(request), request, None)
            return
        if self.busy.get(key) and self.placed[key] != basis:
            self.held.setdefault(key, deque()).append(request)
            return
        self.placed[key], self.busy[key] = basis, self.busy.get(key, 0) + 1
        queue = self.queues.get(lane)
        if queue is not None:
            queue.append(request)
            return
        self.queues[lane] = deque([request])
        self._start(lambda: self._drain(lane), request, lane)

    def _start(self, work: Callable[[], None], request: Request, lane: Optional[Hashable]) -> None:
        try:
            self.threads.run(work)
        except RuntimeError as exc:                         # no thread to be had: answered so, the lane let go of
            if lane is None:
                self.loose -= 1
            else:
                self.queues.pop(lane, None)
                self._answered(request.key, UNKNOWN)
            self.fail(request, f"no thread to answer it: {exc}")

    def _loose(self, request: Request) -> None:
        try:
            self.run(request)
        finally:
            with self.lock:
                self.loose -= 1

    def _drain(self, lane: Hashable) -> None:
        while True:
            with self.lock:
                queue = self.queues[lane]
                if not queue:
                    del self.queues[lane]
                    return
                request = queue.popleft()
                self.now[lane] = request
            try:
                self.run(request)
            finally:
                basis = self._basis(request.key)
                with self.lock:
                    self.now.pop(lane, None)
                    self._answered(request.key, basis)

    def _answered(self, key: Optional[str], basis: Hashable) -> None:
        """Under the lock: one of `key`'s requests answered, its basis found to be `basis`; those held, once none
        placed is left."""
        if basis is not UNKNOWN:
            self.found[key] = basis
        self.busy[key] -= 1
        if self.busy[key]:
            return
        del self.busy[key], self.placed[key]
        held = self.held.pop(key, deque())
        while held and key not in self.held:
            self._place(key, held.popleft())
        if held:
            self.held[key].extend(held)

    def running(self, lane: Hashable) -> Optional[Request]:
        with self.lock:
            return self.now.get(lane)

    def idle(self) -> bool:
        with self.lock:
            return not self.queues and not self.held and not self.loose


# -------------------------------------------------------------------------------------------- answering


def _not_served(name: str) -> Handler:
    def refuse(**_: Any) -> Any:
        raise Invalid(f"{name} is declared, not served yet")
    return refuse


def _handlers(interface: Optional[Interface], handlers: Handlers) -> Dict[str, Handler]:
    if isinstance(handlers, collections.abc.Mapping):
        table = dict(cast(Mapping[str, Handler], handlers))
    elif interface is None:
        raise ValueError("handlers with no interface: a mapping of op to function")
    else:
        table = {name: getattr(handlers, name) for name, op in interface.ops.items()
                 if op.served and callable(getattr(handlers, name, None))}
    if interface is not None:
        for name, op in interface.ops.items():
            if not op.served:
                table.setdefault(name, _not_served(name))
        missing = sorted(set(interface.ops) - set(table))
        extra = sorted(set(table) - set(interface.ops))
        if missing or extra:
            raise ValueError(f"handlers for {interface.name}: " + "; ".join(
                ([f"none for {', '.join(missing)}"] if missing else []) +
                ([f"{', '.join(extra)} not of the interface"] if extra else [])))
    return table


class Answerer:
    """Requests answered by their handlers (module doc): a server's, and a client's that answers calls back."""

    def __init__(self, interface: Optional[Interface], handlers: Handlers, check_answers: bool = False,
                 done: Optional[Callable[[Request], None]] = None, check_args: bool = True):
        self.interface, self.check_answers, self.done, self.check_args = interface, check_answers, done, check_args
        self.handlers = _handlers(interface, handlers)

    def op(self, name: str) -> Optional[Op]:
        return self.interface.ops.get(name) if self.interface is not None else None

    def send(self, request: Request, header: Header, body: bytes = b"") -> None:
        if request.tell:
            return
        try:
            request.link.send(header, body)
        except Error:
            pass                                            # (its client gone: dropped)

    def fail(self, request: Request, why: str) -> None:
        self.send(request, {"id": request.id, **Error(why).header()})
        if self.done is not None:
            self.done(request)

    def answered(self, request: Request, value: Any) -> None:
        """A request answered `later` (Request.answer): its value sent, it done."""
        try:
            self.send(request, {"id": request.id}, frames.dumps(value) if value is not None else b"")
        except Exception as exc:  # noqa: BLE001 - not JSON: its error instead
            self.send(request, {"id": request.id, **failure(exc)})
        finally:
            if self.done is not None:
                self.done(request)

    def failed(self, request: Request, exc: BaseException) -> None:
        """A request answered `later` failed (Request.fail): its error sent, it done."""
        try:
            self.send(request, {"id": request.id, **failure(exc)})
        finally:
            if self.done is not None:
                self.done(request)

    def run(self, request: Request) -> None:
        """`request` answered (never raises) -- or, its handler having said so (`Request.later`), left to be."""
        _local.request = request
        request._answerer = self  # pyright: ignore[reportPrivateUsage] - (its own: what answers it later)
        try:
            op = self.op(request.op)
            fn = self.handlers.get(request.op)
            if fn is None:
                raise Invalid(f"no op {request.op!r}" + (f" in {self.interface.name}" if self.interface else ""))
            if op is not None and op.callers is not None and request.caller not in op.callers:
                raise Refused(f"{request.op} is not for {request.caller or 'this caller'} to make",
                              {"callers": list(op.callers)})
            args = request.args
            if op is not None and self.interface is not None and self.check_args:
                args = self.interface.args(op, args)
            elif not isinstance(args, dict):
                raise Invalid(f"{request.op}: its arguments are an object")
            value = fn(**cast(Dict[str, Any], args))
            if value is LATER and request._later:  # pyright: ignore[reportPrivateUsage]
                return
            feed = op.feed if op is not None else isinstance(value, collections.abc.Iterator)
            if request.tell:
                if feed:
                    getattr(value, "close", lambda: None)()
                return
            if feed:
                self._feed(request, value, op)
                return
            if op is not None and self.check_answers and self.interface is not None:
                problems = self.interface.check(value, op.returns, "answer")
                if problems:
                    raise Error(f"{request.op}'s answer is not its type: " + "; ".join(problems[:5]),
                                {"problems": problems})
            body = frames.dumps(value) if value is not None else b""
            self.send(request, {"id": request.id}, body)
        except Exception as exc:  # noqa: BLE001 - every error goes back, as its answer
            self.send(request, {"id": request.id, **failure(exc)})
        finally:
            _local.request = None
            if self.done is not None and not request._later:  # pyright: ignore[reportPrivateUsage]
                self.done(request)

    def _feed(self, request: Request, items: Any, op: Optional[Op]) -> None:
        iterator: Iterator[Any] = iter(items)
        try:
            self.send(request, {"id": request.id, "feed": True})
            check = op is not None and self.check_answers and self.interface is not None
            for item in iterator:
                if request.stopped():
                    break
                if check and op is not None and self.interface is not None:
                    problems = self.interface.check(item, op.returns, "item")
                    if problems:
                        raise Error(f"{request.op}'s item is not its type: " + "; ".join(problems[:5]))
                self.send(request, {"id": request.id, "item": True}, frames.dumps(item) if item is not None else b"")
            self.send(request, {"id": request.id, "end": True})
        except Exception as exc:  # noqa: BLE001
            self.send(request, {"id": request.id, **failure(exc)})
        finally:
            close = getattr(iterator, "close", None)
            if close is not None:
                try:
                    close()
                except Exception:  # noqa: BLE001
                    pass


# -------------------------------------------------------------------------------------------- the server


def default_caller(interface: Optional[Interface]) -> Caller:
    """The caller a connection is, from its hello: the kind its hello says, one of the interface's (Refused: another);
    None where it says none -- it may then make only the ops open to every caller. Taken as said: who a caller is,
    checked, is the service's to say (`caller=`)."""
    def caller(hello: Dict[str, Any], link: Link) -> Optional[str]:
        said = hello.get("caller")
        if said is None or interface is None:
            return None
        if said not in interface.callers:
            raise Refused(f"{interface.name} has no caller {said!r}: "
                          f"{', '.join(sorted(interface.callers)) or 'it names none'}")
        return cast(str, said)
    return caller


class Server:
    """One socket served (module doc)."""

    def __init__(self, path: str, interface: Optional[Interface], handlers: Handlers, *,
                 lanes: Optional[LanePolicy] = None, caller: Optional[Caller] = None,
                 hello: Optional[Dict[str, Any]] = None, check_answers: bool = False, linger: float = LINGER,
                 body_limit: int = frames.BODY_LIMIT, max_connections: int = MAX_CONNECTIONS,
                 thread_end: Optional[Callable[[], None]] = None, relays: bool = False, check_args: bool = True,
                 name: str = "rpc", on_closed: Optional[Callable[[Link], None]] = None):
        self.path, self.interface, self.name, self.relays = path, interface, name, relays
        #: told as each connection ends, after its requests are told their client hung up: what a service keeps for a
        #: connection let go of (the database service's sessions, their transactions rolled back)
        self.on_closed = on_closed
        self.answerer = Answerer(interface, handlers, check_answers, done=self._done, check_args=check_args)
        #: the ops answered on their connection's reading thread, in the order read (the interface's "inline": a
        #: handler that never waits -- it hands its work on, its request answered `later`)
        self.inline: Set[str] = {n for n, o in interface.ops.items() if o.inline} if interface is not None else set()
        self.caller = caller or default_caller(interface)
        self.extra = dict(hello or {})
        self.body_limit, self.max_connections = body_limit, max_connections
        self.threads = Threads(linger, name, thread_end)
        self.lanes = Lanes(self.threads, lanes or HeaderLanes(interface), self.answerer.run, self.answerer.fail)
        self._lock = threading.Lock()
        self.links: Set[Link] = set()
        self.listener: Optional[socket.socket] = None
        self.inode: Optional[int] = None
        self.stopping = False
        self.stopped = threading.Event()
        self.stats: Dict[str, int] = {"connections": 0, "requests": 0, "refused": 0}

    # -- listening

    def start(self) -> "Server":
        try:
            os.unlink(self.path)
        except FileNotFoundError:
            pass
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        listener.bind(self.path)                    # (no umask about it: the process's own, which its other threads'
        os.chmod(self.path, 0o600)                  # files and folders take meanwhile; its folder is the owner's)
        listener.listen(512)
        listener.settimeout(ACCEPT_TICK)
        self.listener, self.inode = listener, os.stat(self.path).st_ino
        threading.Thread(target=self._accept, name=f"{self.name}-accept", daemon=True).start()
        return self

    def gone(self) -> bool:
        """Whether its socket is no longer its own (removed, or another's in its place): its home gone."""
        try:
            return os.stat(self.path).st_ino != self.inode
        except OSError:
            return True

    def _accept(self) -> None:
        listener = self.listener
        assert listener is not None
        while not self.stopping:
            try:
                sock, _ = listener.accept()
            except socket.timeout:
                continue
            except OSError:
                if self.stopping:
                    break
                time.sleep(ACCEPT_TICK)
                continue
            sock.settimeout(None)
            self.adopt(sock)

    def adopt(self, sock: socket.socket, buffered: bytes = b"") -> Optional[Link]:
        """A connection accepted elsewhere -- its first bytes read already (`buffered`), by what told it apart from a
        protocol of another kind -- served as one accepted here: its Link, or None where it is refused (the server
        full, or stopping: closed)."""
        link: Optional[Link] = None
        with self._lock:
            full = len(self.links) >= self.max_connections or self.stopping
            if not full:
                link = Link(sock, requests=self._incoming, closed=self._closed, name=self.name,
                            body_limit=self.body_limit, buffered=buffered)
                link.data["pending"] = {}
                self.links.add(link)
                self.stats["connections"] += 1
        if link is None:
            sock.close()
            return None
        link.start()
        return link

    def incoming(self, link: Any, header: Header, body: bytes) -> None:
        """A message read on a connection of another's making -- one told apart from frames elsewhere, which speaks
        another protocol (the context service's clients of before did, until step 22.5b; the tests' lines do) --
        handled as one read on a connection of its own:
        `link` has what a Link has of it (`send`, `close`, `closed`, `data`: its hello, said for it)."""
        link.data.setdefault("pending", {})
        self._incoming(link, header, body)

    def ended(self, link: Any) -> None:
        """Such a connection ended: its requests told their client hung up."""
        self._closed(link)

    def _closed(self, link: Link) -> None:
        with self._lock:
            self.links.discard(link)
        pending: Dict[Any, Request] = link.data.get("pending", {})
        for request in list(pending.values()):
            request.stop("hung up")
        if self.on_closed is not None:
            try:
                self.on_closed(link)
            except Exception:  # noqa: BLE001 - a connection's end is never in the way of the others'
                pass

    # -- what a connection asks

    def hello(self) -> Dict[str, Any]:
        """This server's hello, as a client is answered it."""
        out: Dict[str, Any] = {"protocol": frames.PROTOCOL, "pid": os.getpid(), **self.extra}
        if self.interface is not None:
            out.update(interface=self.interface.name, version=self.interface.version)
        return out

    def refusal(self, said: Dict[str, Any]) -> Optional[str]:
        """Why a client's hello is refused (the same words both sides), or None."""
        mine = self.hello()
        if said.get("protocol") != frames.PROTOCOL:
            return (f"the server at {self.path} (pid {mine['pid']}) speaks rpc protocol {frames.PROTOCOL}, its client "
                    f"protocol {said.get('protocol')!r}: they refuse each other")
        if self.interface is None:
            return None
        if said.get("interface") not in (None, self.interface.name):
            return f"the server at {self.path} serves {self.interface.name}, not {said.get('interface')}"
        if said.get("version") is not None and not compatible(self.interface.version, str(said["version"])):
            return (f"the server at {self.path} (pid {mine['pid']}) serves {self.interface.name} "
                    f"{self.interface.version}, its client speaks {said['version']}: they refuse each other (a server "
                    f"serves the same major, its minor or older)")
        return None

    def _incoming(self, link: Link, header: Header, body: bytes) -> None:
        pending: Dict[Any, Request] = link.data["pending"]
        if "cancel" in header:
            request = pending.get(header["cancel"])
            if request is not None:
                request.stop("cancelled")
            return
        rid, op = header.get("id"), header.get("op")
        if op == "hello":
            self._hello(link, rid, body)
            return
        if "hello" not in link.data:
            link.send({"id": rid, **Mismatch("no hello: a connection's first request is its hello").header()})
            link.close("no hello")
            return
        if op == "ping":
            link.send({"id": rid}, frames.dumps(dict(self.hello(), pong=True)))
            return
        key, lane = header.get("key"), header.get("lane")
        if not isinstance(op, str) or not (key is None or isinstance(key, str)) or \
                not (lane is None or isinstance(lane, str)):
            if not header.get("tell"):
                link.send({"id": rid, **Invalid("a request's op, key and lane are text").header()})
            return
        if self.stopping:
            self.stats["refused"] += 1
            if not header.get("tell"):
                link.send({"id": rid, **Unavailable(f"the server at {self.path} is stopping").header()})
            return
        caller = link.data.get("caller")
        if link.data.get("relay"):
            try:
                caller = self._relayed(link, header.get("caller"))
            except Error as exc:
                if not header.get("tell"):
                    link.send({"id": rid, **exc.header()})
                return
        request = Request(link, header, body, caller)
        pending[rid] = request
        self.stats["requests"] += 1
        if link.closed.is_set():
            request.stop("hung up")
        if op in self.inline:
            self.answerer.run(request)              # (on this connection's reading thread: its handler never waits)
            return
        self.lanes.submit(request)

    def _hello(self, link: Link, rid: Any, body: bytes) -> None:
        try:
            given: Any = frames.loads(body) if body else {}
            if not isinstance(given, dict):
                raise Mismatch("a hello is an object")
            said = cast(Dict[str, Any], given)
            why = self.refusal(said)
            if why:
                raise Mismatch(why, {"server": self.hello()})
            if said.get("relay") and self.relays:
                link.data["relay"], link.data["callers"] = True, {}
            else:
                link.data["caller"] = self.caller(said, link)
        except (Error, ValueError) as exc:
            link.send({"id": rid, **failure(exc if isinstance(exc, Error) else Mismatch(str(exc)))})
            link.close("refused at its hello")
            return
        link.data["hello"] = said
        link.send({"id": rid}, frames.dumps(self.hello()))

    def _relayed(self, link: Link, said: Any) -> Optional[str]:
        """The caller a relay's request is from (its header's "caller": the hello its own client said), as the server's
        `caller` makes it of that hello -- once a relay and caller."""
        callers: Dict[Any, Optional[str]] = link.data["callers"]
        if said not in callers:
            hello: Dict[str, Any] = {k: v for k, v in link.data["hello"].items() if k != "relay"}
            if said is not None:
                hello["caller"] = said
            callers[said] = self.caller(hello, link)
        return callers[said]

    def _done(self, request: Request) -> None:
        pending: Dict[Any, Request] = request.link.data.get("pending", {})
        if pending.get(request.id) is request:
            del pending[request.id]

    # -- what runs

    def running(self, lane: Hashable) -> Optional[Request]:
        """The request being answered in `lane` now, if one is."""
        return self.lanes.running(lane)

    def pending(self) -> int:
        """How many requests read are not answered yet."""
        return len(self._pending())

    def _pending(self) -> List[Request]:
        with self._lock:
            links = list(self.links)
        return [r for link in links for r in list(cast(Dict[Any, Request], link.data.get("pending", {})).values())]

    def _feed(self, request: Request) -> bool:
        op = self.answerer.op(request.op)
        return bool(op is not None and op.feed)

    def wait(self, timeout: Optional[float] = None) -> bool:
        """Until it has stopped (`timeout` seconds at most): whether it has."""
        return self.stopped.wait(timeout)

    def stop(self, wait: float = STOP_WAIT, feeds: bool = True) -> None:
        """Stopped gracefully (module doc): each request read told to end (`ending`) and answered, `wait` seconds at
        most -- `feeds` False: a feed (an op the interface declares one) ended at once, its client told it ended, not
        waited for (one that never ends: a feed of changes)."""
        with self._lock:
            if self.stopping:
                already = True
            else:
                self.stopping, already = True, False
        if already:
            self.stopped.wait(wait + 1.0)
            return
        listener = self.listener
        if listener is not None:
            try:
                listener.close()
            except OSError:
                pass
        if not self.gone():
            try:
                os.unlink(self.path)
            except OSError:
                pass
        for request in self._pending():
            request._end = True                     # pyright: ignore[reportPrivateUsage]
            if not feeds and self._feed(request):
                request.stop("the server stopped")

        def waited() -> bool:
            return any(feeds or not self._feed(r) for r in self._pending())
        end = time.monotonic() + wait
        while time.monotonic() < end and (waited() or feeds and not self.lanes.idle()):
            time.sleep(0.01)
        with self._lock:
            links = list(self.links)
        for link in links:
            link.close("the server stopped")
        self.threads.close()
        self.stopped.set()


def serve(path: str, interface: Optional[Interface], handlers: Handlers, **options: Any) -> Server:
    """`handlers` serving `interface` on the Unix socket `path` (made 0600; one there already replaced), started.
    Options: Server's (lanes, caller, hello, check_answers, linger, body_limit, max_connections, thread_end,
    relays, check_args -- False: a request's arguments handed on as they came, unchecked, no default put in -- name)."""
    return Server(path, interface, handlers, **options).start()
