"""The context service (lighthouse/agents/context/ops.py) in a test's own process, as the context side's tests ask it -- as
they asked ag's server over stdio before step 22.2: requests as the JSON lines of before (`{"id", "op", "gatherer",
...}`), answered as lines, in the ops' lanes -- the translation the service's front made of its clients of before for a
release (lighthouse/agents/context/legacy.py, gone since step 22.5b's full restart), kept here as the tests' own way to
ask the ops; and a hook's typed context client over a test's stand-in of before.

    server_for(factory=None)     Server: the ops of the test's home (the context side's paths.HOME), or of `factory`
    serve(server, lines, out)    each line a request, answered on `out` (text) as a line, in the ops' lanes; returns
                                 once every one is answered
    Server.answer(request)       one request of before answered at once, outside the lanes: its answer, with its id
    Typed                        a stand-in of before (its `request(op, body)`) that takes a hook's typed calls too
    Service(home).start()        the context service of a test's home, in processes of its own -- the home's log
                                 service and one worker on the home's context socket, as the agent service ensures it
                                 but for its pool and supervisor -- named in the environment (LIGHTHOUSE_CONTEXT_SOCKET,
                                 LIGHTHOUSE_HOME) for a hook's Context to find while it runs; `stop()` (twice: once)
    Requests(server)             a hook's context (calls/reach.py's Context) over a stand-in of before: each typed call
                                 made `request(op, body)` -- `group` named `gatherer`, what is None left out -- of
                                 `server`, or of the client `server.client(group)` (or `server(group)`) gives, one per
                                 group (`client(group)`, `by_group`)
"""

import inspect
import io
import itertools
import json
import os
import re
import signal
import socket
import subprocess
import sys
import threading
import time
from typing import Any, Callable, Dict, Optional, Tuple, cast

from lighthouse.agents.context import service
from lighthouse.utils import rpc
from lighthouse.utils.rpc import frames
from lighthouse.agents.context.ops import Ops
from lighthouse.core.services.process import Started


class Server(Ops):
    """The ops, with `answer` and `handle`: a request of before answered at once (module doc)."""

    def answer(self, request: Dict[str, Any], stopped: Optional[Callable[[], bool]] = None) -> Dict[str, Any]:
        return dict(self.handle(request), id=request.get("id"))

    def handle(self, request: Dict[str, Any], stopped: Optional[Callable[[], bool]] = None) -> Dict[str, Any]:
        header, body, now = request_of(json.dumps(request, ensure_ascii=False).encode("utf-8"))
        if now is not None:
            now.pop("id", None)
            return now
        assert header is not None and body is not None
        interface = service.interface()
        op = interface.ops.get(header["op"])
        if op is None:
            return {"error": f"no op {header['op']!r} in context"}
        try:
            args = interface.args(op, json.loads(body))
            got = getattr(self, header["op"])(**args)
        except Exception as exc:  # noqa: BLE001 - as the server answers it
            from lighthouse.utils.rpc import failure
            return {"error": words(failure(exc))}
        return got if isinstance(got, dict) else {}


# ---------------------------------------------------------------- the lines of before (legacy.py's, for the tests)

#: A request as the clients of before write it, id, op and group first (ag_client.py's, ag_client.ts's): its head
#: rewritten -- `"id": n, "op": "x", "gatherer": "g"` to `"group": "g"` -- the rest passed on unread.
HEAD = re.compile(rb'^\{\s*"id"\s*:\s*(-?\d+)\s*,\s*"op"\s*:\s*"([A-Za-z_]+)"\s*,\s*"gatherer"\s*:\s*'
                  rb'("(?:[^"\\]|\\.)*")\s*(?=[,}])')
CHUNK = 1 << 18
HUB = "home"                       # the change feed's key (context.json's `follow` and `changed`)
#: What a `changed` of before says: told on as it came.
CHANGE_KEYS = ("v", "group", "what", "properties", "row", "at")
HELLO = {"protocol": frames.PROTOCOL, "lines": True}


