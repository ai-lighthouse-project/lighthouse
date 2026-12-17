"""AgentAPI over the agent layer's socket (DESIGN.md, "The socket"; "Step 22"): the application as a client of the
home's agent service (lighthouse/agents/service/process.py), which runs the agents and outlives the platform -- utils/rpc's
frames, the calls agent_api.json's (lighthouse/agents/protocols/: the generated client, its values made JSON and back).

    mode(default)       how the platform reaches its agents: LIGHTHOUSE_AGENT_API if set -- "socket", "in-process"
                        or "loopback" -- else `default` (the platform's own process passes "socket": __main__.py;
                        a Server made otherwise, as the tests make them, "in-process"; the supervisor's web server,
                        "supervised": over the socket, its agent service the supervisor's -- waited for, never
                        started here)
    chosen(home, live_updates, contributions, application, default)
                        the AgentAPI of that mode: over the home's agent service's socket ("socket"), in this process
                        ("in-process"), or in it through JSON ("loopback")
    SocketAgentAPI(home, services, live_updates)
                        AgentAPI over the home's run/lighthouse.sock (protocols/agent_api.py's Client, its link the
                        connection now): connected at once -- the agent service started, detached, if none runs -- and
                        again whenever the connection ends while it is open (the service restarted), its services
                        answered each time (its hello names them; `attach` returns once what was called back while
                        none was connected is told). Its `rings` go on across connections: one change of everything
                        first on each (the service may be another), then the service's. `shutdown()` ends its
                        connection and feeds, not the service -- unless STOPS_WITH_PLATFORM is set and no other
                        connection is left to it.
    start_daemon(home, live_updates)
                        `python -P -m lighthouse.agents.service --home H`, detached: in a session of its own, its output in
                        its log, so it outlives the process that started it
    Lost, Mismatch      the connection ended before an answer came; the two sides speak different versions of
                        agent_api (each a Refused)

The services are the application's (callbacks.py): {"contributions": its ContributionsProvider, "application": its
Application}, each answered here as the agent service calls it (`<service>.<call>`). An implementation with a
`tell_through(tell)` is handed `tell(call, **args)`, which tells the agent service that op while connected (the
contributions' `listed`).
"""

import atexit
import functools
import os
import subprocess
import sys
import threading
import time
import weakref
from typing import Any, Dict, Iterator, Mapping, Optional, cast

from lighthouse.agents.model.errors import AgentAPIError, Gone, Refused
from lighthouse.agents.model.plain import plain, typed
from lighthouse.agents.protocols import agent_api
from lighthouse.agents.protocols.agent_api import Ring, Version
from lighthouse.utils import rpc

from lighthouse.agents.protocols import callbacks, loopback
from lighthouse.agents.service import files as daemon

ENV = loopback.ENV                  # LIGHTHOUSE_AGENT_API: how the platform reaches its agents, over its default (`mode`)
SOCKET, IN_PROCESS, LOOPBACK, SUPERVISED = "socket", "in-process", loopback.LOOPBACK, "supervised"
MODES = (SOCKET, IN_PROCESS, LOOPBACK, SUPERVISED)
WAIT = "wait"               # SocketAgentAPI's `start`: none started here, one waited for (the supervisor starts it)
STOPS_WITH_PLATFORM = "LIGHTHOUSE_DAEMON_STOPS_WITH_PLATFORM"   # "1": the agent service stops when its last platform does
                                                               # (the tests' scratch homes)
START_WAIT = 60.0           # how long an agent service started here has to listen
CONNECT_WAIT = 30.0         # how long a call waits for the agent service to be connected again, before it is refused
READY_WAIT = 120.0          # how long the agent service may take to tell what it queued while none was connected
HELLO_WAIT = 5.0            # how long one try to connect to its socket waits
RETRY = 0.2                 # between tries to connect
#: The calls that only read, asked again on the next connection when the one they were asked on ends before they are
#: answered -- the agent service restarted under them (its agents go on in the supervisor): a terminal's output, a
#: page of events, an agent's now, the home, what a stream reads as it goes on. (A call that changes something is not
#: asked twice: it may have been done.)
READS = frozenset({
    "agents", "state", "agent_now", "detail", "harnesses", "models", "output", "output_after", "events",
    "event_body", "turn_files", "turn_file", "event", "transcript", "read", "group_events", "tasks", "find", "picked_events", "image",
    "app_events", "config", "whoami", "home_records",
    "session", "sessions", "scopes", "covering", "merge_plan", "move_plan",
    "agent_history", "event_parts", "job", "read_by_kind", "stored_events", "group_names",
    "has_calls", "runs_under", "writers", "home_agents", "listening", "snapshot",
    "start_options", "actors_list", "actors_coordinators", "actors_show", "actors_who", "actors_apps",
    "actors_reach", "actors_find", "run_of"})
