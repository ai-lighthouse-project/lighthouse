"""An app's backend, written with the `lighthouse` object (the interface's definition): a plain program that connects,
registers its handlers on the object, and runs -- over its stdin and stdout (lighthouse_interface's protocol.py), as the
platform starts it.

    from lighthouse_app import connect

    def setup(lighthouse):                               # what a test gives FakeLighthouse too
        @lighthouse.tools.handle("add")
        def add(here, args, caller):                  # here: lighthouse.at(the instance the call is on)
            here.events.insert([{"type": "notepad.added", "payload": {"text": args["text"]}}])
            here.panels.tell({"said": "kept"})
            return "kept"

    if __name__ == "__main__":
        lighthouse = connect()                           # the hello; the same object for every later connect()
        setup(lighthouse)
        lighthouse.run()                                 # served until the platform closes the connection
        ...                                           # (what follows: its cleanup)

Its manifest's command runs it: `["python", "-m", "notepad.backend"]`. A process the platform starts is marked
(NAME_ENV); importing lighthouse_app in it takes the protocol's stdin and stdout at once (`take_stdio`), so a print -- even
as a module is imported -- lands in the log; its children inherit neither the pipes nor the mark. `connect()` in a
process the platform did not start raises, saying so (test it with lighthouse_app.testing's FakeLighthouse).

The object (`Lighthouse`: `connect()`'s, or the one FakeLighthouse gives a setup function), each part a class of calls.py's
-- generated from the definition, each call a typed method -- and of parts.py's (its registrations, and the library's
own calls):

    lighthouse.at(instance)              the view bound to one instance (`Here`): the calls the panel's bound object has
                                      -- agents, events, tools, notices, docs, settings -- and the backend's panels.*,
                                      each `<part>.<what>(...)` as definition.CALLS names it, its parameters in order;
                                      and here.agents.tell(text, channel?) (a context_stream to its agents), and
                                      here.events.on(types, fn) (fn(here, event) for each as it comes)
    lighthouse.instances.list()          the app's open instances, in every group
    lighthouse.data.folder()             its own folder: <home>/apps/<name>/data; data.home() the home's (1.2)
    lighthouse.settings.get()            its [[settings]], as the user set them (1.2)
    lighthouse.events.on(types, fn)      fn(here, event) for each event of each open instance, as it comes (1.2)
    lighthouse.has("agents.interrupt")   whether the platform serves that call (its hello's list)
    lighthouse.app, lighthouse.label, lighthouse.protocol     its name and label; the protocol version the platform speaks
    lighthouse.run()                     its handlers served until the platform closes the connection

A call blocks until it is answered; its failure raises `Refused`, `NotFound`, `Gone`, `Invalid` (the interface's
errors.py), or a LighthouseError of another kind. A call answered by a stream (definition's `stream`: agents.states,
events.subscribe, docs.open) returns a `Stream`: iterate it, `close()` it when done.

The handlers, each mapped to one of definition.HANDLERS (REGISTERED), each called in a thread of its own -- each
registration also a decorator, giving back the function (`@lighthouse.tools.handle("add")`, `@lighthouse.agents.on_attached`,
`@lighthouse.requests.get("count")`):

    lighthouse.tools.handle(name, fn)          fn(here, args, caller) -> a ToolResult, or text, or JSON  ("tool")
    lighthouse.agents.on_attached(fn)          fn(here, channel)                                         ("attached")
    lighthouse.agents.on_detached(fn)          fn(here, channel)                                         ("detached")
    lighthouse.edits.guard(fn)                 fn(here, path, caller) -> why not, or None               ("guard")
    lighthouse.schedules.on(name, fn)          fn(due) -> seconds until a retry, or None                 ("scheduled")
    lighthouse.commands.handle(name, fn)       fn(target) -> the app's own answer (1.4: a command the
                                            user picked, on what: {point, ...})                       ("command")
    lighthouse.instances.on_open(fn)           fn(here, args) -> {title?, data?} or None                 ("open")
    lighthouse.instances.on_close(fn)          fn(here)                                                  ("close")
    lighthouse.instances.on_sleep(fn)          fn(here)                                                  ("sleep")
    lighthouse.instances.on_show(fn)           fn(here, link): the user asked to see it (1.8: a connected
                                            app with a window of its own)                             ("show")
    lighthouse.instances.on_folded(fn)         fn(here, was, title)                                      ("folded")
    lighthouse.requests.get(path, fn)          fn(here, query, **values) -> JSON, or a Response; .post(path, fn):
                                            fn(here, body, **values) (raw=True: the body's bytes); .route(method,
                                            path, fn): "notes/<n>" a segment, "<rest...>" the rest; LighthouseErrors
                                            answered by kind                                          ("request")
    lighthouse.requests.handle(fn)             fn(here or None, Request) -> a Response (or text, JSON,
                                            bytes), for what no route takes; Response.events / .chunks /
                                            .stream (frames): a stream; Response.file_at: a file the
                                            platform serves, ranges too                              ("request")
    lighthouse.panels.on_open(fn)              fn(here, panel): a panel of the instance connected        ("panel_opened")
    lighthouse.panels.on_close(fn)             fn(here, panel): that panel gone                           ("panel_closed")
    lighthouse.settings.on_change(fn)          fn(settings): the user changed its settings               ("settings_changed")
    lighthouse.native.on_link(fn)              fn(link) -> what takes each message (text; None: the end)
                                            from the desktop app, or None to decline it               ("native")
    lighthouse.takes_over(fn)                  fn(instance) -> how much it wants an instance of an app
                                            its manifest `replaces`                                   ("takes_over")

A handler's call arriving before `lighthouse.run()` (a setup function's: before it has returned) waits for it: what the
program registers first is all there. A handler that raises a LighthouseError answers with it (a tool's reaches its agent
as an error result); any other exception too, as an error of kind "error", its traceback in the app's log (stderr).

The app's clock is held behind the computer's when CLOCK_ENV says by how much (a test harness's fixed clock): as
lighthouse_app is imported in a process the platform started, before the app's own modules take time.time. The protocol's stdout is its own: once it has the real one, file descriptor 1 is the log (stderr), and `sys.stdout`
with it, so a stray print -- the app's, a library's, a child process's -- lands in the log rather than in the protocol.
Its stdin is the protocol's alone too (fd 0 is then /dev/null). Standard library only."""

