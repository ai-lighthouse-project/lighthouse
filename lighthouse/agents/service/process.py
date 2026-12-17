"""`python -m lighthouse.agents.service [--home H] [--no-live-updates] [--stop]`: the agent service, the agent layer in its
own process (DESIGN.md, "The daemon"; "Steps 16-21", 3.3), so that restarting the platform leaves its agents running --
and, under the supervisor, so that restarting it leaves them running too.

SUPERVISED (`lighthouse start`: the supervisor started it, with "client": its LIGHTHOUSE_SUPERVISOR and token): its agents'
terminals and headless processes are the supervisor's (lighthouse/agents/execution/runtime/drivers/held.py), as are the context
service (lighthouse/agents/context/service.py: ensured here, through the supervisor, unless it runs) and the hook servers
its launches start. On SIGTERM it lets go of its agents -- none ended, no end recorded -- and ends; the supervisor
starts it again, and it takes back what the supervisor held meanwhile (the registry's `reattach`: each terminal read
from its ring, drawn whole again before anything is typed into it). It ends too once the supervisor is gone (its
lifeline, lighthouse/core/lifeline.py, or its connection), its agents gone with it. A home marked as a copy
(lighthouse/core/home.py's COPY_MARK) has the stub stand in for every harness here, whatever the environment says.
ALONE (a test's, `python -m lighthouse.agents.service` by hand, the platform starting one where it finds none): it holds
its agents itself, and its end ends them, as below.

DECLARED (`declared()`, core/services' Service "agents": its socket run/lighthouse.sock, needing the log service,
restarted always, given a supervisor token of its own): `lighthouse start` starts it, `lighthouse restart --agents` starts it
again on the code on disk (a process of its name not started from this declaration -- one of before -- replaced).

It builds the agent side (`build`, below: the one place the agent layer's parts are made and wired) with the
application's callbacks made over the socket (Remote: each call made of the application connected, or as callbacks.py's
rule says while none is), follows the log (`start_watching`), and only then serves AgentAPI -- its interface
lighthouse/agents/protocols/agent_api.json, utils/rpc's frames -- on the home's run/lighthouse.sock (mode 0600) to the
applications that connect: the platform, through lighthouse/agents/service/client.py, which starts it, detached,
when none runs. A connection's hello names its caller and the services it answers; its `attach` is answered once what
was called back while none was connected has been told it. Each request runs on a thread of its own (no lanes: a call
back made while a call waits is answered meanwhile); a feed ends at its next item once its client cancels it or goes. It
holds the agents' processes and their terminals.

    one per home      it holds run/agents.lock (flock) while it runs, and writes its pid in run/agents.pid
                      (service/files.py's `paths`); a second one for the home exits at once, saying which runs
    its log           logs/agents.log: what it says, and its output and errors
    its end           SIGTERM (or SIGINT, SIGHUP), `--stop`, or its socket or its lock gone (its home removed -- the
                      socket of a home at a long path is in the temporary folder: core's home.py's `socket_path` -- or
                      replaced): its connections closed, the agent side shut down -- every agent's process ended, as the
                      platform's end did before; under the supervisor, let go of -- its socket and pid file removed.
                      The platform's going does not end it.

THE WIRING: `build` makes the agent side's parts and hands them to one another -- the one place in the agent layer
where that is done (tests/test_layers.py) -- and `start_watching` and `shutdown` start and stop what follows ag, and
flip the process's switches (actions.py's `keep`, home_index.py's `keep`); the daemon runs them, and so does a platform
with the agent layer in its own process (api/local's `build`, `start_watching`, `shutdown`). No part finds another
through a module's global: each is given what it reads of the others (coordination its records of agents, the
runtime what a coordinator agent is told, each read of the home the state follower and the application's titles).

What it answers itself, of AgentAPI's: `start_watching` (it follows the log from its start: nothing more), `serve_at`
(where the newest application that said so serves: where agents' `lighthouse actors` reach it) and `shutdown` (refused:
it stops as above). And its own ops (agent_api.json's group "service"): `attach` (above), `leave`, the connection asking
no longer counted, how many others are left answered (a platform that stops the agent service with it, as the tests'
do, stops it only when none is); `version`, how far its `rings` have gone (the tests' `testing.version`); `listed`,
one of the application's tool servers listed its tools.
"""

import argparse
import collections.abc
import fcntl
import functools
import json
import os
import signal
import subprocess
import sys
import threading
import time
import io
from typing import TYPE_CHECKING, Any, Callable, Dict, Iterator, List, Optional, Set, Tuple, cast

from lighthouse.core.services import Service
from lighthouse.utils import processes, rpc
from lighthouse.utils.rpc import frames

if TYPE_CHECKING:
    from lighthouse.agents.service.handlers import AgentParts, LocalAgentAPI
    from lighthouse.agents.model.ports import Application, ContributionsProvider

NAME = "agents"             # its name in the supervisor
SOCKET = "lighthouse.sock"     # in the home's run/ (core's home.py's `agents_socket`)
LOG = "agents.log"          # in the home's logs/

START_WAIT = 60.0           # how long `ensure` waits for one it started to answer (it builds the agent side first)
STOP_WAIT = 30.0            # how long the supervisor gives it to let go of its agents
DRAIN_WAIT = 8.0            # (37.3a) how long a stop lets the calls already read finish (`_stop`): within STOP_WAIT
UP_WATCH = 3.0              # (step 43, I3) how often which instances are up is read again from the router (`_watch_instances`)
LOCK_WAIT = 2.0             # how long a starting daemon tries for the home's lock (another may only be looking at it)
STOPS_WITH_PLATFORM = "LIGHTHOUSE_DAEMON_STOPS_WITH_PLATFORM"   # the tests': "1", stopped with its last platform
ALONE_GRACE = 5.0           # how long such a daemon waits for a platform to connect again before it stops
CALL_BACK_WAIT = 120.0      # how long a call back waits for the application's answer, before it is taken as away
SOCKET_CHECK = 2.0          # how often it looks that its socket is still its own
MISSING = object()


def declared(live_updates: bool = True) -> Service:
    """The agent service as core/services runs it (module doc): one process -- it holds runners and terminals --
    on run/lighthouse.sock, needing the log service, restarted always, a client of the supervisor's (its agents' terminals
    are held there), stopped before the others (stop_order). (32.3d2) It may `connect` -- a stream to a socket or port
    on the supervisor's machine, or a client's through its link: a context source's copy there (sources/clients.py) --
    as the platform may; what it starts does not (their specs say no `connect`: DESIGN.md 32.3d2)."""
    return Service(NAME, "lighthouse.agents.service", SOCKET, needs=("log",), restart="always", stop_wait=STOP_WAIT,
                   log=LOG, labels={"kind": "agent_service", "live_updates": live_updates},
                   args=() if live_updates else ("--no-live-updates",),
                   start_wait=START_WAIT, stop_order=-1, client=True, more={"connect": True})


class _Clients:
    """(32.3d2) What the context sources' hosting is told of the clients (sources/clients.py's Clients), from this
    layer, which may read the runtime: each agent run on a client and whether a run of it is live, the machines the
    home lists, a client's supervisor (on_machine.py's There: this process's client of it), a source's spec worked out
    there."""
    LIVE = ("starting", "running", "idle", "terminal")

    def __init__(self, home: str):
        self.home = home

    def placed(self) -> Dict[str, Tuple[str, bool]]:
        from lighthouse.agents.execution.runtime import agents
        return {a.id: (a.machine, str(a.status) in self.LIVE) for a in agents.every() if a.machine}

    def listed(self) -> Set[str]:
        from lighthouse.core.machines import store
        return {str(e["name"]) for e in store.load(self.home)}

    def supervisor(self, machine: str) -> Any:
        from lighthouse.agents.execution.runtime import on_machine
        return on_machine.There(machine).client()

    def source_spec(self, machine: str, name: str, token: str) -> Dict[str, Any]:
        from lighthouse.agents.execution.runtime import on_machine
        return on_machine.There(machine).source_spec(name, token)


class Lost(Exception):
    """A call back's connection ended, or it was not answered in time: nothing known of it."""


