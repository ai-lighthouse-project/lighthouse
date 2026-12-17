"""The router's service (the package's doc; DESIGN.md, step 43, I2): run by the server's supervisor -- a split home's
server folder, beside the log service and db-watch -- on its run/router.sock (`declared`: `data`, the home's data
folder's). Standard library, lighthouse.core and lighthouse.utils alone.

    python -P -m lighthouse.core.router.server --home <the server's folder> --socket <path>

JOINED (`join`): a connection names the instance it is (its home's id); the router keeps it -- one an instance had
before let go of -- until it ends. CALLED (`call`): what one instance asks of another, passed over the other's
connection as `serve` {from, op, args}, its answer (or error) back as it came; the router reads only the request's own
arguments, never what it carries.

RESTARTS designed in (the coordinator's, 2026-12-09). The router starts again in an update, or with the server's
services (db-watch's restart of the log service's process does not touch it; a supervisor's restart does). An
instance's connection ends with it; the instance joins again by itself, with backoff (link.py). Meanwhile:
- a call in flight is answered `unavailable`, plainly, on either side -- never left hanging (its connection ends);
- a call for an instance that went less than GRACE seconds before waits for it to join again, up to then, before it is
  refused -- so a short reconnect turns no request away; so does one for an instance not joined yet within GRACE of the
  router's own start (a restarted router knows none until each joins again);
- `up` (`instances`) counts an instance up for GRACE seconds after it went -- so a short reconnect never shows it down.
An instance that stops of itself (its agent service's stop) says so first (`leave`): down at once, a call for it
refused at once -- no grace to wait out for an instance that is not coming back.
BOUND (2026-12-15). How an instance joined -- over its own link on the server's machine, or over which replica (the
mark its connection was bound with: bound_socket.py) -- is kept in the server's folder (BINDINGS), so it outlives the
router: after a restart (any outage of the server), an instance that joined before joins again only the same way, and a
connection over another replica naming its id is refused, as while the router ran. A kept replica no longer listed in
the server's copies.json (the client removed, its copy made again) holds nothing: the instance joins over its new one.
An instance that stops of itself (`leave`: its agent service's stop, as `lighthouse client stop` or an update stops it)
lets its binding go, so started again it may join another way; one whose connection only ends (an outage) keeps it.
An instance that never joined binds as it first joins (as before). instances.json names no instance's id, so it can't
say which instance a copy carries: the router's own record does.

    declared()          the router as core/services runs it
    Router              its handlers: join, call, instances
    main()
"""

import json
import os
import sys
import threading
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from lighthouse.core.router import bound_socket, launch
from lighthouse.core.services import process
from lighthouse.core.services.declared import Service as Declared
from lighthouse.utils import rpc

NAME = "router"                 # its name in the supervisor (its log: logs/router.log)
SOCKET = "router.sock"          # in the data folder's run/
INTERFACE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "router.json")
GRACE = 10.0                    # an instance gone less than this long: still up, a call for it waits for it
BINDINGS = "router-bindings.json"   # (BOUND) in the server's folder: {instance: how it joined}
CALL_WAIT = 60.0                # a call's answer, waited for at most, by default
STOP_WAIT = 2.0

_interface: Optional[rpc.Interface] = None


def interface() -> rpc.Interface:
    global _interface
    if _interface is None:
        _interface = rpc.Interface.load(INTERFACE_FILE)
    return _interface


def say(text: str) -> None:
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} router {os.getpid()}: {text}", flush=True)


def declared() -> Declared:
    """The router as core/services runs it: needing none, restarted if it dies; its socket the home's data folder's
    (`data`: a split home's server runs it, beside the log service and db-watch)."""
    return Declared(NAME, "lighthouse.core.router.server", SOCKET, needs=(), restart="always", stop_wait=STOP_WAIT,
                    labels={"kind": "router"}, data=True)


@dataclass
class Joined:
    instance: str
    name: str
    home: str
    link: Any                   # its connection (rpc's Link)
    since: float                # when it joined
    gone: Optional[float] = None  # when its connection ended (None: connected)
    left: bool = False          # it said it was stopping (`leave`): down at once, no grace