import json
import os
import queue
import sys
import threading
import traceback
from dataclasses import asdict, dataclass, field, fields, replace
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple, Union, overload

from lighthouse_interface import definition, frames
from lighthouse_interface.errors import LighthouseError, Gone, Invalid, NotFound, Refused
from lighthouse_interface.protocol import APP, VERSION, Connection, Incoming, Stream, Streamed, refusal

from . import calls, parts

__version__ = "0.1.0"
LIBRARY = f"lighthouse_app {__version__}"
#: The calls of the unbound object: what is the app's, not one instance's (calls.py's, from the definition).
UNBOUND = calls.UNBOUND
#: Each registration on the object, and the handler of definition.HANDLERS it is.
REGISTERED = {
    "tools.handle": "tool", "agents.on_attached": "attached", "agents.on_detached": "detached",
    "edits.guard": "guard", "schedules.on": "scheduled", "instances.on_open": "open", "instances.on_close": "close",
    "instances.on_sleep": "sleep", "instances.on_folded": "folded", "requests.handle": "request",
    "native.on_link": "native", "takes_over": "takes_over", "panels.on_open": "panel_opened",
    "panels.on_close": "panel_closed", "settings.on_change": "settings_changed", "commands.handle": "command",
    "instances.on_show": "show",
}
#: The handlers of definition.HANDLERS the library answers itself, no registration of the app's: (step 28, C4b) a
#: connected app's panel's files, from the folder beside its app.toml (dial.py's `panel_file`).
ANSWERED = ("panel_file",)
#: A route's failure, by its kind, as the status the panel's request is answered with ({"error": kind, "message"}).
STATUS = {"invalid": 400, "refused": 403, "not_found": 404, "busy": 409}
#: What the platform puts in a request's query itself, left out of what a GET route is given.
HOST_QUERY = ("_here", "_panel", "gatherer", "instance")
NAME_ENV = "LIGHTHOUSE_APP"          # the app's name, which the platform starts it with
#: Seconds the app's clock is behind the computer's: a test harness's fixed clock (lighthouse.testing.serve,
#: whose platform runs at its test home's time), which an app's process started by that platform keeps too.
CLOCK_ENV = "LIGHTHOUSE_CLOCK_BEHIND"


# ---------------------------------------------------------------- what handlers are given and answer


@dataclass(frozen=True)
class Instance:
    """One opened copy of the app: `id` the platform's, `gatherer` its group, `folder` what it works on (an app with
    one per folder); `title` and `data` the app's own (what `on_open` sets); `name` what the user called it."""
    id: str
    app: str = ""
    gatherer: str = ""
    folder: Optional[str] = None
    title: str = ""
    data: Dict[str, Any] = field(default_factory=dict)
    name: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: Any) -> "Instance":
        if isinstance(d, Instance):
            return d
        if not isinstance(d, dict) or not isinstance(d.get("id"), str):
            raise Invalid(f"not an instance: {str(d)[:120]}")
        return cls(id=d["id"], app=str(d.get("app") or ""), gatherer=str(d.get("gatherer") or ""),
                   folder=d.get("folder"), title=str(d.get("title") or ""), data=dict(d.get("data") or {}),
                   name=str(d.get("name") or ""))


@dataclass(frozen=True)
class Caller:
    """Who made a tool call: an agent, `agent` (its group, harness, the folder it works in); or the user, from the
    app's panel (`agent` None) -- `panel` (1.2) that panel's id, as panels.on_open gave it, where it says; or (1.32)
    another app of the group, as itself (its apps.call): `app` its name and `app_instance` the instance of it that
    called, `agent` None. As a field,
    the agent is `channel`, its name before; on the wire (1.25) `agent` and `channel` alike (DESIGN.md, "Agent, not
    actor")."""
    channel: Optional[str] = None
    gatherer: Optional[str] = None
    harness: Optional[str] = None
    folder: Optional[str] = None
    panel: Optional[str] = None
    call: Optional[str] = None              # (1.14) this call's id while it is answered: the coordinate calls' `call`
    app: Optional[str] = None               # (1.32) the app that called as itself (apps.call), no agent
    app_instance: Optional[str] = None      # (1.32) and the instance of it that called
    #: (2026-12-10) set once the platform cancels this call -- its agent's harness stopped waiting for it (Esc, a call it
    #: had moved to the background stopped): a handler that waits looks at it and ends early. The app's own, never sent
    #: (to_dict leaves it out); None where no platform's request gives one (a Caller made by hand).
    cancelled: Optional[threading.Event] = field(default=None, compare=False, repr=False)

    @property
    def agent(self) -> Optional[str]:
        """The agent that made the call (None: the user, from the app's panel; or, `app` said, another app)."""
        return self.channel

    def to_dict(self) -> dict:
        d = {f.name: getattr(self, f.name) for f in fields(self) if f.name != "cancelled"}
        d = {"channel": d.pop("channel"), "agent": self.channel, **d}   # (1.25) the agent both ways, as the platform's
        if d.get("panel") is None:
            d.pop("panel", None)                  # (a caller from no panel says nothing of one, as before 1.2)
        if d.get("call") is None:
            d.pop("call", None)                   # (nor one with no call's id, as before 1.14)
        if d.get("app") is None:
            d.pop("app", None)                    # (nor one no app made, as before 1.32)
            d.pop("app_instance", None)
        return d

    @classmethod
    def from_dict(cls, d: Any) -> "Caller":
        d = d if isinstance(d, dict) else {}
        return cls(channel=d.get("agent") or d.get("channel"), gatherer=d.get("gatherer"), harness=d.get("harness"),
                   folder=d.get("folder"), panel=d.get("panel"), call=d.get("call"), app=d.get("app"),
                   app_instance=d.get("app_instance"))