def request_of(line: bytes) -> Tuple[Optional[Dict[str, Any]], Optional[bytes], Optional[Dict[str, Any]]]:
    """A line of before as a request of the protocol's: (its header -- `op`, `key`, the client's `id` as `theirs`,
    `tell` -- its body), or what to answer at once instead (third: a ping, a line that is not one, no group)."""
    found = HEAD.match(line)
    if found:
        theirs, op, group = int(found.group(1)), found.group(2).decode(), found.group(3)
        if op == "ping":
            return None, None, {"id": theirs, "pong": True}
        try:
            key: Any = json.loads(group)
        except ValueError:
            key = None
        if isinstance(key, str) and key:
            return {"op": op, "key": key, "theirs": theirs}, b'{"group":' + group + line[found.end():], None
    try:
        parsed: Any = json.loads(line)
    except ValueError as exc:
        return None, None, {"id": None, "error": f"not JSON: {exc}"}
    if not isinstance(parsed, dict):
        return None, None, {"id": None, "error": "not an object"}
    request = cast(Dict[str, Any], parsed)
    theirs, op = request.pop("id", None), request.pop("op", None)
    if op == "ping":
        return None, None, {"id": theirs, "pong": True}
    if op == "follow":
        return {"op": "follow", "key": HUB, "theirs": theirs}, frames.dumps({"hub": HUB}), None
    if op == "changed":
        said = {k: request[k] for k in CHANGE_KEYS if k in request and request[k] is not None}
        said.setdefault("what", "")
        return {"op": "changed", "key": HUB, "tell": True, "theirs": None}, frames.dumps(said), None
    group = request.pop("gatherer", None)
    if "group" not in request:
        request["group"] = group
    if not isinstance(request.get("group"), str) or not request["group"]:
        return None, None, {"id": theirs, "error": "no gatherer"}
    if not isinstance(op, str):
        return None, None, {"id": theirs, "error": f"no op {op!r}"}
    return {"op": op, "key": request["group"], "theirs": theirs}, frames.dumps(request), None


def words(header: frames.Header) -> str:
    """An error's words, as the server of before said them: an exception's type first."""
    message = str(header.get("message") or header.get("error") or "error")
    details: Any = header.get("details")
    raised = cast(Dict[str, Any], details).get("raised") if isinstance(details, dict) else None
    return f"{raised}: {message}" if raised else message


def line_of(theirs: Any, header: frames.Header, body: bytes) -> Optional[bytes]:
    """A message of the protocol's as the line of before that answers request `theirs` (None: none goes out)."""
    if "error" in header:
        return json.dumps({"id": theirs, "error": words(header)}, ensure_ascii=False).encode("utf-8")
    if header.get("feed"):
        return json.dumps({"id": theirs, "following": True}).encode()
    if header.get("item"):
        return b'{"changed":' + (body or b"null") + b"}"
    if header.get("end"):
        return None
    mark = b'"id":' + json.dumps(theirs).encode()
    if not body or body == b"{}" or body == b"null":
        return b"{" + mark + b"}"
    if body[:1] == b"{":
        return body[:-1] + b"," + mark + b"}"
    return b"{" + mark + b',"value":' + body + b"}"


class Lines:
    """One connection of lines (module doc): quacks as rpc's Link where its requests are handed on (`deliver(self,
    header, body)`: `send`, `close`, `closed`, `data`); `gone(self)` told once it has ended."""

    def __init__(self, sock: Optional[socket.socket], buffered: bytes,
                 deliver: Callable[["Lines", frames.Header, bytes], None], gone: Callable[[Any], None],
                 data: Optional[Dict[str, Any]] = None, name: str = "lines", out: Optional[Any] = None,
                 reader: Optional[Any] = None):
        self.sock, self.deliver, self.gone, self.name = sock, deliver, gone, name
        self.buf = bytearray(buffered)
        self.out, self.reader = out, reader            # (stdio: its streams, no socket)
        self.data: Dict[str, Any] = {"hello": dict(HELLO), "pending": {}, "own": {}, **(data or {})}
        self.closed = threading.Event()
        self.why = ""
        self.broken: Optional[Exception] = None          # what writing an answer raised (stdio: stdout gone)
        self._writing = threading.Lock()
        self._ids = itertools.count(1)
        self._theirs: Dict[int, Any] = {}               # its own id -> the client's
        self._lock = threading.Lock()

    def start(self) -> "Lines":
        threading.Thread(target=self.run, name=f"{self.name}-read", daemon=True).start()
        return self

    # -- reading

    def _fill(self) -> bool:
        if self.reader is not None:
            chunk = self.reader.read1(CHUNK) if hasattr(self.reader, "read1") else self.reader.read(CHUNK)
        elif self.sock is not None:
            chunk = self.sock.recv(CHUNK)
        else:
            chunk = b""
        if not chunk:
            return False
        self.buf += chunk
        return True

    def lines(self):
        start = 0
        while True:
            at = self.buf.find(b"\n", start)
            if at >= 0:
                line = bytes(self.buf[:at])
                del self.buf[:at + 1]
                start = 0
                yield line
                continue
            start = len(self.buf)
            if not self._fill():
                if self.buf.strip():
                    yield bytes(self.buf)
                return

    def run(self) -> None:
        why = "the client closed the connection"
        try:
            for raw in self.lines():
                raw = raw.strip()
                if raw:
                    self.take(raw)
                if self.broken is not None:
                    break
        except (OSError, ValueError) as exc:
            why = f"the connection broke: {exc}"
        finally:
            if self.out is not None:                    # stdin ended: what was read is still answered on stdout
                self.gone(self)
            else:
                self.close(why)

    def take(self, raw: bytes) -> None:
        header, body, now = request_of(raw)
        if now is not None:
            self.write(json.dumps(now, ensure_ascii=False).encode("utf-8"))
            return
        assert header is not None and body is not None
        own = next(self._ids)
        theirs = header.pop("theirs")
        if not header.get("tell"):
            with self._lock:
                self._theirs[own] = theirs
        header["id"] = own
        self.deliver(self, header, body)

    # -- writing: as rpc's Link

    def send(self, header: frames.Header, body: bytes = b"") -> None:
        own = header.get("id")
        last = not (header.get("feed") or header.get("item"))
        with self._lock:
            theirs = self._theirs.get(own) if isinstance(own, int) else None
            if last and isinstance(own, int):
                self._theirs.pop(own, None)
        line = line_of(theirs, header, body)
        if line is not None:
            self.write(line)

    def write(self, line: bytes) -> None:
        if self.closed.is_set():
            raise rpc.Lost(self.why or "the connection has ended")
        try:
            with self._writing:
                if self.out is not None:
                    self.out.write(line + b"\n")
                    self.out.flush()
                elif self.sock is not None:
                    self.sock.sendall(line + b"\n")
        except (OSError, ValueError) as exc:
            self.broken = self.broken or exc
            self.close(f"the connection broke: {exc}")
            raise rpc.Lost(self.why) from None

    def close(self, why: str = "closed") -> None:
        with self._lock:
            if self.closed.is_set():
                return
            self.closed.set()
            self.why = why
        if self.sock is not None:
            try:
                self.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                self.sock.close()
            except OSError:
                pass
        try:
            self.gone(self)
        except Exception:  # noqa: BLE001
            pass


