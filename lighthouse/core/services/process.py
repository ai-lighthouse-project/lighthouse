"""A service's own process (declared.py's Service, `run`): its handlers served on the socket it is given, until it is
stopped. What a service's module calls from its `__main__`; a pool's workers run the same module, each told its
number. Standard library, lighthouse.core and lighthouse.utils alone.

    python -P -m <run> --home <home> --socket <path> [--worker <n>] [its own arguments]

    main(interface, handlers, argv, lanes=, ...)   -> its exit code
        handlers(started) -> the handlers (rpc's: a mapping, or an object of the interface's methods), made once,
                             from `started`: Started(home, socket, worker, argv: its own arguments left)
        lanes(started)    -> its lane policy (rpc's LanePolicy); none: the header's
        served(started, server)   told the server once it serves (what a handler that reaches it is given)

Stopped gracefully (rpc's `stop`: what it has read answered, `stop_wait` seconds at most) on SIGTERM, SIGINT or SIGHUP
(the supervisor's stop), its socket gone (its home removed, or another in its place), or its supervisor gone (core's
lifeline). A pool's worker serves its front as a relay (rpc's RELAYS): each request's caller, its front's client's.
"""

import argparse
import os
import signal
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, List, Optional

from lighthouse.core import lifeline
from lighthouse.utils import rpc

STOP_WAIT = 10.0
TICK = 1.0                      # how often it looks whether its socket is still its own


@dataclass(frozen=True)
class Started:
    home: str
    socket: str
    worker: Optional[int]       # its number in its pool, if it is a pool's worker
    argv: List[str] = field(default_factory=lambda: [])


def say(text: str) -> None:
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} service {os.getpid()}: {text}", flush=True)


def main(interface: Optional[rpc.Interface], handlers: Callable[[Started], Any], argv: Optional[List[str]] = None, *,
         lanes: Optional[Callable[[Started], rpc.LanePolicy]] = None, stop_wait: float = STOP_WAIT,
         name: Optional[str] = None, served: Optional[Callable[[Started, rpc.Server], None]] = None,
         **options: Any) -> int:
    """The service's process (module doc). `options`: rpc's serve's (caller, hello, check_answers, linger, ...)."""
    ap = argparse.ArgumentParser(prog=f"python -m {name or 'service'}")
    ap.add_argument("--home", required=True)
    ap.add_argument("--socket", required=True)
    ap.add_argument("--worker", type=int, default=0, help="its number in its pool (a pool's worker)")
    a, rest = ap.parse_known_args(sys.argv[1:] if argv is None else argv)
    home = os.path.abspath(os.path.expanduser(a.home))
    os.environ["LIGHTHOUSE_HOME"] = home
    started = Started(home, a.socket, a.worker or None, rest)
    made = handlers(started)
    hello = dict(options.pop("hello", None) or {})
    if started.worker:
        hello["worker"] = started.worker
    label = name or (interface.name if interface is not None else "service")
    server = rpc.serve(a.socket, interface, made, lanes=lanes(started) if lanes is not None else None,
                       relays=bool(started.worker), hello=hello, name=label, **options)
    if served is not None:
        served(started, server)
    stop = threading.Event()
    def stopped(signum: int, frame: Any) -> None:
        stop.set()
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, stopped)
    lifeline.watch()
    say(f"{label}{f' worker {started.worker}' if started.worker else ''} serving {a.socket} for {home}")
    while not stop.wait(TICK):
        if server.gone():
            say("its socket is gone: ending")
            break
    say("stopping: what it has read answered first")
    server.stop(stop_wait)
    say("stopped")
    return 0
