"""The parts of the `lighthouse` object written by hand: what each part's generated class (calls.py) builds on -- `Part`,
which makes a call and registers a handler -- and, for the parts that have them, the handlers an app registers on the
unbound object (`lighthouse.tools.handle(...)`) and the library's own calls over the protocol's (`here.agents.tell`,
`here.events.on`). calls.py's classes subclass these, adding each call of the definition as a typed method; app.py's
`Lighthouse` and `Here` hold one of each.

    Part                    a part of the object: `_call(name, args)`, `_on(handler, fn, key)`
    Lighthouse<Part>Own        the unbound object's registrations: LighthouseToolsOwn.handle, LighthouseRequestsOwn.get, ...
                            -- each a decorator too, giving back the function
    Here<Part>Own           the bound object's own: HereAgentsOwn.tell and (1.19) .job, HereEventsOwn.on
    Follower                what `events.on` returns: a handler run for each event as it comes (close() to stop)
    Route                   one of `requests.route`'s paths

Standard library only."""

import functools
import inspect
import re
import sys
import threading
import time
import traceback
from typing import TYPE_CHECKING, Any, Callable, Dict, List, Optional, Sequence, TypeVar, overload
from urllib.parse import unquote

from lighthouse_interface import definition
from lighthouse_interface.errors import LighthouseError, Gone, Invalid, NotFound

if TYPE_CHECKING:
    from .app import Caller, Here, Instance, Link, Request, Session

F = TypeVar("F", bound=Callable[..., Any])
#: How long a follower waits before it subscribes again, its stream over (seconds): the first, the most.
RESUBSCRIBE = (0.5, 15.0)
#: How long a follower of an instance just opened keeps trying while the platform does not know it yet (seconds).
NOT_YET = 20.0
#: (1.19) `agents.job`: how often it looks at its agent's state (seconds); and how long it gives a new agent to be seen
#: at work (seconds) -- agents.state knows an agent only once its harness has said something (NotFound before), and
#: says one at work once its first message has reached it: idle before that is no end yet, and an agent never heard
#: from in that time did not start.
JOB_EVERY = 1.0
JOB_SETTLE = 60.0
#: An agent's states (agents.state's `status`, AgentAPI's StatusCode) in which a job goes on -- starting, in a turn,
#: its background tasks running, asking the user, its model calls failing and tried again -- and those that end it.
JOB_AT_WORK = ("starting", "running", "background", "asking", "error")
JOB_DONE = ("idle", "stopped")


#: A call's parameters as the SDK names them where the interface's definition (and the wire) names them otherwise: the
#: agent a call is of, `agent` -- its `channel` (DESIGN.md, "Agent, not actor").
SDK_NAMES: Dict[str, str] = {"channel": "agent"}


def renamed(fn: F) -> F:
    """A generated call (or a helper) taking `agent` that takes `channel=` too, its name before -- the same argument,
    whichever way the agent is given (by position or by name). `agent=` given (not None) must be an agent's id, a
    non-empty string; `channel=` with it (not None) must be the same; `channel=` alone is what it was before. Anything
    else: TypeError, saying which, before anything is sent."""
    sig = inspect.signature(fn)

    @functools.wraps(fn)
    def call(*args: Any, **kwargs: Any) -> Any:
        channel = kwargs.pop("channel", None)
        named = kwargs.get("agent")                      # by its name now: checked
        if named is not None and (not isinstance(named, str) or not named):
            raise TypeError(f"{fn.__name__}(): agent: an agent's id (a non-empty string)")
        try:
            given = sig.bind_partial(*args, **kwargs)
            agent = given.arguments.get("agent")         # by name or by position
            if channel is not None:
                if agent is not None and agent != channel:
                    raise TypeError("agent and channel name different agents")
                given.arguments["agent"] = channel if agent is None else agent
            bound = sig.bind(*given.args, **given.kwargs)  # (what it requires, given)
        except TypeError as e:
            raise TypeError(f"{fn.__name__}(): {e}") from None
        return fn(*bound.args, **bound.kwargs)
    return call  # type: ignore[return-value]