class Router:
    """The handlers (module doc)."""

    def __init__(self, grace: float = GRACE, folder: Optional[str] = None):
        self.grace = grace
        self.folder = folder
        self.started = time.time()
        self.lock = threading.Condition()
        self.joined: Dict[str, Joined] = {}
        self.bindings: Dict[str, str] = self._bindings_kept()     # (BOUND)

    # -- bound (module doc)

    def _bindings_kept(self) -> Dict[str, str]:
        if not self.folder:
            return {}
        try:
            with open(os.path.join(self.folder, BINDINGS), encoding="utf-8") as fh:
                kept = json.load(fh)
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as exc:     # (unreadable: none trusted -- each binds as it first joins, said)
            say(f"{BINDINGS} can't be read ({exc}): each instance binds again as it joins")
            return {}
        return {str(k): str(v) for k, v in kept.items() if isinstance(v, str)} if isinstance(kept, dict) else {}

    def _keep_binding(self, instance: str, bound: Optional[str]) -> None:
        """(under the lock) How `instance` joined, kept (None: let go, its `leave`): written whole, then put in place."""
        if bound is None:
            self.bindings.pop(instance, None)
        else:
            self.bindings[instance] = bound
        if not self.folder:
            return
        path = os.path.join(self.folder, BINDINGS)
        try:
            with open(path + ".new", "w", encoding="utf-8") as fh:
                os.chmod(path + ".new", 0o600)
                json.dump(self.bindings, fh)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(path + ".new", path)
        except OSError as exc:                   # (kept in memory: holds while this router runs, as before)
            say(f"how {instance} joined not kept in {path} ({exc})")

    def _holds(self, before: str) -> bool:
        """Whether a binding kept from before still holds: one over a replica no longer listed holds nothing."""
        if before == bound_socket.LOCAL or not self.folder:
            return True
        from lighthouse.core.db import copy_config
        try:
            listed = copy_config.copies(self.folder)
        except ValueError:
            return True                          # (copies.json unreadable: kept as it is, never let go on a guess)
        return bound_socket.replica(before, listed) is not None

    # -- joined

    def join(self, instance: str, name: str = "", home: str = "") -> Dict[str, Any]:
        request = rpc.current()
        if request is None:
            raise rpc.Invalid("join: no connection")
        if not instance:
            raise rpc.Invalid("join: which instance")
        link = request.link
        bound = bound_socket.binding(link.sock, instance)
        with self.lock:
            was = self.joined.get(instance)
            before = was.link.data.get("launch_binding") if was is not None and not was.left else \
                self.bindings.get(instance)                  # (one that left let its binding go: `leave`)
            if before and bound != before and self._holds(before):   # (only over the same local link or replica it
                raise rpc.Refused("This Lighthouse already has an authenticated server connection.")   # joined over:
            self.joined[instance] = Joined(instance, name, home, link, time.time())   # BOUND; `left` no more: back)
            link.data["instance"] = instance
            link.data["launch_binding"] = bound
            if bound and self.bindings.get(instance) != bound:
                self._keep_binding(instance, bound)
            self.lock.notify_all()
        if was is not None and was.link is not link and was.gone is None:
            was.link.close("the instance joined again over another connection")
        threading.Thread(target=self._until_gone, args=(instance, link), name="router-joined", daemon=True).start()
        say(f"{name or instance} joined ({home or 'no folder said'})")
        return {"instance": instance, "instances": self._listed()}

    def _until_gone(self, instance: str, link: Any) -> None:
        link.closed.wait()
        with self.lock:
            j = self.joined.get(instance)
            if j is not None and j.link is link:
                j.gone = time.time()
                say(f"{j.name or instance} went: up for {self.grace:g} s more, while it joins again")
            self.lock.notify_all()

    def _link_of(self, to: str) -> Any:
        """The connection of the instance `to`: waited for up to GRACE where it went just now; Unavailable else."""
        with self.lock:
            while True:
                j = self.joined.get(to)
                if j is None:
                    left = self.started + self.grace - time.time()   # (a router just started: each joins again)
                    if left <= 0:
                        raise rpc.Unavailable(f"the Lighthouse instance {to} is not connected to the server")
                    self.lock.wait(left)
                    continue
                if j.gone is None and not j.left:
                    return j.link
                if j.left:
                    raise rpc.Unavailable(f"the Lighthouse instance {j.name or to} is not running (it stopped)")
                left = j.gone + self.grace - time.time()
                if left <= 0:
                    raise rpc.Unavailable(f"the Lighthouse instance {j.name or to} is not connected to the server "
                                          f"(it went {time.time() - j.gone:.0f} s ago)")
                self.lock.wait(left)

    # -- called

    def call(self, to: str, op: str, args: Any = None, wait: float = CALL_WAIT) -> Any:
        request = rpc.current()
        frm = request.link.data.get("instance") if request is not None else None
        if not frm:
            raise rpc.Refused("call: this connection has not joined as an instance")
        link = self._link_of(to)
        group = launch.group_key(op, args)
        if group is not None:
            launch.authorize(self.folder, request.link, link, group, args, op)
        try:
            header, body = link.call("serve", rpc.frames.dumps({"from": frm, "op": op, "args": args or {}}),
                                     max(0.1, float(wait)))
        except rpc.Lost:
            header, body = {"error": "lost"}, b""
        if header.get("error") == "lost":           # (its connection ended first)
            raise rpc.Unavailable(f"the Lighthouse instance {to} went before it answered {op}: whether it was done is "
                                  "not known")
        if "error" in header:
            raise rpc.raised(header)
        return rpc.frames.loads(body) if body else None

    # -- who is up

    def _listed(self) -> List[Dict[str, Any]]:
        now = time.time()
        with self.lock:
            return [{"id": j.instance, "name": j.name, "home": j.home, "connected": j.gone is None,
                     "up": not j.left and (j.gone is None or now - j.gone < self.grace), "since": j.gone or j.since}
                    for j in sorted(self.joined.values(), key=lambda j: j.since)]

    def leave(self) -> None:
        """(module doc) This connection's instance stopping of itself: down at once."""
        request = rpc.current()
        instance = request.link.data.get("instance") if request is not None else None
        with self.lock:
            j = self.joined.get(instance) if instance else None
            if j is not None and j.link is request.link:
                j.left = True
                if instance in self.bindings:           # (BOUND: started again, it may join another way)
                    self._keep_binding(instance, None)
                say(f"{j.name or instance} left: stopping")
            self.lock.notify_all()

    def instances(self) -> Dict[str, Any]:
        return {"instances": self._listed(), "settled": time.time() - self.started >= self.grace}


def main(argv: Optional[List[str]] = None) -> int:
    def handlers(started: process.Started) -> Router:
        say(f"serving {started.socket} for the instances of {started.home} (router {interface().version})")
        return Router(folder=started.home)
    return process.main(interface(), handlers, argv, name=NAME, stop_wait=STOP_WAIT)


if __name__ == "__main__":
    sys.exit(main())