def made_plain(value: Any, where: str) -> Any:
    """`value` as JSON takes it (model/plain.py's `plain`); TypeError for a dict keyed by what is not text."""
    from lighthouse.agents.protocols import loopback
    from lighthouse.agents.model.plain import plain
    made = plain(value)
    loopback.text_keys(made, where)
    return made


def rpc_error(exc: BaseException) -> rpc.Error:
    """An exception as it goes over the socket: an AgentAPIError its kind, message and details; any other the kind
    "error", its words (errors.py's form, as the agent layer's client makes it again)."""
    from lighthouse.agents.model.errors import AgentAPIError
    if isinstance(exc, rpc.Error):
        return exc
    if isinstance(exc, AgentAPIError):
        return rpc.Error(str(exc), exc.details, kind=exc.kind)
    kind = getattr(exc, "rpc_kind", None)           # (the database service not answering: its kind and details,
    if isinstance(kind, str) and kind:              # client.py's DbDown -- said so to the platform, step 38.3)
        return rpc.Error(str(exc), dict(getattr(exc, "rpc_details", None) or {}), kind=kind)
    return rpc.Error(str(exc), {}, kind=AgentAPIError.kind)


def answered(local: "LocalAgentAPI", call: str, args: Dict[str, Any]) -> Any:
    """An AgentAPI call of the agent side `local`, its arguments (as JSON gave them) made their types again, its answer
    plain -- a feed's items, each as it comes (`_items`)."""
    from lighthouse.agents.protocols import loopback
    value = getattr(local, call)(**loopback.arguments(call, args))
    if isinstance(value, collections.abc.Iterator):
        return _items(call, cast(Iterator[Any], value))
    return made_plain(value, f"{call}'s answer")


def _items(call: str, items: Iterator[Any]) -> Iterator[Any]:
    """A feed's items, each plain as it comes; its own iterator closed once the feed ends (cancelled, its client gone:
    at its next item)."""
    try:
        for item in items:
            yield made_plain(item, f"{call}'s item")
    except GeneratorExit:
        raise
    except Exception as exc:  # noqa: BLE001
        raise rpc_error(exc) from None
    finally:
        close = getattr(items, "close", None)
        if close is not None:
            close()


def serve_here(local: "LocalAgentAPI", path: str) -> rpc.Server:
    """The agent side `local`, made in this process -- a platform's that runs its agent layer in its own process, as
    the tests' do -- served on `path` as the agent service serves its own: AgentAPI's calls, each answered as its caller
    (callers.py), so that its agents' `lighthouse actors` reach it at the home's socket (core's home.py `agents_socket`).
    None of the agent service's own ops, nor calls back: the application is in this process. -> the server, started
    (its `stop` ends it)."""
    from lighthouse.agents.protocols import declared as calls
    from lighthouse.agents.service import callers

    def call(op: str, /, **args: Any) -> Any:
        with callers.answering(rpc.current()):
            try:
                return answered(local, op, args)
            except Exception as exc:  # noqa: BLE001 - every error goes back, as its kind
                raise rpc_error(exc) from None
    def own(op: str, /, **_: Any) -> Any:
        raise rpc.Refused(f"{op}: the agent service's own, and this is its agent layer served in a platform's process")
    handlers: Dict[str, Any] = {name: functools.partial(call, name) for name in calls.CALLS}
    handlers.update({name: functools.partial(own, name) for name in calls.SERVICE})
    os.makedirs(os.path.dirname(path), exist_ok=True)
    return rpc.serve(path, calls.interface(), handlers, check_args=False, caller=callers.caller,
                     hello={"side": "agent layer, in a platform's process"}, name="agent-layer-here")


def say(text: str) -> None:
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} agent daemon {os.getpid()}: {text}", flush=True)


class Connection:
    """One connection: its link (rpc's), and what its application said of itself in its hello."""

    def __init__(self, link: Any, pid: Optional[int] = None, services: Optional[Set[str]] = None):
        self.link = link
        self.pid = pid
        self.services: Set[str] = set(services or ())   # the services it answers: an application, if any
        self.url: Optional[str] = None             # where it serves (`serve_at`)


class Remote:
    """A service the application registered (lighthouse/agents/protocols/callbacks.py), as the agent layer calls it: each
    call made of the newest application connected; with none, as the call's rule says (the daemon's `call_back`)."""

    def __init__(self, daemon: "Daemon", service: str):
        self._daemon, self._service = daemon, service

    def __getattr__(self, call: str) -> Any:
        from lighthouse.agents.protocols import callbacks
        if call.startswith("_") or call not in callbacks.calls(self._service):
            raise AttributeError(f"{self._service} has no call {call!r}")
        return functools.partial(self._daemon.call_back, self._service, call)


class RemoteContributions(Remote):
    """The application's contributions: `launch` a call back; `listed` answered here, from what the application told
    of its tool servers' listings (the event `listed`: each server by its url)."""

    def listed(self, session: Dict[str, Any], server: Any) -> Optional[float]:
        return self._daemon.listed.get(server.url)


#: (step 43, I2) The calls that drive an agent or its terminal: asked of the Lighthouse instance that holds the agent where
#: that is another (agents.py's `mine`), through the server's router. What only reads the server's data is answered
#: where it is asked; a terminal's live output (`output`, a feed) is not passed on yet.
ROUTED = frozenset({"send", "stop", "close", "answer", "discard", "open_terminal", "rename", "reopen", "type",
                    "resize", "output_after"})      # (not `put_away`: an agent is put away by its own instance alone)
#: (step 45) What is answered here of an agent whose Lighthouse instance was removed from the server (agents.py's `gone`):
#: its close (`stop`) and its discard; anything else of it refused plainly (instances.py's REMOVED). One whose instance is
#: merely down is asked of it as before -- refused while it is down.
REMOVED_OK = frozenset({"stop", "discard"})
#: (step 43, I5b) What one instance's platform asks of another's (AgentAPI's `route`): passed through the router as this
#: op, {op, args}, and answered there by that instance's platform (its call back `routed`).
PLATFORM = "platform"
LAUNCH_READY = 5.0
LAUNCH_RETRY = 0.05