class Part:
    """One part of the object ("agents", "events", ...), bound to an instance (`here`'s) or not (`lighthouse`'s)."""

    _part = ""

    def __init__(self, session: "Session", instance: Optional["Instance"] = None):
        self._session, self._instance = session, instance

    def _call(self, name: str, given: Dict[str, Any]) -> Any:
        """`name` called with `given` (its None values left out), bound to the part's instance, if any."""
        args = {k: v for k, v in given.items() if v is not None}
        if self._instance is not None:
            args["instance"] = {"id": self._instance.id, "gatherer": self._instance.gatherer}
        return self._session.call(name, args)

    def _on(self, handler: str, fn: Any, key: Optional[str] = None) -> Any:
        """`fn` registered as `handler` (for `key`) -> fn; none given, a decorator that registers the function it is
        given and gives it back."""
        if fn is None:
            return lambda f: self._on(handler, f, key)
        if not callable(fn):
            raise Invalid(f"{handler}: a function, please")
        self._session.register(handler, fn, key)
        return fn

    def __getattr__(self, what: str) -> Any:
        """A call of this part that is one instance's, asked of the unbound object: Invalid, saying so."""
        name = f"{self._part}.{what}"
        c = definition.CALLS.get(name)
        if self._instance is None and c is not None and c.where != definition.PANEL and not what.startswith("_"):
            def needs_instance(*args: Any, **kwargs: Any) -> Any:
                raise Invalid(f"{name} is one instance's: lighthouse.at(instance).{name}(...)")
            needs_instance.__name__, needs_instance.__doc__ = what, c.doc
            return needs_instance
        raise AttributeError(f"lighthouse.{self._part} has no {what}")


# ---------------------------------------------------------------- the unbound object's registrations


class LighthouseAgentsOwn(Part):
    def on_attached(self, fn: Callable[["Here", str], None]) -> Callable:
        """fn(here, channel): an agent attached to an instance -- tell it what it needs to know now. Called once the
        attaching is done and answered (an agent the app started may have its first message by then): what it takes
        holds up no one, and an app's attachments and detachments reach it in the order they were made."""
        return self._on("attached", fn)

    def on_detached(self, fn: Callable[["Here", str], None]) -> Callable:
        """fn(here, channel): an agent detached from an instance."""
        return self._on("detached", fn)


class LighthouseToolsOwn(Part):
    @overload
    def handle(self, name: str) -> Callable[[F], F]: ...

    @overload
    def handle(self, name: str, fn: F) -> F: ...

    def handle(self, name: str, fn: Any = None) -> Any:
        """fn(here, args, caller) answers the app's tool `name` (its own name, as its manifest says): a ToolResult,
        text, or JSON. caller.agent: the agent's (None: the user's, from its panel -- caller.panel says which). With
        no `fn`, a decorator: `@lighthouse.tools.handle("add")`."""
        return self._on("tool", fn, name)


class LighthouseEditsOwn(Part):
    def guard(self, fn: Callable[["Here", str, "Caller"], Optional[str]]) -> Callable:
        """fn(here, path, caller): an attached agent about to change `path` with its own tools -- why it must not
        (capability edit_guard), or None."""
        return self._on("guard", fn)


class LighthouseSchedulesOwn(Part):
    @overload
    def on(self, name: str) -> Callable[[F], F]: ...

    @overload
    def on(self, name: str, fn: F) -> F: ...

    def on(self, name: str, fn: Any = None) -> Any:
        """fn(due) runs the manifest's [[schedules]] `name`, due at `due` (epoch seconds): seconds until a retry, or
        None when done. With no `fn`, a decorator: `@lighthouse.schedules.on("tidy")`."""
        return self._on("scheduled", fn, name)


class LighthouseCommandsOwn(Part):
    @overload
    def handle(self, name: str) -> Callable[[F], F]: ...

    @overload
    def handle(self, name: str, fn: F) -> F: ...

    def handle(self, name: str, fn: Any = None) -> Any:
        """(1.4) fn(target) runs the manifest's [[commands]] `name`, picked by the user -- in the command palette, at a
        menu its [[menus]] offer it in, or on its [[status]] item -- `target` what it was picked on and nothing else
        ({point, ...}: the interface's README, "Contributions"). What it answers is the app's own; a LighthouseError's
        words are shown to the user. With no `fn`, a decorator: `@lighthouse.commands.handle("tidy")`."""
        return self._on("command", fn, name)