@dataclass
class ToolResult:
    """A tool call's answer, as MCP's `tools/call` gives one: content items, and whether the agent should read it as
    an error."""
    content: List[dict]
    is_error: bool = False

    @classmethod
    def text(cls, text: str) -> "ToolResult":
        return cls([{"type": "text", "text": text}])

    @classmethod
    def error(cls, text: str) -> "ToolResult":
        return cls([{"type": "text", "text": text}], is_error=True)

    @classmethod
    def json(cls, value: Any) -> "ToolResult":
        return cls([{"type": "text", "text": json.dumps(value, ensure_ascii=False, indent=1)}])

    @classmethod
    def image(cls, data: bytes, mime_type: str = "image/png") -> "ToolResult":
        import base64                                   # MCP's own form: base64 in the content
        return cls([{"type": "image", "data": base64.b64encode(data).decode("ascii"), "mimeType": mime_type}])

    @classmethod
    def of(cls, got: Any) -> "ToolResult":
        """What a tool handler returned, as a result: a ToolResult; MCP's {content, isError}; text; None ("done");
        anything else JSON."""
        if isinstance(got, ToolResult):
            return got
        if isinstance(got, dict) and isinstance(got.get("content"), list):
            return cls(list(got["content"]), bool(got.get("isError", False)))
        if isinstance(got, str):
            return cls.text(got)
        if got is None:
            return cls.text("done")
        return cls.json(got)

    def to_dict(self) -> dict:
        return {"content": self.content, "isError": self.is_error}


@dataclass
class Request:
    """A request its panel made of the backend (/api/<path> on the app's origin): `query` holds the platform's own
    `_here` -- "1" when the page asking is on the platform's machine; `panel` (1.2), the panel that asked, its id as
    panels.on_open gave it (None: a request that names none -- a URL in an <img>, a link)."""
    method: str
    path: str
    query: Dict[str, str] = field(default_factory=dict)
    body: bytes = b""
    panel: Optional[str] = None

    def json(self) -> Any:
        return json.loads(self.body or b"null")

    def text(self) -> str:
        return (self.body or b"").decode("utf-8", "replace")


class _StreamOrItems:
    """`Response.stream`: on the class, the factory of a response that is a stream of frames (`Response.stream(items)`,
    1.2); on a response, its items when it is streamed (any kind: events, chunks, frames), else None."""

    @overload
    def __get__(self, obj: None, cls: type) -> Callable[..., "Response"]: ...

    @overload
    def __get__(self, obj: "Response", cls: type) -> Optional[Iterable[Any]]: ...

    def __get__(self, obj: Any, cls: Any = None) -> Any:
        if obj is None:
            return _frames_of.__get__(cls, type(cls))
        return obj.__dict__.get("_stream")

    def __set__(self, obj: "Response", value: Optional[Iterable[Any]]) -> None:
        obj.__dict__["_stream"] = value


def _frames_of(cls: type, items: Iterable[Any], status: int = 200,
               headers: Optional[Dict[str, str]] = None) -> "Response":
    """A stream of frames to the panel (its `lighthouse.stream(path)`), until the items end: each item (head, data) -- a
    JSON object and bytes, or None -- or a head alone. The platform frames them (the interface's frames.py); the panel
    reads each {head, data} as it comes, over a connection of its own (never its panel's calls'). Protocol 1.2."""
    return cls(status, b"", {"Content-Type": definition.FRAMES, **(headers or {})}, items)


class _JsonOrParsed:
    """`Response.json`: on the class, the factory of a JSON answer (`Response.json(value, status)`); on a response, its
    body read as JSON (`fake.request(...).json()`, as a test reads one)."""

    def __get__(self, obj: Any, cls: Any = None) -> Any:
        if obj is None:
            return _json_of.__get__(cls, type(cls))
        return lambda: json.loads(obj.body or b"null")


def _json_of(cls: type, value: Any, status: int = 200) -> "Response":
    """`value` as JSON, its status `status`."""
    return cls(status, json.dumps(value).encode(), {"Content-Type": "application/json"})


class Response:
    """The answer to a panel's request: a status, a body, headers -- or a stream (`events`: server-sent events, each
    item (name, JSON value); `chunks`: a body sent as each piece of bytes comes, a screen's frames say; `stream`
    (1.2): frames, each {head, data}), relayed to the panel as it comes -- or a file on disk (`file_at`), which the
    platform serves itself, in the ranges asked for."""

    stream = _StreamOrItems()

    def __init__(self, status: int = 200, body: bytes = b"", headers: Optional[Dict[str, str]] = None,
                 stream: Optional[Iterable[Any]] = None, file: Optional[Dict[str, Any]] = None):
        self.status, self.body, self.headers = status, body, dict(headers or {})
        self.stream = stream
        self.file = file                        # file_at's: {path, type, name, download, root}

    def __repr__(self) -> str:
        return f"<Response {self.status} {self.headers.get('Content-Type', '')}>"

    def __eq__(self, other: Any) -> bool:
        return isinstance(other, Response) and (self.status, self.body, self.headers, self.stream, self.file) == \
            (other.status, other.body, other.headers, other.stream, other.file)

    json = _JsonOrParsed()

    @classmethod
    def text(cls, text: str, status: int = 200, media_type: str = "text/plain; charset=utf-8") -> "Response":
        return cls(status, text.encode("utf-8"), {"Content-Type": media_type})

    @classmethod
    def error(cls, kind: str, message: str, status: Optional[int] = None) -> "Response":
        """A refusal as a route answers one: {"error": kind, "message"}, its status by kind (STATUS; else 500)."""
        return cls.json({"error": kind, "message": message}, status or STATUS.get(kind, 500))

    @classmethod
    def events(cls, items: Iterable[Any], headers: Optional[Dict[str, str]] = None) -> "Response":
        """Server-sent events, each item (name, value) or {"event", "data"}, until the items end."""
        return cls(200, b"", {"Content-Type": "text/event-stream", **(headers or {})}, items)

    @classmethod
    def chunks(cls, items: Iterable[bytes], media_type: str = "application/octet-stream", status: int = 200,
               headers: Optional[Dict[str, str]] = None) -> "Response":
        """A body sent piece by piece, each item bytes, until the items end."""
        return cls(status, b"", {"Content-Type": media_type, **(headers or {})}, items)

    @classmethod
    def file_at(cls, path: str, media_type: str = "", filename: str = "", download: bool = False,
                headers: Optional[Dict[str, str]] = None, root: Optional[str] = None) -> "Response":
        """The file at `path` (absolute), served by the platform from disk -- in the ranges the page asks for (a video it
        seeks in, a large PDF), never through the app's stdout -- as `media_type` (guessed from its name when not
        given), inline, or (`download`) to be saved as `filename`. The platform serves only a regular file under the
        folders the app may serve: its data folder (`lighthouse.data.folder()`), the instance's folder, the app's own
        folder; or, for an app asking `docs`, one under `root` (absolute), as the shared files reach it. Any other is
        refused (403); none there, 404. Protocol 1.1."""
        return cls(200, b"", dict(headers or {}), None, {"path": str(path), "type": media_type or "",
                                                         "name": filename or "", "download": bool(download),
                                                         **({"root": str(root)} if root else {})})

    @classmethod
    def of(cls, got: Any) -> "Response":
        """What a request handler returned, as a response: a Response; text; bytes; None (404); anything else JSON."""
        if isinstance(got, Response):
            return got
        if got is None:
            return cls(404, b"not found")
        if isinstance(got, str):
            return cls.text(got)
        if isinstance(got, (bytes, bytearray)):
            return cls(200, bytes(got), {"Content-Type": "application/octet-stream"})
        return cls.json(got)

    def _kind(self) -> str:
        return next((v.split(";")[0].strip() for k, v in self.headers.items() if k.lower() == "content-type"), "")

    def is_events(self) -> bool:
        return self._kind() == "text/event-stream"

    def is_frames(self) -> bool:
        """Whether it is a stream of frames (Response.stream)."""
        return self._kind() == definition.FRAMES