ASKED_AGAIN = 3             # how many times a read is asked again so


class Lost(Refused):
    """The connection ended before the answer came: the agent service (or the application) went away."""


class Mismatch(Refused):
    """The application and the agent service speak different versions of agent_api, and refuse each other."""


def refusal(said: str) -> str:
    """Why the agent service and this platform refuse each other (rpc's words), and how to go on."""
    return (f"{said}. Start the agent service again on the same code (lighthouse restart --agents --web, under the "
            f"supervisor: its agents go on; else python -m lighthouse.agents.service --home <home> --stop, which ends "
            f"its agents, then start the platform again)")


def agent_error(exc: rpc.Error) -> AgentAPIError:
    """An rpc error as the agent layer's: its kind's class (errors.py), its message and details as they came; a lost
    connection Lost, versions that differ Mismatch."""
    if isinstance(exc, (rpc.Lost, rpc.Unavailable)):
        return Lost(exc.message)
    if isinstance(exc, rpc.Mismatch):
        return Mismatch(refusal(exc.message))
    return AgentAPIError.from_dict({"error": exc.kind, "message": exc.message, "details": exc.details})


#: the clients not ended yet (`_OPEN`, below): ended as the process exits, where STOPS_WITH_PLATFORM has their
#: agent services stopped then


@atexit.register
def _end_all() -> None:
    if os.environ.get(STOPS_WITH_PLATFORM, "") not in ("", "0"):
        for api in list(_OPEN):
            api._end()  # pyright: ignore[reportPrivateUsage] - the module's own client, ended as the process exits


def mode(default: str = IN_PROCESS) -> str:
    """How the platform reaches its agents: LIGHTHOUSE_AGENT_API, if set, else `default` (module doc). ValueError for a
    value that is none of MODES."""
    said = os.environ.get(ENV, "").strip().lower()
    if said and said not in MODES:
        raise ValueError(f"{ENV}={said!r}: one of {', '.join(MODES)}")
    return said or default


def chosen(home: str, live_updates: bool, contributions: Any = None, application: Any = None,
           default: str = IN_PROCESS) -> Any:
    """The AgentAPI the platform reaches its agents by (module doc): over the socket, the application's services
    registered with the agent service -- what it contributes at launch, and its side."""
    chose = mode(default)
    if chose in (SOCKET, SUPERVISED):
        return SocketAgentAPI(home, {"contributions": contributions, "application": application},
                              live_updates=live_updates, start=WAIT if chose == SUPERVISED else True)
    from lighthouse.agents.service import handlers as local
    return loopback.chosen(local.build(live_updates, contributions, application))


def start_daemon(home: str, live_updates: bool = True) -> "subprocess.Popen[bytes]":
    """The home's agent service started, detached (module doc): from the code this process runs (the folder lighthouse
    is in first on its PYTHONPATH), in this process's working directory and environment -- that directory not on its
    path (-P), which may hold another checkout's packages."""
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([root] + [p for p in env.get("PYTHONPATH", "").split(os.pathsep) if p])
    env["LIGHTHOUSE_HOME"] = home                        # as its --home
    log = daemon.paths(home)["log"]
    os.makedirs(os.path.dirname(log), exist_ok=True)
    with open(log, "ab") as out:
        started = subprocess.Popen(
            [sys.executable, "-P", "-m", "lighthouse.agents.service", "--home", home]
            + ([] if live_updates else ["--no-live-updates"]),
            stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, env=env, cwd=os.getcwd(),
            start_new_session=True, close_fds=True)
    threading.Thread(target=started.wait, name="agent-daemon-reaped", daemon=True).start()   # no zombie once it ends
    return started


def _log_tail(home: str, lines: int = 8) -> str:
    try:
        with open(daemon.paths(home)["log"], encoding="utf-8", errors="replace") as fh:
            return "".join(fh.readlines()[-lines:]).strip()
    except OSError:
        return ""


_OPEN: "weakref.WeakSet[SocketAgentAPI]" = weakref.WeakSet()


def handlers_for(services: Mapping[str, Any]) -> Dict[str, Any]:
    """What the agent service may call back of an application that answers `services` ({name: its implementation}):
    each of their calls, `<service>.<call>` (rpc's handlers), its arguments made their types again, its answer plain,
    its error the agent layer's kind."""
    return {f"{service}.{call}": functools.partial(_serve, service, made, call)
            for service, made in services.items() for call in callbacks.calls(service)}