class LighthouseInstancesOwn(Part):
    def on_open(self, fn: Callable[["Here", dict], Optional[dict]]) -> Callable:
        """fn(here, args): a new instance -> {title?, data?}, what the app sets of it (None: nothing)."""
        return self._on("open", fn)

    def on_close(self, fn: Callable[["Here"], None]) -> Callable:
        """fn(here): the instance closed, by the user or its group gone."""
        return self._on("close", fn)

    def on_show(self, fn: Callable[["Here", str], None]) -> Callable:
        """(1.8) fn(here, link): the user asked to see the app -- an app with a window of its own (connect's `window`)
        brings it forward, showing `link` (an ag:// link to it, as the user followed it; "": none)."""
        return self._on("show", fn)

    def on_sleep(self, fn: Callable[["Here"], None]) -> Callable:
        """fn(here): its task closed -- the instance kept, nothing to run for it until it is used again."""
        return self._on("sleep", fn)

    def on_folded(self, fn: Callable[["Here", str, str], None]) -> Callable:
        """fn(here, was, title): the group `was` merged into the instance's -- what the app keeps per group carried."""
        return self._on("folded", fn)


class LighthouseRequestsOwn(Part):
    def handle(self, fn: Callable[[Optional["Here"], "Request"], Any]) -> Callable:
        """fn(here or None, request): its panel's /api/<path> that no route takes (`get`, `post`, `route`) -> a
        Response, or text, bytes, JSON (None: 404). Response.events / Response.chunks / Response.stream: streamed
        to the panel as it comes; Response.file_at: a file the platform serves."""
        return self._on("request", fn)

    @overload
    def route(self, method: str, path: str, *, raw: bool = False) -> Callable[[F], F]: ...

    @overload
    def route(self, method: str, path: str, fn: F, *, raw: bool = False) -> F: ...

    def route(self, method: str, path: str, fn: Any = None, *, raw: bool = False) -> Any:
        """fn(here, data, **values) answers its panel's `method` request of `path` -- "notes", "notes/<n>" (a segment,
        given as n=...), "files/<path...>" (the rest of the path) -- `data` its parsed JSON body (a GET's: its query;
        `raw`: its body as it came, bytes -- a picture, a file -- the panel's lighthouse.request(path, blob)). It returns
        what is sent as JSON, or a Response; raising Invalid answers 400, Refused 403, NotFound 404, Busy 409, any
        other LighthouseError 500, each {"error": kind, "message"}; a body that is not JSON (and not `raw`) is 400 before
        it runs. A function with a `request` parameter is given the Request too (its panel, its query, its raw body).
        With no `fn`, a decorator: `@lighthouse.requests.route("DELETE", "notes/<n>")`."""
        if fn is None:
            return lambda f: self.route(method, path, f, raw=raw)
        if not callable(fn):
            raise Invalid("requests.route: a function, please")
        self._session.routes.append(Route(method, path, fn, raw=raw))
        return fn

    @overload
    def get(self, path: str) -> Callable[[F], F]: ...

    @overload
    def get(self, path: str, fn: F) -> F: ...

    def get(self, path: str, fn: Any = None) -> Any:
        """`route("GET", path, fn)`: fn(here, query, **values). A decorator too: `@lighthouse.requests.get("count")`."""
        return self.route("GET", path, fn)

    @overload
    def post(self, path: str, *, raw: bool = False) -> Callable[[F], F]: ...

    @overload
    def post(self, path: str, fn: F, *, raw: bool = False) -> F: ...

    def post(self, path: str, fn: Any = None, *, raw: bool = False) -> Any:
        """`route("POST", path, fn)`: fn(here, body, **values), its JSON body parsed (`raw`: its bytes, as they came).
        A decorator too: `@lighthouse.requests.post("upload", raw=True)`."""
        return self.route("POST", path, fn, raw=raw)


