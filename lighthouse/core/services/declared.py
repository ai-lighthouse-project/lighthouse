"""What a layer declares of the processes it runs (DESIGN.md, "Step 22", "How it runs"): a Service, a Pool and a Job,
as data -- running.py starts them through the supervisor, from one place. Standard library and lighthouse.core alone.

    Service(name, run, socket, needs, restart, stop_wait, log, labels, pool, args, env, start_wait, stop_order, client,
            argv, cwd, answers, more, command)
                 a long-running process serving `socket` (python -P -m <run> --home H --socket S, or `argv` after
                 the module where it takes another command line -- after `command` in place of `python -P -m <run>`,
                 where it names one: a program in another language, the platform's in TypeScript): its name in the
                 supervisor; what must answer before
                 it starts (`needs`, other services' names); its restart rule and its stop's grace; its log, in the
                 home's logs/ (or a path of its own); `pool`: run as a pool's front and workers; how `ensure` tells it
                 answers (`answers`: "rpc", a ping on its socket; "socket", its socket takes a connection -- a service
                 of another protocol, a context source; "port:<n>", 127.0.0.1:<n> takes one -- an HTTP server, a hook
                 relay; "none", never asked: its caller looks itself, the platform); `more`, the supervisor's spec's
                 other keys (`ends_all`); `data`, its socket in the home's data folder (`service_socket`)
    Pool(workers, key, idle, front)
                 `workers` processes of the service's `run`, behind a front on its socket (front.py): a request goes
                 to the worker its header's `key` field is held by, else the least busy, and the key stays there while
                 it is active (`idle` seconds after its last answer); `front`, the module run as the front (a service's
                 own front, made of front.py's Front: the context service's took its clients of before too, until
                 step 22.5b)
    Job(name, run, log)
                 one-off work through the supervisor (python -P -m <run> <args>), its output in its log
    socket_path(home, name)   a socket's path in the home's run/, or -- too long for a socket -- in the temporary
                 folder, named by a hash of the home's real path (core's home.py's `socket_path`, named here)
    service_socket(home, service)
                 a service's socket: in the home's run/ -- in its data folder's, for one declared `data` (the log
                 service and db-watch: a split home's server runs them, its folder the instance's data folder, DESIGN.md
                 step 42; core's home.py's `data`), as core's home.py's `log_socket` finds the log service's
"""

from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple

from lighthouse.core import home as homes

FRONT = "lighthouse.core.services.front"


@dataclass(frozen=True)
class Pool:
    workers: int = 4
    key: str = "key"            # the header's field a request is routed by (rpc's "key": a group)
    idle: float = 600.0         # a key with nothing in flight this long is let go of: its next request may go elsewhere
    front: str = FRONT          # the module run as its front: core's, or a service's own made of it (front.py's Front)


@dataclass(frozen=True)
class Service:
    name: str
    run: str
    socket: str                 # its socket's file name in the home's run/ (socket_path)
    needs: Tuple[str, ...] = ()
    restart: str = "always"
    stop_wait: float = 10.0
    log: str = ""               # its log's file name in the home's logs/ (none: <name>.log)
    labels: Dict[str, Any] = field(default_factory=lambda: {})
    pool: Optional[Pool] = None
    args: Tuple[str, ...] = ()  # more of its command line, after --home and --socket
    env: Dict[str, str] = field(default_factory=lambda: {})     # more of its environment
    start_wait: float = 10.0    # how long `ensure` waits for one it started to answer
    stop_order: int = 0         # the supervisor's: at its end, the lowest stopped first
    client: bool = False        # given a supervisor token of its own (a pool's front always is; its workers where
    #                             this says so: what starts jobs through the supervisor)
    argv: Optional[Tuple[str, ...]] = None    # its command line after `python -P -m <run>`, where it is not
    #                                           `--home H --socket S` and `args` (a process of another's making)
    cwd: str = ""               # its working directory (none: the home)
    answers: str = "rpc"        # how `ensure` tells it answers (module doc)
    more: Dict[str, Any] = field(default_factory=lambda: {})    # the supervisor's spec's other keys
    command: Optional[Tuple[str, ...]] = None  # its program and first words, before `argv`, in place of `python -P -m
    #                                            <run>` (with `argv` alone: a program of another language)
    data: bool = False          # (step 42) its socket in the home's data folder's run/ (`service_socket`): a split
    #                             home's server's -- the log service's, db-watch's -- found there from the instance

    @property
    def log_name(self) -> str:
        return self.log or f"{self.name}.log"


@dataclass(frozen=True)
class Job:
    name: str
    run: str
    log: str = ""               # its log's file name in the home's logs/jobs/ (none: <name>.log)
    env: Dict[str, str] = field(default_factory=lambda: {})

    @property
    def log_name(self) -> str:
        return self.log or f"{self.name}.log"


#: A socket's path in the home's run/, or in the temporary folder where too long: core's home.py's one rule.
socket_path = homes.socket_path


def service_socket(home: str, service: Service) -> str:
    """Where `service` listens for the home (module doc): its socket in the home's run/, or -- `data` -- in the home's
    data folder's (an instance's server's; a whole home's own)."""
    return socket_path(homes.data(home) if service.data else home, service.socket)


def worker_socket(home: str, service: Service, n: int) -> str:
    """Where a pool's worker `n` (from 1) listens: <socket>-<n>.sock."""
    stem = service.socket[:-5] if service.socket.endswith(".sock") else service.socket
    return socket_path(home, f"{stem}-{n}.sock")


def worker_name(service: Service, n: int) -> str:
    return f"{service.name}.{n}"