def lines_server(factory: Optional[Callable[[str], Any]] = None, home: Optional[str] = None, own: bool = True,
           ops: Optional[Any] = None, environment: Optional[bool] = None) -> rpc.Server:
    """The context service's ops (or `ops`), in their lanes, as a server not listening (what `serve_stdio` and
    `serve_alone` hand their requests to). `own`: as service.py's `make`'s (False: a test's process)."""
    from lighthouse.agents.context import service
    from lighthouse.agents.context.ops import ContextLanes
    from lighthouse.agents.context.store import connection
    from lighthouse.core import home as homes
    from lighthouse.core.services.process import Started
    handlers: Any = ops if ops is not None else \
        service.make(Started(home or homes.lighthouse_home(), "", None), factory, own=own, environment=environment)
    lanes = ContextLanes(handlers, service.interface())
    made = rpc.Server("", service.interface(), handlers, lanes=lanes, name="context", thread_end=connection.release)
    handlers.served(made, lanes)
    return made


def serve_stdio(made: rpc.Server, reader: Any, out: Any) -> int:
    """The lines read of `reader` (stdin's bytes), answered on `out` (module doc), until it ends; then every request
    answered."""
    ended = threading.Event()
    conn = Lines(None, b"", made.incoming, lambda c: ended.set(), name="context-stdio", out=out, reader=reader)
    conn.run()
    end = time.monotonic() + 600.0
    while not made.lanes.idle() and time.monotonic() < end:
        time.sleep(0.005)
    made.threads.close()                               # (its threads' database connections let go of)
    while made.threads.alive and time.monotonic() < end:
        time.sleep(0.005)
    if conn.broken is not None:
        raise conn.broken                              # (stdout gone: its reader of before is)
    return 0



def server_for(factory: Optional[Callable[[str], Any]] = None) -> Server:
    from lighthouse.agents.context.ops import log_line
    made = service.make(Started(os.environ.get("LIGHTHOUSE_HOME") or "", "", None), factory, own=False)
    return Server(made.factory, log=log_line, describe=made.describe, sources=made.sources)


class _Out:
    def __init__(self, out: Any):
        self.out = out

    def write(self, data: bytes) -> None:
        self.out.write(data.decode("utf-8"))

    def flush(self) -> None:
        flush = getattr(self.out, "flush", None)
        if flush is not None:
            flush()


class _In:
    """`lines` read as stdin is, one at a time as each is asked for (a generator's may wait for what an answer does)."""

    def __init__(self, lines: Any):
        self.lines = iter(lines)

    def read1(self, n: int = -1) -> bytes:
        for line in self.lines:
            return (line + "\n").encode("utf-8")
        return b""