class LighthouseNativeOwn(Part):
    def on_link(self, fn: Callable[["Link"], Optional[Callable[[Optional[str]], None]]]) -> Callable:
        """fn(link): the desktop app connected (capability native_view) -> what takes each message from it (None:
        the link ended), or None to decline it."""
        return self._on("native", fn)


class LighthousePanelsOwn(Part):
    def on_open(self, fn: Callable[["Here", str], None]) -> Callable:
        """fn(here, panel): a panel of the instance connected -- its id, which its requests (`Request.panel`) and its
        tool calls (`Caller.panel`) carry. Protocol 1.2."""
        return self._on("panel_opened", fn)

    def on_close(self, fn: Callable[["Here", str], None]) -> Callable:
        """fn(here, panel): that panel gone -- closed, reloaded, its page left. Protocol 1.2."""
        return self._on("panel_closed", fn)


class LighthouseSettingsOwn(Part):
    def on_change(self, fn: Callable[[dict], None]) -> Callable:
        """fn(settings): the user changed the app's settings on the Apps page -- all of them now, {name: value}, as
        settings.get() answers. Protocol 1.2."""
        return self._on("settings_changed", fn)


class LighthouseEventsOwn(Part):
    @renamed
    def on(self, types: Sequence[str], fn: Optional[Callable[["Here", dict], None]] = None,
           agent: Optional[str] = None, after: int = 0) -> Any:
        """fn(here, event) for each event of `types` (agent: that agent's alone) in each open instance
        of the app: those stored after row `after` first (0: every one so far), then each as it is stored -- an
        instance followed from when the app learns of it (open already, opened, or used) until it closes. Each
        instance's follower keeps its own place, and subscribes again after its stream ends. -> what `close()`
        stops it. With no `fn`, a decorator (which gives back the function): `@lighthouse.events.on(["notepad.added"])`.
        Protocol 1.2 (its `agent`, `channel=` before)."""
        if fn is None:
            return lambda f: (self.on(types, f, agent, after), f)[1]
        each = Each(self._session, list(types), fn, agent, after)
        self._session.each.append(each)
        threading.Thread(target=each.start, name="lighthouse-events-on", daemon=True).start()
        return each


# ---------------------------------------------------------------- the bound object's own


class HereAgentsOwn(Part):
    @renamed
    def tell(self, text: str, agent: Optional[str] = None, source: Optional[str] = None,
             author: Optional[str] = None, timestamp: Optional[float] = None, id: Optional[str] = None) -> None:
        """`text` put in the context of the agent `agent` -- one attached to the instance -- or (None) of every one
        attached: a context_stream event from the stream `source` (the app's label, by default), said by `author`
        (the stream's name, by default), at `timestamp` (now, by default: a message's own time puts it at its place).
        `id`: the event's, so one told again (a message fetched twice) is stored once for each agent. What
        events.insert does with context_stream, in one line. (`channel=`: the agent, as it was named before.)"""
        from lighthouse_interface.events import context_stream
        stream = source or self._session.label
        event = context_stream(stream, author or stream, str(text), timestamp=timestamp, id=id)
        channels = [agent] if agent is not None else self._call("agents.attached", {})
        for ch in channels:
            self._call("events.insert", {"events": [event], "channel": ch})

    def job(self, text: str, name: Optional[str] = None, harness: Optional[str] = None, model: Optional[str] = None,
            folder: Optional[str] = None, kind: Optional[str] = None, fields: Optional[Dict[str, Any]] = None,
            timeout: Optional[float] = None) -> Dict[str, Any]:
        """(1.19) A job on a new agent of the instance's own: started with `text` (agents.start, attached), waited for
        until its turn is over, then closed (agents.close) -> {agent, ended, status} (and `channel`, the agent too, as
        it was named before). `ended`:
            "done"     its turn over (idle), or cut off (stopped)
            "timeout"  still at work after `timeout` seconds (None: no limit) -- closed all the same, its turn cut off
            "failed"   it could not start, or its process went, or it was never heard from in JOB_SETTLE -- closed
            "gone"     closed meanwhile, by the user or with its instance -- not closed again
        It waits through a turn's background tasks, a question to the user, model calls tried again. Its conversation
        stays, closed, in the list. What it did comes back as the app's own tools it called. Blocks until it ends: call
        it from a thread of the app's own (a schedule's), not a handler the platform waits on. Anything raised while it
        waits closes it first. `kind`, `fields`: its first message's, one of the app's [[messages]] (agents.start's).
        Capability message_agents."""
        channel = self._call("agents.start", {"text": text, "name": name, "harness": harness, "model": model,
                                              "folder": folder, "kind": kind, "fields": fields})
        started = time.monotonic()
        seen_at_work, ended, status = False, "timeout", ""
        try:
            while True:
                try:
                    status = str((self._call("agents.state", {"channel": channel}) or {}).get("status") or "")
                except NotFound:
                    status = ""                                # its harness has said nothing yet
                now = time.monotonic()
                settled = now - started >= JOB_SETTLE
                if status == "closed":
                    ended = "gone"
                    break
                if status == "failed" or (not status and settled):
                    ended = "failed"
                    break
                if status in JOB_AT_WORK:
                    seen_at_work = True
                elif status in JOB_DONE and (seen_at_work or settled):
                    ended = "done"
                    break
                if timeout is not None and now - started >= timeout:
                    break
                time.sleep(JOB_EVERY)
        finally:
            if ended != "gone":
                try:
                    self._call("agents.close", {"channel": channel})
                except NotFound:
                    pass
        return {"agent": channel, "channel": channel, "ended": ended, "status": status}