class Link:
    """The desktop app's link, given to `native.on_link`'s handler: `send(text)` a message to it (CDP, JSON text);
    `close()` the link ended from the app's side."""

    def __init__(self) -> None:
        self._out: "queue.Queue" = queue.Queue()
        self.closed = threading.Event()

    def send(self, text: str) -> None:
        if self.closed.is_set():
            raise Gone("the desktop app's link is closed")
        self._out.put(text)

    def close(self) -> None:
        if not self.closed.is_set():
            self.closed.set()
            self._out.put(None)

    def _items(self):
        while True:
            got = self._out.get()
            if got is None:
                return
            yield got


# ---------------------------------------------------------------- the object


class Here(calls.HereParts):
    """The object bound to one instance (`lighthouse.at(instance)`): `instance`, and each call of definition.CALLS for it
    (`here.agents.send(channel, text)`, `here.events.insert(events)`, `here.panels.tell(message)`, ...) -- calls.py's
    Here<Part> classes -- and the library's own: `here.agents.tell(text)`, `here.events.on(types, fn)`."""

    def __init__(self, session: "Session", instance: Instance):
        self.instance = instance
        self.lighthouse = session.lighthouse
        self._session = session                  # (lighthouse_app.system's `at`: the system tier's calls, apart)
        self._make_parts(session, instance)

    def __repr__(self) -> str:
        return f"<lighthouse.at({self.instance.id})>"


class Lighthouse(calls.LighthouseParts):
    """The `lighthouse` object an app's backend is given (module doc): calls.py's Lighthouse<Part> classes -- the app's own
    calls and the handlers it registers -- and `at`, `has`, `takes_over`."""

    def __init__(self, session: "Session"):
        self._session = session
        self.app = session.name
        self.label = session.label
        self.protocol = str(session.peer.get("protocol") or "")
        self._calls = frozenset(str(c) for c in session.peer.get("calls") or ())
        self._make_parts(session, None)

    def at(self, instance: Union[Instance, dict, str]) -> Here:
        """The object bound to `instance`: an Instance, its dict, or its id (one of `instances.list()`)."""
        if isinstance(instance, str):
            got = next((i for i in self.instances.list() if i.get("id") == instance), None)
            if got is None:
                raise NotFound(f"{instance}: no open instance of {self.app}")
            instance = got
        return Here(self._session, Instance.from_dict(instance))

    def has(self, call: str) -> bool:
        """Whether the platform serves `call` (its hello's list): a newer call, on an older platform, it may not."""
        return call in self._calls

    @property
    def connected(self) -> bool:
        """Whether it is connected to Lighthouse now: an app Lighthouse did not start (step 28) may not be -- its calls then
        fail Gone ("not connected"), and it connects again by itself."""
        return self._session.up()

    def close(self) -> None:
        """An app Lighthouse did not start: its connection closed and not made again, so `run()` returns. (One Lighthouse
        started ends when the platform closes its connection.)"""
        s = self._session
        if s.clock is not None:
            s.clock.close()
        if s.dialer is not None:
            s.dialer.close()
        if s.conn is not None:
            s.conn.close()

    def takes_over(self, fn: Callable[[Instance], int]) -> Callable:
        """fn(instance): an instance of an app its manifest `replaces` (that app gone) -> how much it wants it (0: not
        at all; the default, 1). A decorator too."""
        self._session.register("takes_over", fn)
        return fn

    def run(self) -> None:
        """Its handlers served -- those it registered; a call that came before now, waiting for it, answered first --
        until the platform closes the connection (or the platform goes): then it returns, and what follows it in the
        program is its cleanup. An app Lighthouse did not start (step 28) runs on through lost connections, connecting
        again, until `close()` (or Lighthouse refuses it)."""
        s = self._session
        s.started.set()
        if s.dialer is not None:
            if s.clock is not None:
                s.clock.start()                          # (its handlers registered: its schedules run from now)
            while not s.dialer.stopped.wait(1.0):
                pass
            if s.clock is not None:
                s.clock.close()
            if s.conn is not None:
                s.conn.close()
        elif s.conn is not None:
            s.conn.wait()
        with s.lock:
            followers, each = list(s.followers), list(s.each)
        for f in (*followers, *each):
            f.close()


# ---------------------------------------------------------------- serving the platform