def _serve(service: str, made: Any, call: str, **args: Any) -> Any:
    try:
        answer = plain(callbacks.serve(service, made, call, args))
        loopback.text_keys(answer, f"{service}.{call}'s answer")
        return answer
    except AgentAPIError as exc:
        raise rpc.Error(str(exc), exc.details, kind=exc.kind) from None
    except rpc.Error:
        raise
    except Exception as exc:  # noqa: BLE001 - every error goes back, as its kind "error"
        raise rpc.Error(str(exc), {}, kind=AgentAPIError.kind) from None


class _Feed:
    """A feed's items as they come over the connection (raw: the generated client makes each its type), its errors
    the agent layer's; `close()`: no longer wanted."""

    def __init__(self, feed: "rpc.Feed[Any]"):
        self._feed = feed

    def __iter__(self) -> "_Feed":
        return self

    def __next__(self) -> Any:
        try:
            return next(self._feed)
        except rpc.Error as exc:
            raise agent_error(exc) from None

    def close(self) -> None:
        self._feed.close()


class _Link:
    """What the generated client asks its calls of (`call`, `feed`, `tell`): its SocketAgentAPI's connection now."""

    def __init__(self, api: "SocketAgentAPI"):
        self._api = api

    def call(self, op: str, args: Optional[Mapping[str, Any]] = None, *, key: Optional[str] = None,
             lane: Optional[str] = None, timeout: Optional[float] = None) -> Any:
        return self._api._ask(op, args, key, lane, timeout)  # pyright: ignore[reportPrivateUsage] - its own client's

    def feed(self, op: str, args: Optional[Mapping[str, Any]] = None, *, key: Optional[str] = None,
             lane: Optional[str] = None, timeout: Optional[float] = None) -> Any:
        return self._api._ask(op, args, key, lane, timeout)  # pyright: ignore[reportPrivateUsage] - its own client's

    def tell(self, op: str, args: Optional[Mapping[str, Any]] = None, *, key: Optional[str] = None,
             lane: Optional[str] = None) -> None:
        link = self._api._connected()  # pyright: ignore[reportPrivateUsage] - its own client's
        link.tell(op, args, key=key, lane=lane)