class Daemon:
    def __init__(self, home: str, live_updates: bool = True, socket_path: Optional[str] = None):
        from lighthouse.agents.service import files
        self.home, self.live_updates = home, live_updates
        self.where = files.paths(home)
        if socket_path:
            self.where["socket"] = socket_path
        self.stopping = threading.Event()
        self.lock = threading.Lock()                # the connections, the queue, the last answers
        self.attaching = threading.Lock()           # one application told what was queued at a time
        self.connections: List[Connection] = []     # every one open, oldest first
        self.applications: List[Connection] = []    # those that registered services, told what was queued: newest last
        self.queued: List[Tuple[str, str, Dict[str, Any]]] = []   # call backs made while none was connected, in order
        self.last: Dict[Tuple[str, str, str], Any] = {}          # each read's last answer, by its arguments
        self.listed: Dict[str, float] = {}          # when each of the application's tool servers (by url) last listed
        self.local: Optional["LocalAgentAPI"] = None
        self.server: Optional[rpc.Server] = None
        self.router: Optional[Any] = None           # (step 43) its instance's link to the server's router: a split home's
        self.inode: Optional[int] = None
        self.lock_inode: Optional[int] = None       # its lock's, in the home: gone with the home, wherever its socket is
        self.started = time.time()
        self.supervisor = None                      # the supervisor's client, where one started it (`_supervised`)
        self.own_log = None                         # the log service it started itself, running alone (`_log_service`)
        self.sources = None                         # the context sources' host (`_sources`), under a supervisor

    def _supervised(self) -> None:
        """Under the supervisor that started it (module doc): its client, used by every driver and launch of this
        process; the context service ensured through it (core/services); its lifeline watched; a copied home's stub."""
        from lighthouse.core import home as homes, lifeline
        from lighthouse.core.clients import supervisor as sv
        if homes.is_copy(self.home) and os.environ.get("LIGHTHOUSE_STUB_HARNESS", "").strip() in ("", "0"):
            os.environ["LIGHTHOUSE_STUB_HARNESS"] = "1"
            say("this home is a copy (copy.json): the stub stands in for every harness")
        given = sv.supervised()
        if given is None:
            return
        self.supervisor = sv.Client(given[0], given[1], on_lost=self._supervisor_lost)
        sv.use(self.supervisor)
        lifeline.watch()
        self._log_service()
        from lighthouse.agents.context import service as context_service
        try:
            said = context_service.ensure(self.home, self.supervisor)
        except Exception as exc:  # noqa: BLE001 - never in the way of the agents: its clients answer {"error"}
            said = f"the context service was not started: {exc!r}"
        if said:
            say(said)
        say(f"supervised (supervisor pid {self.supervisor.hello.get('pid')}): its agents held there")

    def _log_service(self) -> None:
        """The home's log service (lighthouse/core/log/service.py): through the supervisor, unless it runs (`lighthouse start`
        starts it first: core/services' `ensure`, its declaration the log's); or, where this service runs alone, one
        of its own, ending with it -- unless one answers for the home already; an instance's (DESIGN.md, step 42) its
        server's, run by the server's own supervisor, waited for at its socket and never started here. Its socket then
        named in this process's environment, which its writes (lighthouse/core/log/writer.py) and what it starts -- the
        context service, the hook relays, the harnesses and the context code's commands -- go by."""
        from lighthouse.core import home as homes, services
        from lighthouse.core.clients import log as log_client
        from lighthouse.core.log import service as log_service
        path = homes.log_socket(self.home)
        if homes.is_instance(self.home):
            said = ("" if log_client.wait_for(path, log_service.START_WAIT) else
                    f"the server's log service does not answer at {path}: start it with lighthouse server start")
        elif self.supervisor is not None:
            from lighthouse.core.clients import supervisor as sv
            said = services.ensure(log_service.declared(), self.home, self.supervisor,
                                   env=sv.without_own(dict(os.environ))).said
        elif log_client.ping(path):
            said = f"the log service answers at {path} (another's)"
        else:
            spec = services.spec(log_service.declared(), self.home, dict(os.environ), self.home)
            os.makedirs(os.path.dirname(spec["log"]), exist_ok=True)
            with open(spec["log"], "ab") as out:
                self.own_log = subprocess.Popen(spec["argv"] + ["--parent", str(os.getpid())], env=spec["env"],
                                                cwd=spec["cwd"], stdin=subprocess.DEVNULL, stdout=out, stderr=out,
                                                start_new_session=True)
            said = (f"the log service answers at {path} (its own, pid {self.own_log.pid})"
                    if log_client.wait_for(path, log_service.START_WAIT) else
                    f"the log service it started (pid {self.own_log.pid}) did not answer at {path}; its log: "
                    f"{spec['log']}")
        os.environ[log_client.ENV] = path
        # (step 38) the home's databases read and written through its database service, served by the same process:
        # this one's and what it starts (agents, their hooks and executors) -- the home's, whatever this was started with
        from lighthouse.core.db import client as db_client
        os.environ[db_client.ENV] = homes.db_socket(self.home)
        if said:
            say(said)

    def _sources(self) -> None:
        """The context sources (lighthouse/agents/context/sources/hosting.py): under the supervisor, each started through
        it unless it runs, and hosted here -- what they ask answered, their watches handed to them (watched.py's
        Feed)."""
        if self.supervisor is None:
            return
        from lighthouse.agents.context.sources.hosting import Hosting
        from lighthouse.agents.knowledge.history.watched import Feed
        from lighthouse.core.clients import supervisor as sv
        try:
            self.sources = Hosting(self.home, Feed(self.home), say=say, env=lambda: sv.without_own(dict(os.environ)),
                                   clients=_Clients(self.home))
            self.sources.start()
        except Exception as exc:  # noqa: BLE001 - never in the way of the agents
            say(f"context sources not hosted: {exc!r}")

    def _supervisor_lost(self, why: str) -> None:
        if not self.stopping.is_set():
            say(f"the supervisor's connection ended ({why}): its agents are gone with it; stopping")
            self.stopping.set()

    def _upkeep(self) -> None:
        """What the harnesses' launches left for runs that have ended -- codex's per-run profiles -- cleaned up once,
        off the start's way (runtime/launch.py's `upkeep`)."""
        def run() -> None:
            from lighthouse.agents.execution.runtime import launch
            for line in launch.upkeep():
                say(line)
        threading.Thread(target=run, name="agent-daemon-upkeep", daemon=True).start()

    # -- the runs still on the old rule (32.3a: lighthouse/agents/execution/runtime/old_rule.py)

    def _old_rule(self) -> None:
        """The runs live now with no run token listed, once (old_rule.py's `take`): those this service holds, waiting
        to be started again once their turn is over; those the home shows open that it did not start, kept. Never in
        the way of the agents: a failure is said, and the rule of before stays for every run until a start lists them."""
        from lighthouse.agents.execution.runtime import agents as started, old_rule, run_tokens
        local = self.local
        if local is None:
            return
        try:
            if old_rule.taken():
                return
            parts = local.parts
            live = parts.execution.live() if parts.sessions is not None else []
            rows = {a.id: a for a in started.every()}
            home: Dict[str, Any] = local.home_agents()
            groups: List[Dict[str, Any]] = list(home.get("gatherers") or [])
            listed: List[Dict[str, Any]] = [{**cast(Dict[str, Any], a), "group": g["name"]}
                                            for g in groups for a in cast(List[Any], g.get("agents") or [])]
            ids = set(live) | {str(a.get("channel") or "") for a in listed}
            tokened = run_tokens.tokened(ids)
            waiting = {a: (rows[a].group if a in rows else "") for a in old_rule.live_tokenless(live, tokened)}
            kept = old_rule.outside(listed, set(rows), tokened, time.time())
            if old_rule.take(waiting, kept):
                say(f"run tokens: {len(waiting)} run(s) from before are started again with one once their turn is over"
                    + (f"; {len(kept)} started outside the agent service keep the old rule until they end" if kept
                       else "") + " (`lighthouse status` lists them)")
        except Exception as exc:  # noqa: BLE001 - said; nothing listed: every run keeps the rule of before meanwhile
            say(f"run tokens: the runs from before not listed ({exc!r}): every run keeps the old rule meanwhile")

    def _stored(self) -> None:
        """The live runs whose registration holds a run token listed, once (32.3c0: old_rule.py's `take_stored`): those
        this service holds, started again like the waiting ones; every other registration holding one (no run of it
        live) written again without it at once. Never in the way of the agents: a failure is said, and the relay goes
        on serving each with the token its registration holds until a start lists them."""
        from lighthouse.agents.execution.harnesses import executor
        from lighthouse.agents.execution.runtime import agents as started, old_rule
        from lighthouse.core import home
        local = self.local
        if local is None:
            return
        try:
            if old_rule.stored_taken():
                return
            parts = local.parts
            live = set(parts.execution.live() if parts.sessions is not None else [])
            holding = executor.stored(home.HOME)
            rows = {a.id: a for a in started.every()}
            stored = {a: (rows[a].group if a in rows else "") for a in holding if a in live}
            if old_rule.take_stored(stored):
                for agent in holding:
                    if agent not in stored:
                        executor.unstore(home.HOME, agent)
                if holding:
                    say(f"run tokens: {len(stored)} run(s) launched before the relay kept none are started again once "
                        f"their turn is over; {len(holding) - len(stored)} registration(s) of runs no longer live "
                        f"written again without their token")
        except Exception as exc:  # noqa: BLE001 - said; the relay serves each as before meanwhile
            say(f"run tokens: the runs whose registration holds a token not listed ({exc!r})")

    def _old_rule_due(self) -> None:
        """Every TICK seconds, the waiting runs whose turn is over started again with a token, and those that ended
        dropped (old_rule.py's `due`)."""
        from lighthouse.agents.execution.runtime import old_rule, run_tokens
        local = self.local
        if local is None or local.parts.sessions is None:
            return
        execution = local.parts.execution

        def status(group: str, agent: str) -> Optional[Dict[str, Any]]:
            try:
                got = local.home_records(group, [agent]) if group else []
            except Exception:  # noqa: BLE001 - not read now: the next look
                return None
            return dict(got[0]) if got else None
        from lighthouse.agents.execution.harnesses import executor
        from lighthouse.core import home
        due = old_rule.Due(held=execution.run_now, status=status, put_away=execution.put_away,
                           terminal=lambda agent, cols, rows, full: execution.terminal(agent, cols, rows, full),
                           tokened=run_tokens.tokened, say=lambda text: say(f"run tokens: {text}"),
                           unstore=lambda agent: executor.unstore(home.HOME, agent))
        while not self.stopping.wait(old_rule.TICK):
            try:
                if old_rule.rows():
                    old_rule.due(due)
            except Exception as exc:  # noqa: BLE001 - said; the next look tries again
                say(f"run tokens: the runs on the old rule not looked at ({exc!r})")

    # -- its life

    def run(self) -> None:
        self._supervised()                          # its agents the supervisor's, where one started it
        if self.supervisor is None:
            self._log_service()                     # (under one: as it took its client)
        self.local = build(self.live_updates,      # (the application's services, called back: proxies of their Protocols)
                           contributions=cast("ContributionsProvider", RemoteContributions(self, "contributions")),
                           application=cast("Application", Remote(self, "application")),
                           registration_lost=self.stopping.set)
        if self.supervisor is not None:
            taken = self.local.parts.execution.reattach()
            if taken:
                say(f"took back {len(taken)} agent(s) the supervisor held: {', '.join(t[:8] for t in taken)}")
        self.local.start_watching()
        self._old_rule()                            # (32.3a) once, before any call is answered: runs from before listed
        self._stored()                              # (32.3c0) once: runs whose registration holds a token listed
        self._upkeep()
        self._sources()
        self._listen()                              # served once it is built: a client waits for its socket
        self._join_router()                         # (step 43) a split home's: what is asked of another instance's agents
        self._watch_settings()                      # (step 43, I4) and its settings kept in step with the server's
        say(f"serving {self.where['socket']} for {self.home} (agent_api {self._interface().version}; live updates: "
            f"{self.live_updates}; the log followed by {self.local.listening()})")
        threading.Thread(target=self._watch_socket, name="agent-daemon-socket", daemon=True).start()
        threading.Thread(target=self._old_rule_due, name="agent-daemon-old-rule", daemon=True).start()
        try:
            while not self.stopping.wait(1.0):
                pass
        finally:
            self._stop()

    @staticmethod
    def _interface() -> rpc.Interface:
        from lighthouse.agents.protocols import declared as calls
        return calls.interface()

    def _listen(self) -> None:
        """AgentAPI served on its socket (a daemon's before, ended, replaced: this one holds the lock), mode 0600."""
        self.server = self._server(self.where["socket"])
        self.inode = self.server.inode
        try:
            self.lock_inode = os.stat(self.where["lock"]).st_ino
        except OSError:
            self.lock_inode = None                  # (none taken: a daemon made by a test)

    def _server(self, path: str) -> rpc.Server:
        """AgentAPI and its own ops served on `path`, each call answered as its caller (callers.py's `caller`: the
        platform, or an agent as itself)."""
        from lighthouse.agents.service import callers
        return rpc.serve(path, self._interface(), self._handlers(), check_args=False, caller=callers.caller,
                         hello={"side": "agent layer", "home": self.home}, name="agent-daemon")

    def _watch_socket(self) -> None:
        while not self.stopping.wait(SOCKET_CHECK):
            try:
                ours = os.stat(self.where["socket"]).st_ino == self.inode
                if ours and self.lock_inode is not None:
                    ours = os.stat(self.where["lock"]).st_ino == self.lock_inode
            except OSError:
                ours = False
            if not ours:
                say("its socket or its lock is gone (its home removed, or another took its place): stopping")
                self.stopping.set()

    def _watch_settings(self) -> None:
        """(step 43, I4) A split home's settings kept in step with its server's every WATCH s (runtime's shared_settings.py's
        `sync`): this instance's changes given to the server, the others' written into its files. A whole home: none."""
        from lighthouse.agents.execution.runtime import shared_settings as shared
        if not shared.sharing(self.home):
            return

        def keep() -> None:
            last = ""
            while not self.stopping.wait(shared.WATCH):
                if self._registration_pending():
                    continue
                try:
                    for line in shared.sync(self.home):
                        say(f"settings: {line}")
                    last = ""
                except Exception as exc:  # noqa: BLE001 - the database service away: tried again next time
                    if str(exc) != last:
                        say(f"settings not synced with the server's now: {exc}")
                        last = str(exc)
        threading.Thread(target=keep, name="settings-shared", daemon=True).start()

    def _join_router(self) -> None:
        """(step 43, I2) A split home's instance joins its server's router (lighthouse/core/router/link.py: kept joined, again
        by itself after a restart), answering what another instance asks of its agents (`_routed`); what is asked here of
        another instance's agents is sent to that one through it (`_answer`). A whole home -- its server's only
        instance -- joins none: every agent there is its own."""
        from lighthouse.agents.execution.runtime import agents, instances
        from lighthouse.core import home as homes
        from lighthouse.core.router.link import RouterLink
        if not homes.is_instance(self.home) or agents.own_instance is None:
            return
        row = instances.get(agents.own_instance) or {}
        self.router = RouterLink(homes.router_socket(self.home), agents.own_instance, str(row.get("name") or ""), self.home,
                                 self._routed, said=say).start()
        instances.route_by(self._route_platform)    # (I5b) a platform's ask of another's, sent through it
        instances.ask_by(self._ask_there)          # (2026-12-15) this service's own ask of another's, about its agent
        instances.told_by(self.router.seen)         # (I3) which instances are up: the router's word
        threading.Thread(target=self._watch_instances, name="instances-up", daemon=True).start()

    def _watch_instances(self) -> None:
        """(step 43, I3) Which instances are up, read again from the router every UP_WATCH s: where it changed -- one
        joined, stopped, or gone past the router's grace -- the list is rung, so each page reads its home again and shows
        another instance's agents running or not. Nothing is written: an instance's going leaves no event."""
        from lighthouse.agents.execution.runtime import instances
        last = instances.seen_again()
        while not self.stopping.wait(UP_WATCH):
            now = instances.seen_again()
            if now != last:
                last = now
                try:
                    self._api().parts.hub.ring(None, what="list")
                except Exception as exc:  # noqa: BLE001 - not served yet: the next read has it
                    say(f"which instances are up changed; the list not rung: {exc}")
                try:                                # (I5b) the platform reads them again: whose each app is
                    self.call_back("application", "instances_changed")
                except Exception as exc:  # noqa: BLE001 - its next start reads them all the same
                    say(f"which instances are up changed; the platform not told: {exc}")

    def _registration_pending(self) -> bool:
        pending = self.local.parts.registration_pending if self.local is not None else None
        return pending is not None and pending.is_set()

    def _routed(self, frm: str, op: str, args: Dict[str, Any]) -> Any:
        """(step 43, I2) What the instance `frm` asks of one of this instance's agents, through the router: answered as
        it would be here (`_answer`), never passed on again -- an agent this instance does not hold is refused. (I5b)
        What its platform asks of this one's (PLATFORM): asked of this instance's platform, its call back `routed`.
        (2026-12-15) A message one of its agents sends one of this instance's (instances.py's DELIVER): `_delivered`,
        `frm` the instance it came from as the router names it."""
        from lighthouse.agents.execution.runtime import instances
        if self._registration_pending():
            raise rpc.Refused("This Lighthouse is operating locally while its server registration is unconfirmed.")
        if op == PLATFORM:
            try:
                return self.call_back("application", "routed", frm, str(args.get("op") or ""), args.get("args") or {})
            except Exception as exc:  # noqa: BLE001 - every error goes back, as its kind
                raise rpc_error(exc) from None
        if op == instances.DELIVER:
            return self._delivered(frm, args)
        if op not in ROUTED:
            raise rpc.Refused(f"{op}: not asked of another Lighthouse instance's agents")
        return self._answer(op, routed=True, **args)

    def _delivered(self, frm: str, args: Dict[str, Any]) -> Any:
        """(2026-12-15) instances.py's DELIVER from the instance `frm`: answered by this instance's coordination
        (`deliver_routed`, which checks the ask against the home's records before it types anything) -> how the agent's
        session took it; refused as it would be here, a message box that cannot take it said by its `box`. (The
        router let it through as a launch, its group checked: this link's `_serve` refuses it from a router too old
        to.)"""
        from lighthouse.agents.service.handlers.today import today_errors
        try:
            coordination = self._api().parts.coordination
            if coordination is None:
                raise rpc.Refused("this Lighthouse runs no coordination")
            with today_errors():
                return coordination.deliver_routed(frm, dict(args or {}))
        except Exception as exc:  # noqa: BLE001 - every error goes back, as its kind
            raise rpc_error(exc) from None

    def _route_platform(self, to: str, op: str, args: Dict[str, Any], wait: float) -> Any:
        """(I5b) AgentAPI's `route`: `op` of the instance `to`'s platform, through the router -- refused plainly where
        it is not reachable (never this service's own unavailability, which the platform would ask again)."""
        from lighthouse.agents.model.errors import Refused
        if self._registration_pending():
            raise Refused("This Lighthouse is operating locally while its server registration is unconfirmed.")
        if self.router is None:
            raise Refused("this Lighthouse is not joined to its server's router: there is no other instance to ask")
        try:
            result = self.router.call(to, PLATFORM, {"op": op, "args": args}, wait=wait)
        except rpc.Unavailable as exc:
            raise Refused(str(exc)) from None

        if op == "agents.create" and isinstance(result, dict):
            result = cast(Dict[str, Any], result)
            channel = result.get("session_id")
            if isinstance(channel, str) and channel:
                self._wait_for_launch_owner(channel, to)
        return result

    def _ask_there(self, to: str, call: str, args: Dict[str, Any]) -> Any:
        """(instances.py's `ask`) AgentAPI's `call` of the instance `to`'s agent service, through the router: Refused,
        plainly, where it is not reachable."""
        from lighthouse.agents.model.errors import Refused
        if self.router is None:
            raise Refused("this Lighthouse is not joined to its server's router: there is no other instance to ask")
        try:
            return self.router.call(to, call, args)
        except rpc.Unavailable as exc:
            raise Refused(str(exc)) from None

    def _wait_for_launch_owner(self, channel: str, target: str) -> None:
        """The next send must see the same owner that created the session before it can route."""
        from lighthouse.agents.execution.runtime import agents, instances

        end = time.monotonic() + LAUNCH_READY
        owner: Optional[str] = None
        while not self.stopping.is_set():
            owner = agents.instance_of(channel)
            if owner == target:
                return
            remaining = end - time.monotonic()
            if owner is not None or remaining <= 0:
                break
            self.stopping.wait(min(remaining, LAUNCH_RETRY))
        name = str((instances.get(target) or {}).get("name") or target[:8])
        if owner is None:   # (made there, its record not uploaded to the server yet: session_sync.py)
            said = (f"{name} created agent {channel}, but its record has not reached the server yet, so its first "
                    f"message was not sent. The agent appears in the list once {name} uploads it; send the message "
                    "from there.")
        else:
            said = (f"{name} created agent {channel}, but the server records it as another Lighthouse's, so its first "
                    "message was not sent.")
        raise rpc.Error(said, {"channel": channel}, kind="launch_pending")

    def _stop(self) -> None:
        if self.router is not None:
            from lighthouse.agents.execution.runtime import instances
            instances.route_by(None)
            instances.ask_by(None)
            self.router.close()
        if self.server is not None:                 # (37.3a) its calls drained first, its agents still driven: no new
            began, held = time.monotonic(), self.server.pending()
            self.server.stop(DRAIN_WAIT, feeds=False)  # one taken (Unavailable: the platform asks the next one); a
            #                                         wait ended where it is and answered (rpc's `ending`); a send
            #                                         finished; its feeds ended, not waited for; its socket gone
            say(f"stopping: {held} call(s) held, drained in {time.monotonic() - began:.2f} s")
        if self.supervisor is not None and self.local is not None:
            say("stopping: its connections closed, its agents left to the supervisor")
            self.local.parts.execution.detach()     # none ended, no end recorded: the next one takes them back
        else:
            say("stopping: its connections closed, its agents ended")
        if self.sources is not None:                # (their processes the supervisor's: left running)
            self.sources.close()
        if self.local is not None:
            self.local.shutdown()
        if self.supervisor is not None:
            self.supervisor.on_lost = None
            self.supervisor.close()                 # its readers let go (held.py's Detached)
        if self.own_log is not None:                # its own log service: what it has committed, then ended
            self.own_log.terminate()
            try:
                self.own_log.wait(15)
            except subprocess.TimeoutExpired:
                self.own_log.kill()
        say("stopped")

    # -- the connections: what a client asks

    def _handlers(self) -> Dict[str, Any]:
        """The agent service's handlers (rpc's): each AgentAPI call it serves (`_call`), and its own ops."""
        from lighthouse.agents.protocols import declared as calls
        made: Dict[str, Any] = {name: functools.partial(self._call, name) for name in calls.CALLS}
        made.update(attach=self._attach_op, leave=self._leave_op, version=self._version_op, listed=self._listed_op)
        return made

    def _connection(self) -> Connection:
        """The connection the request being answered came by (one made for it where it has not attached)."""
        request = rpc.current()
        link = request.link if request is not None else None
        with self.lock:
            found = next((c for c in self.connections if c.link is link), None)
        return found if found is not None else Connection(link)

    def _attach_op(self) -> Dict[str, Any]:
        """A connection attached (module doc): counted, an application's told what was queued for it, then called back
        from now on -> what this service says of itself (agent_api.json's Attached)."""
        from lighthouse.agents.protocols import callbacks
        request = rpc.current()
        if request is None:
            raise rpc.Invalid("attach: no connection")
        link = request.link
        hello: Dict[str, Any] = link.data.get("hello") or {}
        pid = hello.get("pid")
        services = {str(s) for s in hello.get("services") or ()} & set(callbacks.SERVICES)
        connection = Connection(link, pid if isinstance(pid, int) else None, services)
        with self.lock:
            self.connections.append(connection)
        threading.Thread(target=self._until_gone, args=(connection,), name="agent-daemon-connection",
                         daemon=True).start()
        attached = {"version": self._api()._version(),  # pyright: ignore[reportPrivateUsage] - the agent side's count
                    "supervised": self.supervisor is not None, "started": self.started, "home": self.home,
                    "pid": os.getpid()}
        say(f"{'an application' if connection.services else 'a client'} connected (pid {connection.pid}; its services: "
            f"{', '.join(sorted(connection.services)) or 'none'})")
        if connection.services and not self._attach(connection):
            raise rpc.Lost("it went away as it was told what was queued for it")
        return attached

    def _until_gone(self, connection: Connection) -> None:
        connection.link.closed.wait()
        self._gone(connection, connection.link.why)

    def _leave_op(self) -> int:
        """This connection gone from here on: how many others are left."""
        connection = self._connection()
        self._gone(connection, why="it left")
        with self.lock:
            return len(self.connections)

    def _version_op(self) -> int:
        return self._api()._version()  # pyright: ignore[reportPrivateUsage] - the agent side's own count

    def _listed_op(self, url: Any, at: Any) -> None:
        """One of the application's tool servers listed its tools (callbacks.py: `listed` answered from it). (Its
        arguments as they came: the agent service checks no argument's type.)"""
        if isinstance(url, str) and isinstance(at, (int, float)) and not isinstance(at, bool):
            self.listed[url] = float(at)

    def _attach(self, connection: Connection) -> bool:
        """The application told, in order, what was called back while none was connected; then the one called back
        from now on. False: it went away meanwhile (what it was not told stays queued)."""
        from lighthouse.agents.model.errors import AgentAPIError
        with self.attaching:
            told = 0
            while True:
                with self.lock:
                    if not self.queued:
                        if connection.link.closed.is_set():
                            return False
                        self.applications.append(connection)
                        break
                    service, call, arguments = self.queued.pop(0)
                try:
                    self._ask(connection, service, call, arguments)
                    told += 1
                except Lost:
                    with self.lock:
                        self.queued.insert(0, (service, call, arguments))
                    return False
                except AgentAPIError as exc:
                    say(f"{service}.{call}, told as the application connected, was refused: {exc}")
            if told:
                say(f"told the application the {told} call(s) back made while none was connected")
                self._api().parts.hub.ring(None, what="list")       # its pages read their home again
        self._platform_url()
        return True

    def _gone(self, connection: Connection, why: Optional[str] = None) -> None:
        """A connection ended, or said it leaves (`leave`): no longer counted, nor called back."""
        with self.lock:
            if connection not in self.connections:
                return
            self.connections.remove(connection)
            was_application = connection in self.applications
            if was_application:
                self.applications.remove(connection)
        say(f"{'an application' if was_application else 'a client'} left (pid {connection.pid}: "
            f"{why or connection.link.why})")
        self._platform_url()
        if os.environ.get(STOPS_WITH_PLATFORM, "") not in ("", "0") and self.supervisor is None:
            # tests' daemons: stopped with their last platform, even one killed without leaving (under the
            # supervisor, the supervisor ends everything with the platform: `ends_all`)
            threading.Timer(ALONE_GRACE, self._stop_if_alone).start()

    def _stop_if_alone(self) -> None:
        """Stopped where no connection came back within ALONE_GRACE (STOPS_WITH_PLATFORM's daemons only)."""
        with self.lock:
            alone = not self.connections
        if alone and not self.stopping.is_set():
            say(f"no platform connected for {ALONE_GRACE:g}s ({STOPS_WITH_PLATFORM}): stopping")
            self.stopping.set()

    def _api(self) -> "LocalAgentAPI":
        """The agent layer it serves (made as it starts, before it listens)."""
        if self.local is None:
            raise RuntimeError("the agent layer is not made yet")
        return self.local

    def _application(self) -> Optional[Connection]:
        """The newest application connected, its connection not ended."""
        with self.lock:
            return next((c for c in reversed(self.applications) if not c.link.closed.is_set()), None)

    def _platform_url(self) -> None:
        """Where agents' `lighthouse actors` reach the platform: the newest application's that said where it serves (none
        left: the last one's, where a platform started again would serve)."""
        with self.lock:
            urls = [c.url for c in self.applications if c.url]
        if urls and self.local is not None:
            self.local.serve_at(urls[-1])

    # -- what an application asks

    def _call(self, call: str, **args: Any) -> Any:
        """An AgentAPI call of the agent side's (`local`), its arguments made their types again, its answer plain (a
        feed's items, each as it comes); an error its kind (`rpc_error`). Answered as its caller (callers.py: an agent's
        `lighthouse actors` as that agent)."""
        from lighthouse.agents.service import callers
        with callers.answering(rpc.current()):
            return self._answer(call, **args)

    def _answer(self, call: str, routed: bool = False, **args: Any) -> Any:
        from lighthouse.agents.model.errors import Refused
        from lighthouse.agents.protocols import loopback
        owner = self._owner(call, args) if not routed else None
        if owner is not None and self.router is not None:   # (step 43) another instance's agent: asked of it, there
            try:
                return self.router.call(owner, call, args)
            except rpc.Unavailable as exc:          # (refused, plainly: never this service's own unavailability)
                raise rpc.Refused(str(exc)) from None
        try:
            if call == "start_watching":
                return None                         # the log followed since the service started
            if call == "shutdown":
                raise Refused("the agent layer's daemon stops with SIGTERM, or python -m lighthouse.agents.service --stop")
            if call == "serve_at":
                connection = self._connection()
                connection.url = loopback.arguments(call, args).get("url")
                self._platform_url()
                return None
            return answered(self._api(), call, args)
        except Exception as exc:  # noqa: BLE001 - every error goes back, as its kind
            raise rpc_error(exc) from None

    def _owner(self, call: str, args: Dict[str, Any]) -> Optional[str]:
        """(step 43, I2) The instance to ask `call` of, where it acts on an agent another instance holds (ROUTED: what
        drives an agent or its terminal); None: answered here."""
        if call not in ROUTED or self.router is None:
            return None
        from lighthouse.agents.execution.runtime import agents
        agent = args.get("agent") or args.get("terminal")
        if not isinstance(agent, str) or not agent or agents.mine(agent):
            return None
        if agents.gone(agent):                      # (step 45) its instance removed: closed or discarded here alone
            if call in REMOVED_OK:
                return None
            from lighthouse.agents.execution.runtime import instances
            raise rpc.Refused(instances.REMOVED.format(agent=agent[:8]))
        return agents.instance_of(agent)

    # -- calling the application back

    def call_back(self, service: str, call: str, *args: Any, **kwargs: Any) -> Any:
        """`call` of the application's `service` (callbacks.py), made of the newest application connected; with none,
        or should it go away before it answers, as the call's rule says."""
        from lighthouse.agents.model.errors import Refused
        from lighthouse.agents.protocols import callbacks
        from lighthouse.agents.model.plain import typed
        known = callbacks.SERVICES[service]
        declared = callbacks.declared(service, call)
        arguments = declared.bind(args, kwargs)
        rule = known.away.get(call, callbacks.NOTHING)
        kind = declared.returns
        while True:
            connection = self._application()
            if connection is None:
                break
            try:
                got = self._ask(connection, service, call, arguments)
            except Lost as exc:
                if connection.link.closed.is_set():
                    say(f"{service}.{call}: the application went away before it answered ({exc})")
                    continue                        # another may be connected still
                say(f"{service}.{call}: the application did not answer ({exc})")
                if rule != callbacks.LAST:          # connected, but not answering: not to be queued for it
                    raise Refused(f"the application did not answer {service}.{call} in {CALL_BACK_WAIT:g}s") from None
                break
            if rule == callbacks.LAST:
                with self.lock:
                    self.last[self._key(service, call, arguments)] = got
            return typed(kind, got)
        return self._away(service, call, arguments, rule, kind)

    def _away(self, service: str, call: str, arguments: Dict[str, Any], rule: str, kind: Any) -> Any:
        from lighthouse.agents.model.errors import Refused
        from lighthouse.agents.protocols import callbacks
        from lighthouse.agents.model.plain import plain, typed
        known = callbacks.SERVICES[service]
        if rule == callbacks.QUEUE:
            with self.lock:
                if not any(not c.link.closed.is_set() for c in self.applications):
                    self.queued.append((service, call, arguments))
                    return None
            return self.call_back(service, call, **arguments)     # one connected meanwhile: told now
        if rule == callbacks.LAST:
            with self.lock:
                got = self.last.get(self._key(service, call, arguments), MISSING)
            if got is not MISSING:
                return typed(kind, got)
            return typed(kind, plain(getattr(known.absent, call)(**arguments)))   # (the wire's, as an application's)
        if rule == callbacks.REFUSE:
            raise Refused(f"no application is connected to the agent layer's daemon to {call.replace('_', ' ')}")
        say(f"{service}.{call}: no application connected: as with none")
        return typed(kind, plain(getattr(known.absent, call)(**arguments)))

    @staticmethod
    def _ask(connection: Connection, service: str, call: str, arguments: Dict[str, Any],
             wait: float = CALL_BACK_WAIT) -> Any:
        """`call` of the application's `service`, over `connection`: its answer as JSON gave it. Lost: the connection
        ended, or no answer came in `wait` seconds; its error, the agent layer's (AgentAPIError's kinds)."""
        from lighthouse.agents.model.errors import AgentAPIError
        body = frames.dumps(made_plain(arguments, f"{service}.{call}'s arguments"))
        try:
            header, got = connection.link.call(f"{service}.{call}", body, wait)
        except rpc.TimedOut:
            raise Lost(f"{service}.{call}: no answer in {wait:g}s") from None
        except rpc.Lost as exc:
            raise Lost(exc.message) from None
        if "error" in header:
            if header["error"] in (rpc.Lost.kind, rpc.TimedOut.kind):
                raise Lost(str(header.get("message") or "the connection ended"))
            raise AgentAPIError.from_dict({"error": header["error"], "message": header.get("message", ""),
                                           "details": header.get("details")})
        return frames.loads(got)

    @staticmethod
    def _key(service: str, call: str, arguments: Dict[str, Any]) -> Tuple[str, str, str]:
        return service, call, json.dumps(made_plain(arguments, f"{service}.{call}"), sort_keys=True)