class Session:
    """An app connected: its connection, its handlers, and the object (`lighthouse`)."""

    def __init__(self, name: str):
        self.name = name
        self.label = name
        self.conn: Optional[Connection] = None
        self.peer: dict = {}
        self.lighthouse: Optional[Lighthouse] = None
        self.handlers: Dict[str, Any] = {"tool": {}, "scheduled": {}, "command": {}}
        self.routes: List[parts.Route] = []                  # requests.route's, in the order registered
        self.followers: List[parts.Follower] = []            # events.on's, each one instance's
        self.each: List[parts.Each] = []                     # lighthouse.events.on's: each open instance followed
        self.lock = threading.RLock()
        self.started = threading.Event()
        self.failed: Optional[BaseException] = None
        self.timeout: Optional[float] = None             # how long a call waits for its answer (None: as long as it
                                                         # takes; the connection's end fails it)
        self.dialer: Any = None                          # (step 28) an app Lighthouse did not start: its connections
        self.redials = False                             # ... made again once lost: its followers wait for them
        self.last_instance = ""                          # the instance it last heard of, named on connecting again
        self.clock: Any = None                           # (step 28, C4) its own schedules' clock (clock.py)
        self.panel: Optional[Tuple[str, Dict[str, Any]]] = None  # (C4b) its app.toml's folder and data: its
                                                         # panel's files, asked of it (`panel_file`)

    def register(self, handler: str, fn: Callable, key: Optional[str] = None) -> None:
        if key is None:
            self.handlers[handler] = fn
        else:
            self.handlers[handler][key] = fn

    def call(self, name: str, args: dict) -> Any:
        if self.conn is None:
            raise Gone(f"{name}: not connected")
        return self.conn.request(name, args, self.timeout)

    def up(self) -> bool:
        """Whether its connection to the platform is up."""
        return self.conn is not None and not self.conn.closed.is_set()

    def reattached(self, peer: dict) -> None:
        """The platform attached again (the protocol's reattach: its calls waiting failed, its streams ended, its hello
        said again): what its new hello says kept -- its calls, its protocol -- and its handlers and followers as they
        were (each follower subscribes again, its stream ended, from where it was)."""
        self.peer = peer
        self.label = str(peer.get("label") or "") or self.label
        g = self.lighthouse
        if g is not None:
            g.label, g.protocol = self.label, str(peer.get("protocol") or "")
            g._calls = frozenset(str(c) for c in peer.get("calls") or ())

    def at(self, d: Any) -> Here:
        here = Here(self, Instance.from_dict(d))
        self._seen(here.instance)
        return here

    def _seen(self, instance: Instance) -> None:
        """An instance the app learnt of (a handler's call named it): followed by each `lighthouse.events.on`."""
        self.last_instance = instance.id
        with self.lock:
            each = list(self.each)
        for e in each:
            e.seen(instance)

    def _gone(self, instance_id: str) -> None:
        """An instance closed: nothing of it followed any more."""
        with self.lock:
            fs = [f for f in self.followers if f.instance.id == instance_id]
            each = list(self.each)
        for f in fs:
            f.close()
        for e in each:
            e.gone(instance_id)

    def serve(self, call: str, args: dict, incoming: Incoming) -> Any:
        """A handler of definition.HANDLERS, called by the platform (module doc)."""
        self.started.wait()
        if self.failed is not None:
            raise Gone(f"{self.name} failed to start: {self.failed}")
        h = self.handlers
        if call == "tool":
            fn = h["tool"].get(str(args.get("tool") or ""))
            if fn is None:
                raise NotFound(f"{args.get('tool')}: not a tool of {self.name}'s backend")
            caller = replace(Caller.from_dict(args.get("caller")), cancelled=incoming.cancelled)   # (2026-12-10)
            got = fn(self.at(args.get("instance")), dict(args.get("args") or {}), caller)
            return ToolResult.of(got).to_dict()
        if call == "open":
            inst = Instance.from_dict(args.get("instance"))
            fn = h.get("open")
            got = fn(Here(self, inst), dict(args.get("args") or {})) if fn else None
            if isinstance(got, Instance):
                inst = got
            elif isinstance(got, dict):
                inst = Instance(**{**inst.to_dict(), **{k: v for k, v in got.items() if k in ("title", "data")}})
            elif got is not None:
                raise Invalid(f"open: answered {type(got).__name__}; an instance's {{title, data}}, or None")
            if self.each:                                               # followed once the platform keeps it
                later = threading.Timer(0.2, self._seen, args=(inst,))
                later.daemon = True
                later.start()
            return inst.to_dict()
        if call in ("close", "sleep"):
            fn = h.get(call)
            try:
                if fn:
                    fn(Here(self, Instance.from_dict(args.get("instance"))))
            finally:
                if call == "close":
                    self._gone(str((args.get("instance") or {}).get("id") or ""))
            return None
        if call == "show":
            fn = h.get("show")
            if fn:
                fn(self.at(args.get("instance")), str(args.get("link") or ""))
            return None
        if call == "folded":
            fn = h.get("folded")
            if fn:
                fn(self.at(args.get("instance")), str(args.get("was") or ""), str(args.get("title") or ""))
            return None
        if call in ("attached", "detached"):
            fn = h.get(call)
            if fn:
                fn(self.at(args.get("instance")), str(args.get("agent") or args.get("channel") or ""))  # (1.25: `agent`)
            return None
        if call in ("panel_opened", "panel_closed"):
            fn = h.get(call)
            here = self.at(args.get("instance"))
            if fn:
                fn(here, str(args.get("panel") or ""))
            return None
        if call == "settings_changed":
            fn = h.get("settings_changed")
            if fn:
                fn(dict(args.get("settings") or {}))
            return None
        if call == "guard":
            fn = h.get("guard")
            got = fn(self.at(args.get("instance")), str(args.get("path") or ""), Caller.from_dict(args.get("caller"))) \
                if fn else None
            return str(got) if got else None
        if call == "scheduled":
            fn = h["scheduled"].get(str(args.get("schedule") or ""))
            if fn is None:
                return None
            got = fn(float(args.get("due") or 0))
            return float(got) if isinstance(got, (int, float)) and not isinstance(got, bool) else None
        if call == "command":
            fn = h["command"].get(str(args.get("name") or ""))
            if fn is None:
                raise NotFound(f"{args.get('name')}: not a command {self.name}'s backend runs")
            target = args.get("target")
            return fn(dict(target) if isinstance(target, dict) else {})
        if call == "takes_over":
            fn = h.get("takes_over")
            return int(fn(Instance.from_dict(args.get("instance"))) or 0) if fn else 1
        if call == "request":
            return self._request(args)
        if call == "panel_file" and self.panel:          # (step 28, C4b) a connected app's panel's file
            from . import dial
            return dial.panel_file(self.panel[0], self.panel[1], str(args.get("path") or ""))
        if call == "native":
            return self._native(incoming)
        raise NotFound(f"{call}: not a handler of {self.name}'s")

    def _request(self, args: dict) -> Any:
        here = self.at(args["instance"]) if args.get("instance") else None
        body = args.get("body") or b""
        panel = args.get("panel")
        req = Request(str(args.get("method") or "GET"), str(args.get("path") or ""),
                      {str(k): str(v) for k, v in (args.get("query") or {}).items()},
                      body if isinstance(body, bytes) else str(body).encode("utf-8"),
                      str(panel) if isinstance(panel, str) and panel else None)
        r = self._routed(here, req)
        if r is None:
            fn = self.handlers.get("request")
            r = Response.of(fn(here, req)) if fn else Response(404, b"not found")
        if r.file is not None and self.redials:   # (step 28, C4) a connected app: its file's bytes -- it may share
            r = _file_bytes(r)                    # no disk with the platform
        if r.file is not None:                    # the platform serves it from disk (Response.file_at)
            return {"status": int(r.status), "headers": dict(r.headers), "file": dict(r.file)}
        if r.stream is None:
            return {"status": int(r.status), "headers": dict(r.headers), "body": bytes(r.body or b"")}
        events, framed, stream = r.is_events(), r.is_frames(), r.stream

        def items():
            yield {"status": int(r.status), "headers": dict(r.headers)}          # its head, first
            for item in stream:
                if framed:                                                      # (raw bytes over the protocol)
                    head, data = frames.item(item)
                    yield {"head": head, "data": data}
                elif not events:
                    yield bytes(item)
                elif isinstance(item, dict):
                    yield {"event": str(item.get("event") or "message"), "data": item.get("data")}
                else:
                    name, value = item
                    yield {"event": str(name), "data": value}
        return Streamed(items(), cancel=getattr(stream, "close", None))

    def _routed(self, here: Optional[Here], req: Request) -> Optional[Response]:
        """The request answered by the route its path and method are (requests.route), if one is; None: none is."""
        with self.lock:
            routes = list(self.routes)
        found = [(r, v) for r in routes for v in [r.match(req.path)] if v is not None]
        if not found:
            return None
        route, values = next(((r, v) for r, v in found if r.method == req.method.upper()), (None, None))
        if route is None:
            if self.handlers.get("request") is not None:
                return None                       # (its other methods are the handler's)
            allowed = ", ".join(sorted({r.method for r, _ in found}))
            return Response.error("invalid", f"{req.method} {req.path}: not a method it takes ({allowed})", 405)
        if req.method.upper() in ("GET", "HEAD"):
            data: Any = {k: v for k, v in req.query.items() if k not in HOST_QUERY}
        elif route.raw:
            data = req.body
        else:
            try:
                data = json.loads(req.body) if req.body.strip() else {}
            except ValueError:
                return Response.error("invalid", f"{req.path}: its body is not JSON")
        try:
            got = route.fn(here, data, **values, **({"request": req} if route.takes_request else {}))
        except LighthouseError as exc:
            return Response.error(exc.kind, str(exc))
        except Exception as exc:  # noqa: BLE001 - a route's bug is its request's 500, its traceback in the log
            traceback.print_exc(file=sys.stderr)
            return Response.error("error", f"{req.path}: {type(exc).__name__}: {exc}", 500)
        return got if isinstance(got, Response) else Response.json(got)

    def _native(self, incoming: Incoming) -> Any:
        fn = self.handlers.get("native")
        if fn is None:
            raise NotFound(f"{self.name} takes no native link")
        link = Link()
        take = fn(link)
        if take is None:
            raise Refused(f"{self.name} declined the native link")

        def taking():
            try:
                for text in incoming.upstream():
                    take(text)
            finally:
                try:
                    take(None)
                finally:
                    link.close()
        threading.Thread(target=taking, name=f"lighthouse-{self.name}-native", daemon=True).start()
        return Streamed(link._items(), cancel=link.close)