class SocketAgentAPI(agent_api.Client):
    """AgentAPI over the home's agent service's socket (module doc): the generated client (protocols/agent_api.py's
    `Client`), its link the connection now (`_Link`). Its own words are private: every public name is a call."""

    def __init__(self, home: str, services: Optional[Dict[str, Any]] = None, live_updates: bool = True,
                 start: Any = True):
        super().__init__(_Link(self))     # type: ignore[arg-type]  (a link of its own: call, feed, tell)
        self._home = os.path.abspath(home)
        self._services = {name: made for name, made in (services or {}).items() if made is not None}
        unknown = sorted(set(self._services) - set(callbacks.SERVICES))
        if unknown:
            raise ValueError(f"no such service to register: {', '.join(unknown)}")
        self._live_updates, self._start = live_updates, start
        self._changed = threading.Condition()
        self._client: Optional[rpc.Client] = None
        self._attached: Dict[int, Dict[str, Any]] = {}       # each connection's `attach` answer, by its id
        self._links: Dict[int, Any] = {}                     # ... and its link (rpc's)
        self._ended = self._reconnecting = False
        self._why = "not connected yet"
        self._served_at: Optional[str] = None
        for name, made in self._services.items():
            tell_through = getattr(made, "tell_through", None)
            if callable(tell_through):
                tell_through(functools.partial(self._tell, name))
        client = self._open()
        with self._changed:
            self._client = client
        _OPEN.add(self)

    # -- AgentAPI's calls answered here, not by the agent service

    def shutdown(self, *, timeout: Optional[float] = None) -> None:
        self._end()

    def rings(self, since: Optional[Version] = None, *, timeout: Optional[float] = None) -> Iterator[Ring]:
        return self._rings(since)

    def serve_at(self, url: str, *, timeout: Optional[float] = None) -> None:
        self._served_at = url                              # told again on each connection
        self._ask("serve_at", {"url": url}, None, None, timeout)

    # -- a call over the connection now

    def _ask(self, op: str, args: Optional[Mapping[str, Any]], key: Optional[str], lane: Optional[str],
             timeout: Optional[float]) -> Any:
        """`op` asked of the agent service: its answer as JSON gave it, or a feed of its items (`_Feed`); a read asked
        again on the next connection where the one it was asked on ends first (READS)."""
        loopback.text_keys(args, f"{op}'s arguments")
        for again in range(ASKED_AGAIN, -1, -1):
            client = self._connected()
            try:
                got = client.call(op, args, key=key, lane=lane, timeout=timeout)
            except rpc.Error as exc:
                made = agent_error(exc)
                if isinstance(made, Lost) and again and op in READS and not self._ended:
                    continue
                raise made from None
            return _Feed(cast("rpc.Feed[Any]", got)) if isinstance(got, rpc.Feed) else got
        raise Lost(self._why)                                  # (not reached: the last try raises)

    def _rings(self, since: Optional[int]) -> Iterator[Ring]:
        """The agent service's changes, across connections: each of its changes after the version it said it was at
        as it was attached -- after one change of everything at that version, on every connection but the first, where
        only when `since` is not that version (None: from now on, whatever it is)."""
        first = True
        while not self._ended:
            try:
                client = self._connected()
            except AgentAPIError:
                continue                                    # still away: wait again, unless ended
            link = self._links.get(id(client))
            if link is None:                                # (left meanwhile: the next connection, unless ended)
                time.sleep(RETRY)
                continue
            at = int(self._attached.get(id(client), {}).get("version") or 0)
            if not first or since not in (None, at):
                yield Ring(v=at)
            first = False
            feed = None
            try:
                feed = client.call("rings", {"since": at})
                for item in feed:
                    yield typed(Ring, item)
            except rpc.Error:
                pass
            finally:
                if isinstance(feed, rpc.Feed):
                    feed.close()
            link.closed.wait()                                # its end: the agent service going, then connected again

    # -- the connection

    def _link_of(self, client: rpc.Client) -> Any:
        """The connection `client` was made with (one only: it is not made again, `reconnect` off)."""
        return self._links[id(client)]

    def _connected(self) -> rpc.Client:
        """The connection now, waited for (CONNECT_WAIT) while it is being made again. Refused: none."""
        end = time.time() + CONNECT_WAIT
        with self._changed:
            while self._client is None or not self._client.connected:
                if self._ended:
                    raise Refused("this platform's connection to the agent layer is closed")
                left = end - time.time()
                if left <= 0:
                    raise Refused(f"the agent layer's agent service for {self._home} is not reachable ({self._why}); "
                                  f"its log: {daemon.paths(self._home)['log']}")
                self._changed.wait(min(left, 1.0))
            return self._client

    def _handlers(self) -> Dict[str, Any]:
        return handlers_for(self._services)

    def _open(self) -> rpc.Client:
        """A connection to the agent service, its hello said (its services named), attached once what was queued for
        it is told: the agent service started if none runs (`start`). Mismatch: it speaks another version of
        agent_api. Refused: it cannot be reached."""
        client = self._reach()
        self._links[id(client)] = client.connect()
        try:
            attached = client.call("attach", {}, timeout=READY_WAIT)
        except rpc.Error as exc:
            client.close()
            self._links.pop(id(client), None)
            if isinstance(exc, rpc.TimedOut):
                raise Refused(f"the agent layer's agent service for {self._home} did not say it was ready: "
                              f"{exc.message}") from None
            raise agent_error(exc) from None
        self._attached[id(client)] = dict(attached or {})
        if self._served_at:
            client.call("serve_at", {"url": self._served_at}, timeout=None)
        link = self._link_of(client)
        threading.Thread(target=self._watch, args=(client, link), name="agent-client-watch", daemon=True).start()
        return client

    def _connect_once(self, path: str) -> rpc.Client:
        return rpc.Client(path, interface=agent_api.INTERFACE, version=agent_api.VERSION, caller="platform",
                          hello={"side": "application", "home": self._home, "pid": os.getpid(),
                                 "services": sorted(self._services)},
                          handlers=self._handlers(), timeout=None, connect_wait=0.05, reconnect=False,
                          name="agent-client")

    def _reach(self) -> rpc.Client:
        """The agent service's socket, connected: the agent service started (detached) where none runs, and waited for
        -- but not once this client has ended, nor, connecting again, for a home since removed."""
        path = daemon.paths(self._home)["socket"]
        started, end = None, time.time() + START_WAIT
        while True:
            why: Any = "no socket"
            if os.path.exists(path):
                try:
                    return self._connect_once(path)
                except rpc.Mismatch as exc:
                    raise Mismatch(refusal(exc.message)) from None
                except rpc.Error as exc:
                    why = exc.message
                except OSError as exc:                      # the path too long for a socket, ...
                    raise Refused(f"can't reach the agent layer's agent service at {path}: {exc}") from None
            if not self._start or self._ended:
                raise Refused(f"no agent service of the agent layer runs for {self._home} ({why})")
            if self._start == WAIT:                         # the supervisor's to start: waited for
                if time.time() > end:
                    raise Refused(f"the agent service for {self._home} did not listen in {START_WAIT:g}s; its log: "
                                  f"{daemon.paths(self._home)['log']}")
                time.sleep(RETRY)
                continue
            if self._client is not None and not os.path.exists(daemon.paths(self._home)["lock"]):
                raise Gone(f"the home {self._home} is gone (its agent service's lock with it): none started for it")
            if daemon.running(self._home) is None and (started is None or started.poll() is not None):
                if started is not None and started.returncode not in (0, daemon.ALREADY_RUNS):
                    tail = _log_tail(self._home)
                    raise Refused(f"the agent layer's agent service for {self._home} did not start"
                                  + (f":\n{tail}" if tail else ""))
                started = start_daemon(self._home, self._live_updates)     # (again, where another ran as it started)
            if time.time() > end:
                raise Refused(f"the agent layer's agent service for {self._home} did not listen in {START_WAIT:g}s; "
                              f"its log: {daemon.paths(self._home)['log']}")
            time.sleep(RETRY)

    def _watch(self, client: rpc.Client, link: Any) -> None:
        link.closed.wait()
        self._lost(client, link.why)

    def _lost(self, client: rpc.Client, why: str) -> None:
        """A connection ended: made again, in a thread of its own, unless this one was ended."""
        with self._changed:
            if client is not self._client or self._ended:
                return
            self._why = why
            self._changed.notify_all()
            if self._reconnecting:
                return
            self._reconnecting = True
        print(f"platform: the agent layer's agent service went away ({why}): connecting again", file=sys.stderr,
              flush=True)
        threading.Thread(target=self._reconnect, name="agent-client-reconnect", daemon=True).start()

    def _reconnect(self) -> None:
        said = None
        while not self._ended:
            try:
                client = self._open()
            except (AgentAPIError, OSError) as exc:
                if str(exc) != said:
                    said = str(exc)
                    print(f"platform: not connected to the agent layer's agent service yet: {exc}", file=sys.stderr,
                          flush=True)
                with self._changed:
                    self._why = str(exc)
                time.sleep(2.0 if isinstance(exc, (Mismatch, Gone)) else RETRY)
                continue
            with self._changed:
                ended = self._ended
                if not ended:
                    self._client, self._reconnecting = client, False
                    self._changed.notify_all()
            if ended:                                   # ended meanwhile: left as `_end` leaves it
                self._leave(client)
                return
            print(f"platform: connected to the agent layer's agent service again (pid {client.server.get('pid')})",
                  file=sys.stderr, flush=True)
            return

    def _end(self) -> None:
        """This connection ended, and its feeds; the agent service goes on -- but for STOPS_WITH_PLATFORM, where it is
        stopped once no other connection is left to it."""
        with self._changed:
            if self._ended:
                return
            self._ended = True
            client = self._client
            self._changed.notify_all()
        if client is not None:
            self._leave(client)

    def _leave(self, client: rpc.Client) -> None:
        """The connection `client` closed, as the client ends: the agent service stopped with it (STOPS_WITH_PLATFORM)
        if it leaves no other connection to it."""
        alone = False
        if client.connected and os.environ.get(STOPS_WITH_PLATFORM, "") not in ("", "0") \
                and not self._attached.get(id(client), {}).get("supervised"):   # (the supervisor's: it ends with the
            try:                                                                 # platform there)
                alone = client.call("leave", {}, timeout=10.0) == 0             # no other connection left
            except rpc.Error:
                alone = False
        client.close()
        self._attached.pop(id(client), None)
        self._links.pop(id(client), None)
        if alone:
            daemon.stop(self._home)

    def _daemon(self, call: str) -> Any:
        """One of the agent service's own ops (`leave`, `version`), not AgentAPI's."""
        try:
            return self._connected().call(call, {})
        except rpc.Error as exc:
            raise agent_error(exc) from None

    # -- what the agent service calls of the application

    def _tell(self, service: str, call: str, **args: Any) -> None:
        """An op of the service's told the agent service (`tell_through`: the contributions' `listed`), while
        connected: dropped while not."""
        client = self._client
        if client is None or not client.connected or self._ended:
            return
        try:
            getattr(agent_api.Client(client), call)(**args)
        except (rpc.Error, AttributeError, TypeError):
            pass