def serve(server: Ops, lines: Any, out: Any, linger: Any = None) -> None:
    """Each of `lines` (JSON text) a request of before, answered on `out` (module doc). What writing an answer raised
    (`out` broken) raised once every request read is answered."""
    serve_stdio(lines_server(ops=server), _In(lines), _Out(out))


#: The context service's ops (context.json's): what a stand-in of before takes as typed calls.
OPS = frozenset(service.interface().ops)


def _body(args: Dict[str, Any]) -> Tuple[Any, Dict[str, Any]]:
    """A typed call's arguments as the body of before: `group` named `gatherer`, what is None left out -- but `cwd`,
    which a model call's always carried."""
    group = args.pop("group", None)
    return group, {"gatherer": group, **{k: v for k, v in args.items() if v is not None or k == "cwd"}}


class Typed:
    """A stand-in of before that takes a hook's typed calls (module doc): each made its `request(op, body)`."""

    def __getattr__(self, op: str) -> Any:
        if op not in OPS:
            raise AttributeError(op)

        async def call(**args: Any) -> Any:
            _, body = _body(args)
            return await self.request(op, body)  # type: ignore[attr-defined]
        return call

    async def close(self) -> None:
        stop = getattr(type(self), "stop", None)
        if stop is not None:
            got = stop(self)
            if hasattr(got, "__await__"):
                await got


class Requests:
    """A hook's context over a stand-in of before (module doc)."""

    def __init__(self, server: Any):
        self.server = server
        self.by_group: Dict[str, Any] = {}

    def client(self, group: str) -> Any:
        if inspect.isclass(self.server) or inspect.isfunction(self.server):     # (group) -> a client: one a group
            if group not in self.by_group:
                self.by_group[group] = self.server(group)
            return self.by_group[group]
        return self.server.client(group) if hasattr(self.server, "client") else self.server

    def __getattr__(self, op: str) -> Any:
        if op not in OPS:
            raise AttributeError(op)

        async def call(**args: Any) -> Any:
            group, body = _body(args)
            return await self.client(group).request(op, body)
        return call

    async def close(self) -> None:
        made = inspect.isclass(self.server) or inspect.isfunction(self.server)
        for c in list(self.by_group.values()) if made else [self.server]:
            stop = getattr(c, "stop", None)
            if stop is not None:
                await stop()
        self.by_group.clear()


#: What a test sets to have its own context source found and run (tests/context/notice_source.py), passed on to the
#: service: where apps are found, and which of them are first party.
SOURCES_FOUND = ("LIGHTHOUSE_APPS_PATH", "LIGHTHOUSE_FIRST_PARTY_APPS")


class Service:
    """The context service of a test's home (module doc)."""

    def __init__(self, home: str):
        self.home = os.path.abspath(home)
        self.procs: list = []
        self.saved = {k: os.environ.get(k) for k in ("LIGHTHOUSE_HOME", service.ENV)}   # (what it sets, put back)

    def _start(self, argv: list, log: str) -> subprocess.Popen:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        env = {k: v for k, v in os.environ.items() if not k.startswith("LIGHTHOUSE_") or k in SOURCES_FOUND}
        env.update(LIGHTHOUSE_HOME=self.home, PYTHONPATH=root)
        os.makedirs(os.path.join(self.home, "logs"), exist_ok=True)
        with open(os.path.join(self.home, "logs", log), "ab") as out:
            proc = subprocess.Popen([sys.executable, "-P", "-m", *argv], env=env, stdout=out, stderr=out, cwd=root,
                                    start_new_session=True)
        self.procs.append(proc)
        return proc

    def start(self) -> "Service":
        from lighthouse.core import home as homes
        from lighthouse.core.clients import log as log_client
        from lighthouse.utils import rpc
        os.makedirs(homes.run(self.home, make=True), exist_ok=True)
        self._start(["lighthouse.core.log.service", "--home", self.home], "log-service.log")
        if not log_client.wait_for(homes.log_socket(self.home), 20):
            raise RuntimeError("the test's log service did not answer")
        path = homes.context_socket(self.home)
        proc = self._start([service.RUN, "--home", self.home, "--socket", path], "context.log")
        end = time.time() + 30
        while rpc.ping(path, 0.5) is None:
            if proc.poll() is not None or time.time() > end:
                raise RuntimeError("the test's context service did not answer")
            time.sleep(0.05)
        os.environ.update({"LIGHTHOUSE_HOME": self.home, service.ENV: path})
        return self

    def stop(self) -> None:
        for proc in reversed(self.procs):
            if proc.poll() is None:
                try:
                    os.killpg(proc.pid, signal.SIGTERM)
                    proc.wait(15)
                except (OSError, subprocess.TimeoutExpired):
                    pass
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                pass
            proc.wait()
        self.procs.clear()
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