#: the bytes of a file a connected app answers with, read at a time
FILE_CHUNK = 256 * 1024


def _file_bytes(r: "Response") -> "Response":
    """(step 28, C4) A file answer (Response.file_at) as a connected app sends it: its bytes, piece by piece, as its
    type and name say -- the platform, which may be on another machine, reads no file of the app's. Whole: the ranges a
    page asks for are not served this way (a video seeks from its start)."""
    import mimetypes
    f = r.file or {}
    path = str(f.get("path") or "")
    if not os.path.isfile(path):
        return Response(404, b"not found")
    media = str(f.get("type") or "") or mimetypes.guess_type(path)[0] or "application/octet-stream"
    headers = {**dict(r.headers), "Content-Type": media, "Content-Length": str(os.path.getsize(path))}
    if f.get("download"):
        name = str(f.get("name") or "") or os.path.basename(path)
        headers["Content-Disposition"] = f'attachment; filename="{name}"'

    def pieces() -> Iterable[bytes]:
        with open(path, "rb") as fh:
            while True:
                chunk = fh.read(FILE_CHUNK)
                if not chunk:
                    return
                yield chunk
    return Response.chunks(pieces(), media, int(r.status), headers)


def _window(window: Any) -> Optional[dict]:
    """(step 28, C3b) connect()'s `window` as its hello says it: {pid, bundle?, url?}; None: it has none."""
    if not window:
        return None
    got: dict = {"pid": os.getpid()}
    if isinstance(window, dict):
        got.update({k: str(window[k]) for k in ("bundle", "url") if window.get(k)})
    return got