# -------------------------------------------------------------------------------------------- the process



# ---------------------------------------------------------------- the agent side: its parts made and wired

def build(live_updates: bool, contributions: Optional["ContributionsProvider"] = None,
          application: Optional["Application"] = None,
          registration_lost: Optional[Callable[[], None]] = None) -> "LocalAgentAPI":
    """The agent side, made and wired (DESIGN.md, "Step 22: the agent layer by its parts": the agent service builds the
    parts and wires them), a LocalAgentAPI over it -- here, the one place a part is handed another: the parts'
    interfaces (handlers/parts.py's AgentParts: execution's Runtime, organization, knowledge), the hub every change is
    rung on (handlers/rings.py), the Gatherer's call log read at most every so often (knowledge's reads.py CallLog), the
    home's agents kept between reads (knowledge's home.py Kept: told what changes in place, when live), the agents
    started from the platform (the runtime's registry, execution's Execution: each given at launch what the application
    contributes -- `contributions`, model/ports.py; None, nothing -- and a coordinator agent what its role tells it,
    guide.py's `instructions`), and coordination (actors.py), which reads the application's records and tells it of
    changes of groups through `application`, its side (model/ports.py; None: the agent layer alone), and reads agents of
    knowledge (listing.py's Records: the home's records, each read given what the parts' `given` says -- the state
    follower once it runs, the application's titles of groups, each coordinator agent's name after its scope).
    Nothing is started that follows the log: `start_watching` does. The agent service builds one (Daemon's `run`); a
    platform with the agent layer in its own process does (service/client.py's in-process mode, through
    handlers' `build`). What the application gives and takes is AgentAPI's wire types, the parts the domain's: each
    mapped as it crosses (handlers/ports.py)."""
    from lighthouse.agents.service.handlers import AgentParts, LocalAgentAPI
    from lighthouse.agents.service.handlers.ports import ApplicationPort, ContributionsPort
    from lighthouse.agents.service.handlers.rings import RingsHub
    from lighthouse.agents.service import actors as coordination, guide
    from lighthouse.agents.model.ports import NoApplication
    from lighthouse.agents.execution.runtime import sessions
    from lighthouse.agents.service import listing as view_actors
    from lighthouse.agents.knowledge.agents import home as view_home
    from lighthouse.agents.knowledge.history import reads as view_reads
    calls, hub = view_reads.CallLog(), RingsHub()       # each change rung kept for the application's hub (`rings`)
    hub.on_llm = calls.changed
    known = view_home.Kept() if live_updates else None                # told what changes in place
    hub.on_change = known.changed if known else None                  # by ag's notifications
    application = ApplicationPort(application) if application is not None else NoApplication()
    contributions = ContributionsPort(contributions) if contributions is not None else None   # (ports.py: the domain's)
    from lighthouse.agents.execution.runtime import instances
    from lighthouse.core import home as homes
    began = time.monotonic()
    me, registration = instances.start(homes.HOME)
    say(f"this Lighthouse instance: {me} ({homes.HOME})"
        + (f"; {instances.taken} agent(s) from before kept as the first instance's" if instances.taken else "")
        + f" ({(time.monotonic() - began) * 1000:.0f} ms)")
    from lighthouse.agents.execution.runtime import shared_settings
    if registration is None:
        for line in shared_settings.switch(homes.HOME):
            say(f"settings: {line}")
    else:
        say("The data server is unavailable. Running locally with the confirmed registration.")

    def discarded(group: str, agent: str) -> None:
        parts.forget_creation(agent)
        application.agent_discarded(group, agent)

    def closed(group: str, agent: str) -> None:
        parts.forget_creation(agent)
        application.agent_closed(group, agent)

    started = sessions.Sessions(on_change=hub.ring,                   # a session's state: its group's streams
                                contributions=contributions,
                                on_discarded=discarded,                       # the application's own rows of it
                                instructions=guide.instructions,             # what a coordinator agent is told
                                on_closed=closed)                            # the commands its executor runs for it
    parts = AgentParts(sessions=started, hub=hub, known=known, calls=calls, live_updates=live_updates,
                       application=application)
    # what its records say an agent asks: no panel is made on the fly for that (the runner's `_panel_fits`)
    started.asks_known = lambda group, agent: parts.knowledge.asking_of(group, agent, None, parts.follower) is not None
    records = view_actors.Records(parts.given)       # what organization's reacher reads of knowledge
    parts.coordination = coordination.Coordination(started, hub.ring, watch=live_updates, application=application,
                                                   records=records, runtime=parts.runtime,
                                                   organization=parts.organization)
    # Every instance's, not only one whose data is a copy now: its data can become one later (session_sync.run).
    if homes.is_instance(homes.HOME):
        from lighthouse.agents.execution.runtime import session_sync
        stop_sync = parts.session_sync_stop = threading.Event()
        pending_registration = parts.registration_pending = threading.Event()
        if registration is not None:
            pending_registration.set()

        def sync_sessions() -> None:
            if registration is not None:
                from lighthouse.core.db.client import UpstreamDown
                while not stop_sync.wait(1.0):
                    try:
                        instances.refresh(homes.HOME, registration)
                    except UpstreamDown:
                        continue
                    except Exception as exc:
                        say(f"Lighthouse registration could not be restored: {exc}")
                        if registration_lost is not None:
                            registration_lost()
                        return
                    pending_registration.clear()
                    say("Lighthouse registration confirmed by the data server.")
                    break
            if not stop_sync.is_set():
                session_sync.run(homes.HOME, stop_sync, say)

        threading.Thread(target=sync_sessions, name="session-sync", daemon=True).start()
    # A copy's own local sessions' records kept on this machine first (local_records.py) -- and, whatever the home's
    # data is now, what its journal holds from before committed or set aside: none left there unseen.
    from lighthouse.agents.execution.runtime import agents as kept_agents, local_records
    if homes.copied(homes.HOME) or local_records.kept_in(homes.HOME):
        from lighthouse.agents import log as agent_log
        from lighthouse.agents.organization import members
        from lighthouse.core.db import copy
        parts.local_records = local_records.LocalRecords(
            homes.HOME, kept_agents.local_state, members.runs_under, lambda: kept_agents.own_instance,
            lambda: copy.applied_position(homes.log_db(homes.HOME)), lambda: history_generation(homes.HOME),
            say, discard_confirmed=kept_agents.discard_confirmed).start()
        agent_log.keep_local(parts.local_records)
    return LocalAgentAPI(parts)