class HereEventsOwn(Part):
    @renamed
    def on(self, types: Sequence[str], fn: Optional[Callable[["Here", dict], None]] = None,
           agent: Optional[str] = None, after: int = 0) -> Any:
        """fn(here, event) for each event of the instance's `types` (agent: that agent's alone): those
        stored after row `after` first (0: every one so far), then each as it is stored, in order, in a thread of its
        own -- its place kept (`position`), subscribed again after its stream ends, until `close()` or the instance
        closes. -> the Follower; with no `fn`, a decorator (which gives back the function). Protocol 1.2."""
        if fn is None:
            return lambda f: (self.on(types, f, agent, after), f)[1]
        return Follower(self._session, self._instance, list(types), fn, agent, after).start()


# ---------------------------------------------------------------- following events


class Follower:
    """A handler run for each event of an instance as it comes (`events.on`): its place (`position`, the last row
    given) kept, subscribed again from there after its stream ends -- while the app's connection is up, or (step 28: an
    app Lighthouse did not start, `redials`) through its connection lost, until it connects again."""

    def __init__(self, session: "Session", instance: "Instance", types: List[str], fn: Callable,
                 channel: Optional[str], after: int = 0):
        self._session, self.instance, self.types, self.fn, self.channel = session, instance, types, fn, channel
        self.position = int(after or 0)
        self.closed = threading.Event()
        self._stream: Any = None
        self._thread: Optional[threading.Thread] = None

    def start(self) -> "Follower":
        with self._session.lock:
            self._session.followers.append(self)
        self._thread = threading.Thread(target=self._run, name=f"lighthouse-follows-{self.instance.id}", daemon=True)
        self._thread.start()
        return self

    def close(self) -> None:
        """Stopped: no event given after this one."""
        self.closed.set()
        s = self._stream
        if s is not None:
            s.close()
        with self._session.lock:
            if self in self._session.followers:
                self._session.followers.remove(self)

    def _subscribe(self) -> Any:
        args: Dict[str, Any] = {"types": self.types, "after": self.position,
                                "instance": {"id": self.instance.id, "gatherer": self.instance.gatherer}}
        if self.channel is not None:
            args["channel"] = self.channel
        return self._session.call("events.subscribe", args)

    def _run(self) -> None:
        from .app import Here
        here = Here(self._session, self.instance)
        wait, began, ever = RESUBSCRIBE[0], time.time(), False
        while not self.closed.is_set() and (self._session.up() or self._session.redials):
            try:
                stream = self._stream = self._subscribe()
                ever, wait = True, RESUBSCRIBE[0]
                if self.closed.is_set():
                    stream.close()
                    return
                for event in stream:
                    if self.closed.is_set():
                        break
                    row = event.get("row_id") if isinstance(event, dict) else None
                    if isinstance(row, int):
                        if row <= self.position:
                            continue
                        self.position = row
                    try:
                        self.fn(here, event)
                    except Exception:  # noqa: BLE001 - one event's trouble stops none of the next
                        traceback.print_exc(file=sys.stderr)
            except NotFound:
                if ever or time.time() - began > NOT_YET:       # its instance gone, or never there
                    break
            except Gone:
                pass                                            # its stream gone: the connection's, or the stream's
            except LighthouseError as exc:                         # refused, malformed: it never will
                print(f"lighthouse: events.on({self.types}) on {self.instance.id}: {exc}", file=sys.stderr, flush=True)
                break
            if self.closed.wait(wait):
                break
            wait = min(wait * 2, RESUBSCRIBE[1])
        self.close()


