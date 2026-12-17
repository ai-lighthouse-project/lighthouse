"""The context service (DESIGN.md, "Step 22", "How it runs"; lighthouse/agents/protocols/context.json): what each model
call sees, for every harness of the home, declared as core/services runs it -- a pool's front on the home's
run/context.sock and `[context] workers` workers behind it (4 by default), all the supervisor's, started again if they
die -- and the policies' background jobs, through the supervisor too.

    declared(workers, home)      the declaration: Service("context", socket run/context.sock, needs the log service,
                                 restarted always, a Pool keyed by the group), its front core's (core/services'
                                 front.py; the context's own until step 22.5b took the JSON lines of before too)
    JOBS, job(name)              its jobs (jobs.py): the policies' -- build, check, and any other a policy starts, by
                                 its name -- and the context model asked once (complete: the `complete` op's)
    ensure(home, client)         the service started through the supervisor unless it runs (a process of its name
                                 not started from this declaration -- the router of before -- replaced), waited for
                                 until it answers; its socket then named in this process's environment
                                 (LIGHTHOUSE_CONTEXT_SOCKET), which what it starts inherits -> what to say of it
    socket_for(home)             where a process with no context service named finds one: the home's, ensured through
                                 the home's supervisor where one runs; None where none does
    python -P -m lighthouse.agents.context.service --home H --socket S [--worker N] [--factory M:A] [--path DIR]
                                 one worker (core/services' process.main): the ops (ops.py) in their lanes; `--factory`
                                 makes each group's manager instead of its settings (a test's)

Its workers write events through the home's log service alone (LIGHTHOUSE_LOG_SOCKET): while it is down, a call's insert
fails at once and the call is answered with an error, built from nothing -- the harness's own messages go out.
Each worker's own lines go to its log (logs/context-<n>.log); what each request came to, to the group's server.log.
"""

import os
import sys
import threading
from typing import Any, Callable, Dict, List, Optional, Tuple

from lighthouse.core import home as homes
from lighthouse.core.services import Job, Pool, Service
from lighthouse.utils import rpc

NAME = "context"
SOCKET = "context.sock"            # in the home's run/ (core's home.py's `context_socket`)
LOG = "context.log"                # the front's, in the home's logs/ (its workers': context-<n>.log)
ENV = homes.CONTEXT_ENV            # where a harness's client finds it (execution/model_calls/reach.py, .ts)
RUN = "lighthouse.agents.context.service"
START_WAIT = 20.0                  # how long `ensure` waits for its workers to answer (each loads the context code)
STOP_WAIT = 10.0                   # how long a stop gives it to answer what it has
IDLE = 600.0                       # a group with nothing in flight this long is let go of by its worker
INTERFACE_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "protocols",
                              "context.json")

_interface: Optional[rpc.Interface] = None


def interface() -> rpc.Interface:
    global _interface
    if _interface is None:
        _interface = rpc.Interface.load(INTERFACE_FILE)
    return _interface


def declared(workers: Optional[int] = None, home: Optional[str] = None) -> Service:
    """The context service, with `workers` workers (None: the `[context] workers` of `home`'s settings -- this process's
    home's, where none is named -- 4 by default)."""
    if workers is None:
        workers = configured_workers(home)
    return Service(NAME, RUN, SOCKET, needs=("log",), restart="always", stop_wait=STOP_WAIT, log=LOG,
                   labels={"kind": "context_server"}, pool=Pool(workers, key="key", idle=IDLE),
                   start_wait=START_WAIT, client=True)


def configured_workers(home: Optional[str] = None) -> int:
    """`[context] workers` of the home's settings; 4 where it says none, or cannot be read."""
    from lighthouse.agents.settings.context import DEFAULT_WORKERS
    try:
        from lighthouse.agents.context import building
        return (building.Home(home) if home else building.home()).workers()
    except Exception:  # noqa: BLE001 - a settings file that does not parse: said where it is read for the policies
        return DEFAULT_WORKERS

#: Its jobs (jobs.py), each its log in the home's logs/jobs/: the policies' and the context model's.
JOBS: Dict[str, Job] = {"build": Job("context-build", "lighthouse.agents.context.jobs"),
                        "check": Job("context-check", "lighthouse.agents.context.jobs"),
                        "complete": Job("context-complete", "lighthouse.agents.context.jobs")}


def job(name: str) -> Job:
    """The job a policy starts by `name` (JOBS, or one of its own name)."""
    found = JOBS.get(name)
    if found is not None:
        return found
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in name)[:40] or "job"
    return Job(f"context-{safe}", "lighthouse.agents.context.jobs")


# -------------------------------------------------------------------------------------------- started


def ensure(home: str, client: Any, workers: Optional[int] = None) -> str:
    """The service ensured through the supervisor `client` reaches (module doc) -> what to say of it ("" where it ran
    and answers). Its socket named in this process's environment either way: its clients answer {"error"} until it
    answers."""
    from lighthouse.core.services import ensure as ensure_service
    got = ensure_service(declared(workers, home), home, client)
    os.environ[ENV] = got.socket
    return got.said