def _launch(launch: Any) -> Optional[dict]:
    """(step 28, C3b) connect()'s `launch` as its hello says it: {command, cwd, env}; True, as this process was started
    (its interpreter and its arguments as given -- `-m` kept -- in the folder it runs in, with its PYTHONPATH,
    VIRTUAL_ENV and PATH); None: none."""
    if not launch:
        return None
    if isinstance(launch, dict):
        command = [str(x) for x in launch.get("command") or []]
        env = {str(k): str(v) for k, v in (launch.get("env") or {}).items()}
        return {"command": command, "cwd": str(launch.get("cwd") or os.getcwd()), "env": env} if command else None
    argv = list(getattr(sys, "orig_argv", None) or [sys.executable, *sys.argv])
    env = {k: os.environ[k] for k in ("PYTHONPATH", "VIRTUAL_ENV", "PATH") if os.environ.get(k)}
    return {"command": [sys.executable, *argv[1:]], "cwd": os.getcwd(), "env": env}


def _session(setup: Optional[Callable[["Lighthouse"], Any]], reader: Any, writer: Any, name: str) -> Session:
    """A Session over `reader` and `writer`: the hellos, the object made; then, given a setup function, `setup(lighthouse)`
    -- its handlers registered, its calls served from then on; None (`connect()`'s), its calls served once its program
    says `lighthouse.run()`. Refused: the protocol versions don't match (the reason said)."""
    s = Session(name)
    conn = Connection(reader, writer, APP, serve=s.serve, name=name, on_reattach=s.reattached)
    s.conn = conn
    s.peer = conn.exchange({"protocol": VERSION, "app": name, "library": LIBRARY, "reattach": True}, first=True,
                           check=lambda theirs: refusal(VERSION, theirs.get("protocol"), "Lighthouse", name))
    s.label = str(s.peer.get("label") or "") or app_label(name)
    conn.start()
    s.lighthouse = Lighthouse(s)
    if setup is None:
        return s
    try:
        setup(s.lighthouse)
    except BaseException as exc:
        s.failed = exc
        traceback.print_exc(file=sys.stderr)
        s.started.set()
        conn.close()
        raise
    s.started.set()
    return s


_PROCESS: Optional[Lighthouse] = None
_PROCESS_LOCK = threading.Lock()
#: (step 28) what a process an app runs inherits: the app's name -- a child of an app's is no app of its own, so its
#: connect() refuses where it would connect as its parent (its manifest the parent's, or none of its own: a helper the
#: app runs). Another app's program, run from one -- typed in the Terminal's shell, run by an agent through the
#: Executor -- is its own app, and connects.
CHILD_ENV = "LIGHTHOUSE_APP_PARENT"
#: (step 28) the group an app Lighthouse did not start puts its instance in, where connect() names none
GROUP_ENV = "LIGHTHOUSE_GROUP"
#: (step 28) the folder of the list its instance is filed in as it first opens (a path, as `lighthouse actors move` names
#: folders), where connect() names none
PLACE_ENV = "LIGHTHOUSE_PLACE"


def _own_manifest(parent: str, given: Any) -> Dict[str, Any]:
    """(step 28) A child of app `parent`'s process: its manifest's data, where it is an app of its own -- else
    LighthouseError "not_started" (CHILD_ENV's comment)."""
    from . import dial
    try:
        data = dial.manifest_data(given)
    except LighthouseError:
        data = {}
    if not data.get("name") or str(data.get("name")) == parent:
        raise LighthouseError(f"not started by Lighthouse: a process {parent} started is no app of its own (test an app with "
                           "lighthouse_app.testing's FakeLighthouse)", "not_started")
    return data


def _dialed(url: Optional[str], manifest: Any, group: Optional[str], folder: Optional[str],
            place: Optional[str] = None, window: Any = None, launch: Any = None) -> Lighthouse:
    """(step 28) The `lighthouse` object of an app Lighthouse did not start: its manifest read (dial.py's `manifest_data`),
    connected to the Lighthouse it finds (`dial.address`) -- or not yet: then it runs without one, its calls failing
    Gone ("not connected") -- and connected again, its handlers kept, each time its connection is lost."""
    from . import dial
    data = dial.manifest_data(manifest)
    name = str(data.get("name") or "")
    if not name:
        raise LighthouseError("its manifest names no app (`name`)", "invalid")
    group = group or os.environ.get(GROUP_ENV) or None
    place = place or os.environ.get(PLACE_ENV) or None
    os.environ[CHILD_ENV] = name                     # (its children: no app of their own)
    shown = _window(window)
    started = _launch(launch)
    s = Session(name)
    s.redials = True
    s.panel = (dial.manifest_folder(manifest), data)
    s.label = str(data.get("label") or name)
    s.lighthouse = Lighthouse(s)

    def say(text: str) -> None:
        print(f"{name}: {text}", file=sys.stderr, flush=True)

    def connected(reader: Any, writer: Any) -> bool:
        conn = Connection(reader, writer, APP, serve=s.serve, name=name)
        mine: Dict[str, Any] = {"protocol": VERSION, "app": name, "library": LIBRARY, "manifest": data,
                                "pid": os.getpid()}
        for key, value in (("group", group), ("folder", folder), ("place", place), ("instance", s.last_instance),
                           ("window", shown), ("launch", started)):
            if value:
                mine[key] = value
        peer = conn.exchange(mine, first=True,
                             check=lambda theirs: refusal(VERSION, theirs.get("protocol"), "Lighthouse", name))
        conn.start()
        s.conn = conn
        s.reattached(peer)
        say(f"connected to Lighthouse ({dial.address(url)})")
        with s.lock:
            each = list(s.each)
        for e in each:                               # (each instance open now followed: one it had, from its place)
            threading.Thread(target=e.start, name=f"lighthouse-{name}-follows", daemon=True).start()
        return True

    from . import clock

    def scheduled(schedule: str, due: float) -> Any:
        fn = s.handlers["scheduled"].get(schedule)
        if fn is None:
            raise LookupError(f"no handler for its schedule {schedule!r} (lighthouse.schedules.on)")
        return fn(due)

    try:
        s.clock = clock.Clock(clock.schedules_of(data), scheduled, clock.default_file(name))
    except ValueError as exc:
        say(f"its schedules not run: {exc}")
    s.dialer = dial.Dialer(url, connected, say)
    s.dialer.dial()
    s.dialer.start(lambda: s.conn)
    return s.lighthouse