class Each:
    """`lighthouse.events.on`'s: one Follower for each open instance of the app, as it learns of it."""

    def __init__(self, session: "Session", types: List[str], fn: Callable, channel: Optional[str], after: int):
        self._session, self.types, self.fn, self.channel, self.after = session, types, fn, channel, after
        self.followers: Dict[str, Follower] = {}
        self.closed = False
        self.lock = threading.Lock()

    def start(self) -> None:
        """Each instance open now, followed (and later ones as the app learns of them: `seen`)."""
        try:
            for d in self._session.call("instances.list", {}) or []:
                from .app import Instance
                self.seen(Instance.from_dict(d))
        except LighthouseError:
            pass

    def seen(self, instance: "Instance") -> None:
        """An instance the app learnt of: followed, if it is not already."""
        with self.lock:
            if self.closed or instance.id in self.followers and not self.followers[instance.id].closed.is_set():
                return
            self.followers[instance.id] = Follower(self._session, instance, self.types, self.fn, self.channel,
                                                   self.after).start()

    def gone(self, instance_id: str) -> None:
        with self.lock:
            f = self.followers.pop(instance_id, None)
        if f is not None:
            f.close()

    def close(self) -> None:
        """Every instance's follower stopped, and no instance followed from now on."""
        with self.lock:
            self.closed = True
            fs, self.followers = list(self.followers.values()), {}
        for f in fs:
            f.close()
        with self._session.lock:
            if self in self._session.each:
                self._session.each.remove(self)


# ---------------------------------------------------------------- routes


_SEGMENT = re.compile(r"<([A-Za-z_][A-Za-z0-9_]*)(\.\.\.)?>")


class Route:
    """One of `requests.route`'s: a method and a path -- "<name>" a segment, "<name...>" the rest of the path, each
    given to its function by name -- and what answers it; `raw`, given its body's bytes rather than its JSON."""

    def __init__(self, method: str, path: str, fn: Callable[..., Any], raw: bool = False):
        self.method, self.path, self.fn, self.raw = method.upper(), path.strip("/"), fn, bool(raw)
        pattern, at = "", 0
        for m in _SEGMENT.finditer(self.path):
            pattern += re.escape(self.path[at:m.start()]) + (f"(?P<{m.group(1)}>.+)" if m.group(2)
                                                               else f"(?P<{m.group(1)}>[^/]+)")
            at = m.end()
        self.pattern = re.compile("^" + pattern + re.escape(self.path[at:]) + "$")
        try:
            self.takes_request = "request" in inspect.signature(fn).parameters
        except (TypeError, ValueError):
            self.takes_request = False

    def match(self, path: str) -> Optional[Dict[str, str]]:
        """The values of a request's path, if it is this route's (its method aside); None if not."""
        got = self.pattern.match(path.strip("/"))
        return {k: unquote(v) for k, v in got.groupdict().items()} if got else None


__all__ = ["Part", "Follower", "Each", "Route", "RESUBSCRIBE"]