def history_generation(root: str) -> Optional[str]:
    """Which copy of the home's data this is and which writable history of it (local_records.py's `generation`): the
    copy's identity (lighthouse/core/db/copy.py's `identity_key`: its data folder and the id the server knows it by) and
    the id its history was made with (its owner log's: a history made again has another) -- as the context service's
    `insert_expected` reads them of the history it writes (context/store/owner.py's `expect`). None: the home's
    data is no copy. Raises where either is not read."""
    from lighthouse.core import home as homes
    if not homes.copied(root):
        return None
    from lighthouse.agents import db as store
    from lighthouse.core.db import copy
    from lighthouse.core.log import query
    folder = copy.context_owner_folder(root)
    log = folder / "current" / "log.db"
    # Pin its identity even during a membership refresh. The writable owner connection verifies the scope before use.
    if not log.is_file():
        store.history_files("")
    with query.reading(str(log)) as conn:
        made = conn.execute("SELECT instance FROM _owner_position").fetchone() if conn is not None else None
    if not made:
        raise LookupError("this copy's history has no id yet")
    return f"{folder.name}:{made[0]}"


def start_watching(parts: "AgentParts") -> None:
    """The agent side `parts` (service/handlers/parts.py's AgentParts, `build`'s) following ag, where it is live: the
    reader's actions and the runtime's facts kept in the gatherers (actions.py's `keep`), the home's index kept in
    agent.db (home_index.py's `keep`), the runtime's facts of its start and of every session from before facts were
    kept, the log service's feed of events (feed.py's
    LogFollower), the context side's feed for what is not the events' (ContextFollower), the fallback check (Fallback),
    the state follower each read of the home takes its agents' states from (knowledge/state/follow.py's Follower: should
    it not start, each read works them out itself) -- and the home's agents read once, now, so a page's first read waits
    less."""
    from lighthouse.agents.execution.runtime import actions
    from lighthouse.agents.execution.harnesses import registry
    from lighthouse.agents.knowledge.state.follow import Follower
    from lighthouse.agents.knowledge import feed
    from lighthouse.agents.knowledge.agents import home as view_home, home_index
    if not parts.live_updates:
        return
    first_group(parts)
    parts.keeps_actions = not actions.keep(True)                     # (as it was before: put back at `shutdown`)
    parts.keeps_index = not home_index.keep(True)
    if parts.sessions is not None:                  # the runtime's facts: those of its start first, and every
        parts.sessions.record_stopped_at_start()    # session's from before facts were kept, once
        parts.sessions.keep_facts_of_all_once()
    try:                                            # (37.3c) the watches table of before 37.3b: gone once nothing
        from lighthouse.agents.service import watches as watching   # waits in it (the lighthouse app keeps them)
        if watching.drop_if_done():
            print("agent service: the watches table dropped: nothing waited in it", file=sys.stderr, flush=True)
    except Exception as exc:  # noqa: BLE001 - asked again at the next `watches_handed`
        print(f"agent service: the watches table not dropped now: {exc}", file=sys.stderr, flush=True)
    parts.log_follower = feed.LogFollower(parts.hub)
    parts.listener = feed.ContextFollower(parts.hub)
    parts.fallback = feed.Fallback(parts.hub, log=parts.log_follower, context=parts.listener)   # (theirs not again)
    try:
        parts.follower = Follower(keep=True, version=lambda: parts.hub.version,   # (the reducer handed each
                                  info=registry.info).start(parts.hub)            # harness's info: DESIGN.md, 20c)
    except Exception as exc:  # noqa: BLE001 - never in the platform's way
        parts.follower = None
        print(f"platform: state not followed: {exc!r}", file=sys.stderr, flush=True)
    if parts.known is not None:
        given = parts.given()
        threading.Thread(target=lambda: view_home.home([], parts.known, given), name="ag-home-first",
                         daemon=True).start()