@overload
def connect(*, url: Optional[str] = None, manifest: Any = None, group: Optional[str] = None,
            folder: Optional[str] = None, place: Optional[str] = None, window: Any = None,
            launch: Any = None) -> Lighthouse: ...


@overload
def connect(setup: Callable[["Lighthouse"], Any], reader: Any, writer: Any, name: str) -> Session: ...


def connect(setup: Optional[Callable[["Lighthouse"], Any]] = None, reader: Any = None, writer: Any = None,
            name: Optional[str] = None, *, url: Optional[str] = None, manifest: Any = None,
            group: Optional[str] = None, folder: Optional[str] = None, place: Optional[str] = None,
            window: Any = None, launch: Any = None) -> Any:
    """`connect()`: this process's `lighthouse` object -- the first call says hello to the platform; every later one, from
    any module or thread, gives the same object. Its handlers are served once the program says `lighthouse.run()`.

    - A process the platform started says hello over its stdin and stdout. The platform refusing it (another major):
      said on stderr, and the process ends (exit status 3).
    - (step 28) Any other process connects to the Lighthouse it finds -- `url`, else LIGHTHOUSE_URL, else the home's
      run/address.json ($LIGHTHOUSE_HOME, else ~/.lighthouse) -- saying who it is: its manifest (`manifest`: a dict, an
      app.toml or its folder; else LIGHTHOUSE_MANIFEST, else ./app.toml), and where its instance goes (`group`, else
      LIGHTHOUSE_GROUP, else [start] group, else "default"; `folder`, for an app opened per folder; `place`, else
      LIGHTHOUSE_PLACE: the folder of the list it is filed in as it first opens, made if new). None found, or its
      connection lost: it runs on, its calls failing Gone ("not connected"), and connects again by itself
      (`lighthouse.connected`, `lighthouse.close()`). Its [[schedules]] run on its own clock (clock.py), connected or not.
      `window` (True, or {bundle, url}): it has a window of its own -- a click on its row brings it forward and calls
      its `show` handler (instances.on_show), its pid said; `launch` (True: as this process was started; or
      {command, cwd}): how Lighthouse starts it, the user asking to see it while it isn't running.
    - A child of an app's process (CHILD_ENV) with no manifest of its own, or its parent's: LighthouseError (kind
      "not_started") -- it is no app of its own. Another app's, run from one (the Terminal's shell), connects.

    `connect(setup, reader, writer, name)` (a function given the object): the Session over those -- what FakeLighthouse
    connects an app with."""
    if setup is not None or reader is not None:
        return _session(setup, reader, writer, str(name or ""))
    global _PROCESS
    with _PROCESS_LOCK:
        if _PROCESS is not None:
            return _PROCESS
        label = _STARTED_AS or os.environ.get(NAME_ENV) or ""
        if not label and os.environ.get(CHILD_ENV):
            manifest = _own_manifest(os.environ[CHILD_ENV], manifest)
        if not label:
            _PROCESS = _dialed(url, manifest, group, folder, place, window, launch)
            return _PROCESS
        reader, writer = take_stdio()
        held_clock()
        try:
            _PROCESS = _session(None, reader, writer, label).lighthouse
        except Refused as exc:
            print(f"{label}: {exc}", file=sys.stderr, flush=True)
            sys.exit(3)
        except LighthouseError as exc:
            print(f"{label}: {exc}", file=sys.stderr, flush=True)
            sys.exit(1)
        return _PROCESS


def app_label(default: str = "") -> str:
    """The app's label: its manifest's (app.toml where it runs), else `default` (its name)."""
    try:
        from lighthouse_interface.manifest import load
        return load(os.getcwd()).label or default
    except Exception:  # noqa: BLE001 - none there: the default
        return default


_STDIO: Optional[tuple] = None
_HELD = False
_STARTED_AS: Optional[str] = None           # the name the platform started it with (NAME_ENV), taken with the pipes


def held_clock() -> None:
    """time.time held behind the computer's clock by CLOCK_ENV's seconds, when it says some: a test harness's platform
    on its fixed clock starts its apps' processes so, and each then reads the same time as it. Once; as lighthouse_app is
    imported in a process the platform started (before the app's own modules, which import it first), so a default
    taken from time.time is the held one too."""
    global _HELD
    behind = os.environ.get(CLOCK_ENV)
    if _HELD or not behind:
        return
    import time
    real, shift = time.time, float(behind)
    time.time = lambda: real() - shift
    _HELD = True


def take_stdio() -> tuple:
    """The process's real stdin and stdout, the protocol's from now on -> (reader, writer); fd 1 (and `sys.stdout`) the
    log, fd 0 /dev/null; the protocol's pipes held on descriptors its children do not inherit, and the platform's mark
    (NAME_ENV) taken out of its environment, which they do -- a child that imports lighthouse_app is no app. Once: taken
    again, the same pair. Importing lighthouse_app in a process the platform started takes them, so what is printed as a
    module is imported is the log's too."""
    global _STDIO, _STARTED_AS
    if _STDIO is None:
        _STARTED_AS = os.environ.pop(NAME_ENV, None) or _STARTED_AS
        if _STARTED_AS:
            os.environ[CHILD_ENV] = _STARTED_AS          # (its children: no app of their own, step 28)
        sys.stdout.flush()
        out_fd, in_fd = os.dup(1), os.dup(0)
        os.dup2(2, 1)                                # fd 1 the log from now on: nothing printed reaches the protocol
        null = os.open(os.devnull, os.O_RDONLY)
        os.dup2(null, 0)
        os.close(null)
        sys.stdout = sys.stderr
        _STDIO = (os.fdopen(in_fd, "rb"), os.fdopen(out_fd, "wb"))
    return _STDIO


__all__ = ["Lighthouse", "Here", "Instance", "Caller", "ToolResult", "Request", "Response", "Link", "Session", "Stream",
           "connect", "take_stdio", "held_clock", "app_label", "CLOCK_ENV", "UNBOUND", "REGISTERED",
           "ANSWERED", "STATUS", "LIBRARY", "__version__"]