def socket_for(home: str) -> Optional[str]:
    """The context service's socket for a process none was named to (LIGHTHOUSE_CONTEXT_SOCKET): ensured through the home's
    supervisor where one runs -- as the platform's agent service ensures it -- else None (the harness's own messages
    go out). A process started by the platform is named one; this is for `lighthouse <harness>` from a shell, and the
    like."""
    named = homes.context_socket_named()
    if named:
        return named
    from lighthouse.core.clients import supervisor as sv
    if sv.running(home) is None:
        return None
    try:
        client = sv.connect(home)
    except (OSError, sv.Refused):
        return None
    try:
        from lighthouse.core.services import ensure as ensure_service
        got = ensure_service(declared(home=home), home, client)
    except (OSError, sv.Refused, ValueError):
        return None
    finally:
        client.close()
    return got.socket if got.answers else None


# -------------------------------------------------------------------------------------------- a worker


def make(started: Any, factory: Optional[Callable[[str], Any]] = None, own: bool = True,
         environment: Optional[bool] = None) -> Any:
    """A worker's handlers (ops.py's Ops), for the home it serves: each group's manager from its settings (or
    `factory`), what `open` says of a group, the context sources' asker where the home's are hosted. `own`: the
    worker's own process -- its home made and what will not work said -- and (`environment`, by default as `own`) its
    events written through the home's log service alone, none of its own clients this service's (else a test's, in its
    own process, or the forwarder of before's, its environment its router's: left as it is)."""
    from lighthouse.agents.context import building
    from lighthouse.agents.context.ops import Ops, log_line
    from lighthouse.agents.context.sources import asking
    from lighthouse.agents.context.store import paths
    from lighthouse.core.clients import log as log_client
    if own if environment is None else environment:
        os.environ[log_client.ENV] = homes.log_socket(started.home)   # events written through the log service alone
        os.environ["LIGHTHOUSE_DB_SOCKET"] = homes.db_socket(started.home)  # (step 38) its databases through the home's
        os.environ.pop(ENV, None)                                     # (its own clients: none of this service's)
    if own:
        h = building.home()
        h.ensure()
        for line in h.problems():                      # say what will not work, before a call does
            print(f"context worker: warning: {line}", file=sys.stderr, flush=True)
        print(f"context worker: groups from {h.root} (default policy {h.default_policy()})", file=sys.stderr,
              flush=True)

    def describe(group: str) -> Dict[str, Any]:
        cfg = building.home().group(group)
        return {"policy": cfg.policy, "pollers": cfg.pollers, "config": cfg.path, "database": paths.db_path(group)}
    made = factory or building.manager
    sources = asking.Asker(started.home, log_line) if own or os.environ.get("LIGHTHOUSE_HOME") else None
    return Ops(made, log=log_line, describe=describe, sources=sources)


def _factory(argv: List[str]) -> Tuple[Optional[Callable[[str], Any]], List[str]]:
    """`--factory module:attr` (with each `--path` on sys.path) of a worker's own arguments: (group) -> a manager."""
    import argparse
    ap = argparse.ArgumentParser(prog="python -m lighthouse.agents.context.service")
    ap.add_argument("--factory")
    ap.add_argument("--path", action="append", default=[])
    a, rest = ap.parse_known_args(argv)
    if not a.factory:
        return None, rest
    from lighthouse.utils.imports import call, load
    loaded = load(a.factory, a.path)
    return (lambda group: call(loaded, group)), rest


def main(argv: Optional[List[str]] = None) -> int:
    from lighthouse.agents.context.ops import ContextLanes
    from lighthouse.agents.context.store import connection
    from lighthouse.agents.context.store.measurements import Measurements
    from lighthouse.core.services.process import main as serve
    from lighthouse.utils.logstamp import stamped
    stamped(stdout=True)
    held: Dict[str, Any] = {}
    stopping = threading.Event()

    def handlers(started: Any) -> Any:
        factory, _ = _factory(list(started.argv))
        held["ops"] = make(started, factory)
        held["ops"].measurements = Measurements(started.home)
        return held["ops"]

    def lanes(started: Any) -> Any:
        held["lanes"] = ContextLanes(held["ops"], interface())
        return held["lanes"]

    def warn(message: str) -> None:
        print(message, file=sys.stderr, flush=True)

    def served(started: Any, server: rpc.Server) -> None:
        held["ops"].served(server, held["lanes"])
        if started.worker in (None, 1):
            from lighthouse.agents.context.store import owner
            for job in owner.JOBS:
                threading.Thread(target=owner.run, args=(started.home, stopping, warn, job),
                                 name=job[1].__name__, daemon=True).start()
            queue = held["ops"].measurements
            threading.Thread(target=queue.run, args=(stopping, warn),
                             name="provider-measurements", daemon=True).start()

    try:
        return serve(interface(), handlers, argv, lanes=lanes, served=served, name=NAME, stop_wait=STOP_WAIT,
                     thread_end=connection.release)
    finally:
        stopping.set()


if __name__ == "__main__":
    sys.exit(main())