def first_group(parts: "AgentParts") -> Optional[str]:
    """(Step 35) A home with no group at all given its start group as the agent service starts, and its log with it
    (the runtime's `first_group`: sessions.py), so a new user works as if in one group -> the group made; None for
    none. Never in the agent service's way: what fails is said on its stderr, and the next start tries again."""
    try:
        return parts.runtime.first_group()
    except Exception as exc:  # noqa: BLE001 - never in the agent service's way
        print(f"platform: the start group not made: {exc!r}", file=sys.stderr, flush=True)
        return None


def shutdown(parts: "AgentParts") -> None:
    """Everything `start_watching` started stopped, the switches it turned put back, the registry closed."""
    from lighthouse.agents.execution.runtime import actions
    from lighthouse.agents.knowledge.agents import home_index
    for part in (parts.log_follower, parts.listener, parts.fallback, parts.coordination, parts.follower):
        if part is not None:
            part.close()
    parts.follower = None
    if hasattr(parts.hub, "rings"):                 # its feeds ended (rings.py)
        parts.hub.close()
    if parts.keeps_actions:
        actions.keep(False)
    if parts.keeps_index:
        home_index.save_all()
        home_index.keep(False)
    if parts.sessions is not None:
        parts.sessions.close()
    if parts.session_sync_stop is not None:
        parts.session_sync_stop.set()
    if parts.local_records is not None:
        from lighthouse.agents import log as agent_log
        agent_log.keep_local(None)
        parts.local_records.stop()


def _locked(path: str, pid_path: str) -> Optional[int]:
    """The home's lock taken (its fd, held while the daemon runs), or None: another daemon holds it -- at once where
    its pid file names a process that runs (`pid_path`); held otherwise, it is tried again for LOCK_WAIT (one only
    looking at it, or a daemon that has not written its pid yet). Not waited for while another daemon runs: one
    started beside it would take the lock once that one stopped, and run on after a `--stop`."""
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    end = time.time() + LOCK_WAIT
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fd
        except BlockingIOError:
            if time.time() > end or _another_runs(pid_path):
                os.close(fd)
                return None
            time.sleep(0.05)


def _another_runs(pid_path: str) -> bool:
    """Whether the pid file `pid_path` names a process that runs, not this one."""
    try:
        with open(pid_path, encoding="utf-8") as fh:
            pid = int(json.load(fh)["pid"])
    except (OSError, ValueError, KeyError, TypeError):
        return False
    return pid != os.getpid() and cast(Any, processes).running(pid)   # (the supervisor's library: untyped there)


def _log_to(path: str) -> None:
    """Its output and errors, and every process it starts that does not say otherwise, into its log."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    sys.stdout.flush()
    sys.stderr.flush()
    os.dup2(fd, 1)
    os.dup2(fd, 2)
    os.close(fd)
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(line_buffering=True)


def _agents_command() -> None:
    """The agents' command in its bin/ (launch.py's `ag_folder`), written as the service starts as well as at each
    launch: an agent already running finds `lighthouse` on its PATH, before any agent is launched again. As `agent_env`
    does: not where no ag is this Python's own, nor with the stub in every harness's place."""
    from lighthouse.agents.execution.runtime import launch
    if not launch.stub.on() and launch.own_ag():
        launch.ag_folder()


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m lighthouse.agents.service",
                                 description="The agent layer in its own process: it runs the agents, and serves "
                                             "AgentAPI to the platform on the home's run/lighthouse.sock.")
    ap.add_argument("--home", help="Lighthouse's home (default: LIGHTHOUSE_HOME, or ~/.lighthouse)")
    ap.add_argument("--socket", help="its socket (default: the home's run/lighthouse.sock)")
    ap.add_argument("--live-updates", action=argparse.BooleanOptionalAction, default=True,
                    help="follow ag's notifications (--no-live-updates: not, as a platform served without them)")
    ap.add_argument("--stop", action="store_true", help="stop the home's daemon (its agents end), and wait for it")
    ap.add_argument("--clock-behind", type=float, default=0.0, metavar="SECONDS",
                    help="its clock held this many seconds behind the machine's: a test home's, served at the time "
                         "its sessions say (lighthouse/testing/serve.py)")
    args = ap.parse_args(argv)
    if args.clock_behind:
        real = time.time
        time.time = lambda: real() - args.clock_behind
    from lighthouse.core.home import own_folder
    home = os.path.abspath(os.path.expanduser(args.home or os.environ.get("LIGHTHOUSE_HOME") or own_folder(".lighthouse")))
    os.environ["LIGHTHOUSE_HOME"] = home               # before the agent layer's modules read it, and in all it starts
    from lighthouse.agents.service import files
    if args.stop:
        pid = files.stop(home)
        print(f"agent daemon: {'stopped the one of ' + home + f' (pid {pid})' if pid else 'none runs for ' + home}",
              file=sys.stderr)
        return 0
    where = files.paths(home)
    if args.socket:
        where["socket"] = args.socket
    os.makedirs(home, exist_ok=True)
    lock = _locked(where["lock"], where["pid"])
    if lock is None:
        print(f"agent daemon: one runs already for {home} (pid {files.running(home)})", file=sys.stderr)
        return files.ALREADY_RUNS
    from lighthouse.agents.protocols import declared as calls
    version = calls.interface().version
    try:
        with open(where["pid"], "w", encoding="utf-8") as fh:
            json.dump({"pid": os.getpid(), "started": time.time(), "protocol": version,
                       "socket": where["socket"], "home": home}, fh)
        _log_to(where["log"])
        from lighthouse.agents.service.where import point_at
        point_at(home)
        daemon = Daemon(home, args.live_updates, where["socket"])
        for name in ("SIGTERM", "SIGINT", "SIGHUP"):
            signal.signal(getattr(signal, name), lambda signum, frame: daemon.stopping.set())
        say(f"started on {home} (agent_api {version})")
        from lighthouse.agents.execution.harnesses import launching
        for problem in launching.config_problems(home):   # no agent of it starts until it is fixed
            say(f"no agent of this harness can start: {problem}")
        _agents_command()
        daemon.run()
        return 0
    finally:
        try:
            with open(where["pid"], encoding="utf-8") as fh:
                ours = json.load(fh).get("pid") == os.getpid()
            if ours:
                os.unlink(where["pid"])
        except (OSError, ValueError):
            pass
        fcntl.flock(lock, fcntl.LOCK_UN)
        os.close(lock)


if __name__ == "__main__":
    sys.exit(main())
