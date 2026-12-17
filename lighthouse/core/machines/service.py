"""The machines service (DESIGN.md, "Step 23", 5): the machines other than the home (<home>/machines.json: store.py),
and a link kept up to each. Standard library, lighthouse.core and lighthouse.utils alone.

    python -P -m lighthouse.core.machines.service --home <Lighthouse's home> --socket <path>

DECLARED (`declared()`): core's service "machines", needing none, restarted if it dies; `lighthouse start` starts it with
the rest (lighthouse/cli/supervised.py). With no machine listed it holds nothing but its socket.

ITS INTERFACE: utils/rpc's, machines.json (its client generated beside it, machines_client.py): add, remove, list,
state, watch (a feed: each machine's State, then each change); and (1.1) machines added and removed by kind, as jobs
(jobs.py): create, delete, jobs, answer, details -- what it made for each kept in <home>/machines_made.json (made.py);
and (1.2, step 27) a Lighthouse home started on a machine listed, as a job too (servers.py): serve, unserve, servers --
each kept in <home>/servers.json; and (1.3, step 27.3) this machine lent to such a home, and taken back: lend, unlend;
and (1.4, "Step 25", 1, "Trouble") a machine's link tried again at once: retry; and (1.5, step 32.1) a home running on
a machine joined, for this machine to be its client: join -- and each machine said to be a client that dialed in
(`dialed`: reached the way back) or one this home reaches itself; and (1.9, step 45) a Lighthouse instance of a server's
folder on another machine listed (`add`'s `instance`, A LIGHTHOUSE INSTANCE ON A MACHINE below).

THE WAY BACK (27.3). A channel a machine's far end opens (its run/back.sock: lighthouse/core/link/back.py) is a command
the home on that machine runs here -- answered (Machine's `back`) only while this machine is lent to it (servers.py's
LENDING), its environment this service's less LIGHTHOUSE_* and AG_*; refused otherwise. Taking it back ends each such
command at once.

A MACHINE'S LINK. For each machine listed it keeps a link up (Machine): runs its `reach` -- the command that runs a
Python 3 there, given -I -S -q -i so that it runs each line as it comes --, sends the loader and, where the machine has
not this version, the bundle (bundle.py, loader.py), whose far end starts the machine's supervisor if none runs (with
the home's owner token) and says hello; then carries every connection to run/machines/<name>/supervisor.sock over the
pipe (lighthouse/core/link). A link that ends -- its pipe closed, nothing heard for a while, its reach failed -- is tried
again with backoff (BACKOFF: 1 s, doubling to 60, from 1 s again after a link that held STEADY s); meanwhile the
machine is `unreachable` since then, and its supervisor there and what it runs run on. Its reach's standard error, and
what its far end says, go to the home's logs/machines/<name>.log.

ITS TROUBLE, SAID (1.4). A try that fails keeps in the machine's state what its reach wrote to that log during the try
(`said`: causes.py's lines of it, the reach's own words alone, what looks like a secret cut out), the cause they name in
plain words where it is one known (`hint`), and when it is tried next (`next`; none while a try is on). `retry` wakes
the backoff's wait: tried at once, its backoff from BACKOFF's first again -- as the service's stop wakes it.

ITS STOP is quick: a `watch` ends as the server stops (its client follows it again once the service is back), where it
would hold the server's graceful stop -- each request read answered first -- for all its STOP_WAIT, and have the
supervisor kill it (an update's restart waited 10 s on it each time); a link still starting has its reach ended first,
so that the start's wait on its pipe ends with it (Machine's `close`).

A LIGHTHOUSE INSTANCE ON A MACHINE (1.9; DESIGN.md, step 45, R1). A server's folder lists the instances of it that run on
other machines in its own machines.json (`add` with `instance`, refused in any other folder: store.py's `instance`); it
then runs this service too, by its own supervisor, as `server-machines` (`server_declared`: the same code, named
apart from an instance's own `machines`, so restarts, updates and status never take one for the other). Such a
machine's link is made the same way -- its reach, the loader, the bundle -- but its far end is told it is an instance
(bundle.start's `instance`): no supervisor started there, no socket of it on this side, no way back; it listens in the
instance's data folder there on the server's database, log and router sockets (lighthouse/core/link/attach.py), and each
connection to one is a channel it opens back, {"server": "db" | "log" | "router"}, which `back` connects here to this
folder's own socket of that name (core/home.py's db_socket, log_socket, router_socket) -- for a machine listed as an
instance alone, and for those three alone; anything else refused in plain words. Its link up and down is said in
machines.log as any other's. An instance is never a client: not used, not lent, no home served there, not looked
through for Lighthouses.

WHO MAY DO WHAT THERE. A connection to a machine's socket says hello as it would to the home's supervisor, with its
token; the near end asks the home's supervisor whose that is (`whois`) and says hello to the machine's supervisor as its
owner acting as that client (`hello {as, connect}`) -- with the owner's token there, which its far end read -- so a
client reaches there what it started there, and no more, as on the home; the home's owner, everything. A token the
home's supervisor does not know is refused, as one that is not a token, before anything reaches the machine.
"""

import errno
import json
import os
import queue
import shlex
import shutil
import signal
import socket
import subprocess
import threading
import time
from typing import Any, Dict, Iterator, List, Optional, Sequence

from lighthouse.core import home as homes
from lighthouse.core.clients import supervisor as sv
from lighthouse.core.link import back as way_back
from lighthouse.core.link import channels
from lighthouse.core.link import link as near
from lighthouse.core.services import Service as Declared
from lighthouse.core.services import process
from lighthouse.utils import rpc

from . import bundle, causes, found, listdir, remote, starts, store
from . import servers
from .jobs import Jobs
from .made import Made
from .runner import Runner
from .servers import Servers


def _listdir_source() -> str:
    """listdir.py as it is, run on a machine by its supervisor (found.py's way: the file's own text)."""
    with open(listdir.__file__, encoding="utf-8") as fh:
        return fh.read()

NAME = "machines"                   # its name in the supervisor
SERVER_NAME = "server-machines"     # (1.9, step 45) its name in a server's folder's supervisor (`server_declared`)
SOCKET = homes.MACHINES_SOCKET      # in the home's run/
LOG = "machines.log"                # in the home's logs/
INTERFACE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "machines.json")
BACKOFF = (1.0, 60.0)               # a link tried again after the first, doubling to the second
STEADY = 60.0                       # a link that held this long: the next tried after BACKOFF's first again
START_WAIT = 10.0                   # how long `ensure` waits for it to answer
STOP_WAIT = 10.0
HELLO_WAIT = 10.0                   # how long a connection to a machine's socket has to say hello
END_WAIT = 3.0                      # a reach told to end (its stdin closed, then SIGTERM): how long before SIGKILL
#: (1.9, step 45) what an instance's link carries back to this server (module doc): each of the server's sockets by its
#: name over the link, where it is here, and what it is, in words
SERVER_SOCKETS = {"db": (homes.db_socket, "database service"), "log": (homes.log_socket, "log service"),
                  "router": (homes.router_socket, "router")}


def say(text: str) -> None:
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} machines {os.getpid()}: {text}", flush=True)


def _line(obj: Dict[str, Any]) -> bytes:
    return json.dumps(obj, separators=(",", ":")).encode() + b"\n"


#: (27.3) what a command the way back runs here does not inherit: what ties this service to its own home
NOT_LENT = ("LIGHTHOUSE_", "AG_")


def _lent_env() -> Dict[str, str]:
    """The environment a command the way back runs here gets: this service's, less what names its own home -- what it
    runs is another home's."""
    return {k: v for k, v in os.environ.items() if not k.startswith(NOT_LENT)}


class Machine:
    """One machine listed: its socket on the home, its link kept up, its state (module doc)."""

    def __init__(self, owner: "Machines", entry: store.Entry):
        self.owner, self.entry, self.name = owner, entry, entry["name"]
        self.instance = store.instance(entry)        # (1.9) a Lighthouse instance of this server's: no supervisor there
        self.stopped = threading.Event()
        self.lock = threading.Lock()
        self.link: Optional[near.Link] = None
        self.proc: Optional[subprocess.Popen] = None
        self.token: Optional[str] = None             # its supervisor's owner's token, as its far end said
        self.backs: set = set()                      # (27.3) the way back's commands running here for it
        self.wake = threading.Event()                # (1.4) the backoff's wait woken: retry, or the stop
        self.tried: Optional[tuple] = None           # (1.4) this try's log and where its words in it began
        self.state: Dict[str, Any] = {"name": self.name, "state": "connecting", "since": time.time(), "why": None,
                                      "tries": 0, "pid": None, "started": None, "version": None, "sent": None,
                                      "python": None, "there": None, "machine": None,
                                      "said": None, "hint": None, "next": None}
        home = owner.home
        self.socket = ""
        self.listener: Optional[near.Listener] = None
        if not self.instance:                           # (an instance's: none -- no supervisor there is reached)
            folder = homes.machine_run(home, self.name)
            os.makedirs(folder, mode=0o700, exist_ok=True)
            os.chmod(folder, 0o700)
            self.socket = homes.machine_socket(home, self.name)
            self.listener = near.Listener(self.socket, self.admit, name=f"machine-{self.name}")
        self.thread = threading.Thread(target=self.keep, name=f"machine-{self.name}", daemon=True)
        self.thread.start()

    # -- its state

    def _set(self, **changed: Any) -> None:
        with self.lock:
            came = changed.get("state") == "reachable" and self.state.get("state") != "reachable"
            self.state.update(changed)
            now = dict(self.state)
        self.owner.changed(now)
        if came and not self.instance:                  # (1.7) its folder there marked as this home's, as it is now
            self.owner.mark_soon(self.name)

    def current(self) -> Dict[str, Any]:
        with self.lock:
            return dict(self.state)

    # -- its link, kept up

    def keep(self) -> None:
        delay = BACKOFF[0]
        while not self.stopped.is_set():
            self.wake.clear()
            began = time.monotonic()
            self.tried = None
            try:
                why = self.once()
            except Exception as exc:  # noqa: BLE001 - one try's trouble, said; tried again
                why = f"{type(exc).__name__}: {exc}"
            if self.stopped.is_set():
                break
            held = time.monotonic() - began
            if held >= STEADY:
                delay = BACKOFF[0]
            words = self._words()
            told = dict(why=why, said=causes.said(words) or None, hint=causes.hint(words, why),
                        next=time.time() + delay)
            if self.current()["state"] != "unreachable":
                self._set(state="unreachable", since=time.time(), **told)
            else:
                self._set(**told)
            say(f"{self.name}: the link to the Lighthouse instance there is down ({why}): the server's sockets there "
                f"gone with it; tried again in {delay:g} s" if self.instance else
                f"{self.name}: unreachable ({why}); tried again in {delay:g} s")
            if self.wake.wait(delay):
                if self.stopped.is_set():
                    break
                say(f"{self.name}: tried again now, as asked")
                delay = BACKOFF[0]
                continue
            delay = min(BACKOFF[1], delay * 2)

    def retry(self) -> Dict[str, Any]:
        """(1.4) Its link tried at once, where it is down and waits out its backoff (one being tried, or up: nothing
        to do) -> its state."""
        now = self.current()
        if now["state"] != "reachable" and now["next"] is not None:
            self.wake.set()
        return now

    def _words(self) -> str:
        """What its reach wrote to its log during the try just ended (its last causes.READ_BYTES): '' for none."""
        if self.tried is None:
            return ""
        path, began = self.tried
        try:
            with open(path, "rb") as fh:
                end = fh.seek(0, os.SEEK_END)
                fh.seek(max(began, end - causes.READ_BYTES))
                return fh.read().decode("utf-8", "replace")
        except OSError:
            return ""

    def once(self) -> str:
        """One link: its reach started, the far end started through it, its connections carried until it ends ->
        why it ended."""
        self._set(tries=self.current()["tries"] + 1, next=None)
        logs = os.path.join(homes.logs(self.owner.home), "machines")
        os.makedirs(logs, exist_ok=True)
        route = self.replica_route()
        from . import endpoints

        outgoing = endpoints.data_route(self.owner.home) if not self.instance else None
        connect_only = outgoing is not None and outgoing["machine"] == self.name
        returning = self.return_link()
        if route and not self.replacement_is_open(route):
            return "the new server has not opened this replica's route"
        argv = bundle.command(self.entry["reach"])
        with open(os.path.join(logs, f"{self.name}.log"), "ab") as log:
            log.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} machines: {' '.join(argv[:-4])} ...\n".encode())
            log.flush()
            self.tried = (log.name, log.tell())
            try:
                proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log,
                                        close_fds=True, cwd=self.owner.home, start_new_session=True)
            except OSError as exc:
                return f"its reach did not start: {exc}"
        self.proc = proc
        assert proc.stdin is not None and proc.stdout is not None
        try:
            hello, leftover, done = bundle.start(proc.stdin.fileno(), proc.stdout.fileno(), self.entry["home"],
                                                 None if self.instance else self.owner.owner_token(),
                                                 instance=self.instance,
                                                 server=self.owner.home if self.instance else None, route=route,
                                                 connect_only=connect_only or returning, return_link=returning)
        except bundle.Failed as exc:
            self._end(proc)
            code = proc.poll()
            return f"its far end did not start: {exc}" + (f" (its reach ended: {code})" if code else "")
        link = near.Link(proc.stdout.fileno(), proc.stdin.fileno(), leftover, name=f"machine-{self.name}",
                         opener=self.back)
        with self.lock:
            self.link, self.token = link, (None if self.instance else str(hello["token"]))
        link.start()
        self._set(state="reachable", since=time.time(), why=None, pid=hello.get("pid"),
                  started=bool(hello.get("started")), version=done["version"], sent=done["sent"],
                  python=done["python"], there=done["home"], machine=hello.get("machine"), said=None, hint=None,
                  next=None)
        if self.instance:
            said = hello.get("instance") or {}
            say(f"{self.name}: the link to the Lighthouse instance there is up -- {done['home']}, its data in "
                f"{said.get('data')}: the server's database, log and router reached from there; bundle "
                f"{done['version']} ({'sent' if done['sent'] else 'there already'})")
        else:
            say(f"{self.name}: reachable -- its supervisor pid {hello.get('pid')} "
                f"({'started now' if hello.get('started') else 'running'}), bundle {done['version']}"
                f" ({'sent' if done['sent'] else 'there already'})")
        while not link.wait(0.5):
            if self.stopped.is_set():
                link.stop("its machine was removed")
                link.wait(5.0)
                break
        why = link.why or "the link ended"
        with self.lock:
            self.link = None
        self._end(proc)
        if proc.poll():
            why += f" (its reach ended: {proc.poll()})"
        return why

    def replica_route(self) -> Optional[Dict[str, Any]]:
        if not self.instance:
            return None
        from . import remote

        return next((entry.get("move_route") for entry in remote.kept(self.owner.home).values()
                     if entry.get("link") == self.name and entry.get("home") == self.entry["home"]), None)

    def replacement_is_open(self, route: Dict[str, Any]) -> bool:
        from lighthouse.core.db import write_gate

        phase, move = write_gate.read_state(self.owner.home)
        return phase in ("open", "paused") and move == route["move"]

    def _end(self, proc: subprocess.Popen) -> None:
        """Its reach ended: its stdin closed (the far end's pipe's end), then SIGTERM, then SIGKILL -- each to its
        whole process group (its own session): a reach may be a wrapper whose child holds the pipes (`gcloud compute
        ssh` runs `ssh`), which would otherwise outlive it and keep the link up."""
        for pipe in (proc.stdin, proc.stdout):
            try:
                if pipe is not None:
                    pipe.close()
            except OSError:
                pass
        for sig in (None, signal.SIGTERM, signal.SIGKILL):
            if sig is not None:
                try:
                    os.killpg(proc.pid, sig)
                except OSError:
                    pass
            try:
                proc.wait(END_WAIT)
                return
            except subprocess.TimeoutExpired:
                continue

    # -- the way back (27.3)

    def back(self, to: Any) -> Any:
        """A channel its far end opened: the way back (lighthouse/core/link/back.py) -- a command run here for the home
        on that machine, only while this machine is lent to it (servers.py's LENDING) -- or (1.9) one of this server's
        sockets, for an instance (`to_server`) -> (its socket, connecting). OSError: refused."""
        if isinstance(to, dict) and "server" in to:
            return self.to_server(to.get("server"))
        if to != "back":
            raise OSError(errno.EINVAL, f"this end connects nothing to {to!r}")
        if self.stopped.is_set() or not self.owner.lends(self.name):
            raise OSError(errno.EPERM, f"this machine is not lent to the Lighthouse home on {self.name} (Settings -> "
                                       "Machines lends it)")
        here, there = socket.socketpair()
        runner = way_back.Runner(there, env=_lent_env(), on_end=self._back_ended)
        with self.lock:
            self.backs.add(runner)
        runner.start()
        return here, False

    def return_link(self) -> bool:
        from . import endpoints

        folder = self.owner.home
        data = endpoints.return_route(folder)
        return bool(data and data.get("link") == self.name and data.get("source") == self.entry["home"]
                    and homes.is_server(folder))

    def to_server(self, name: Any) -> Any:
        """(1.9, module doc) A channel an instance's far end opened to this server's socket `name` -- its database
        service's, its log service's or its router's -> (a socket connecting to it here, connecting). OSError, in
        plain words: not a machine listed as an instance, not one of those three, or that socket not answering."""
        if not self.instance and (name not in ("db", "log", "router", "control") or not self.return_link()):
            say(f"{self.name}: refused a channel to the server's {name!r}: it is not listed as a Lighthouse instance")
            raise OSError(errno.EPERM, f"{self.name} is not listed as a Lighthouse instance of this server: none of the "
                                       "server's sockets is reached from it")
        if not isinstance(name, str) or (name not in SERVER_SOCKETS and name not in ("handoff", "move-probe", "control")):
            raise OSError(errno.EINVAL, f"an instance reaches the server's database, log and router, not {name!r}")
        if self.stopped.is_set():
            raise OSError(errno.ECONNREFUSED, f"{self.name} is no longer listed")
        if name == "control" and not self.instance:
            from lighthouse.core.db import write_gate
            from . import endpoints

            route = endpoints.return_route(self.owner.home)
            if route is None or write_gate.read_state(self.owner.home) != ("open", route["move"]):
                raise OSError(errno.EPERM, "the replacement is not open for this return")
            return channels.connect({"path": write_gate.socket_path(self.owner.home)})
        if name == "control":
            route = self.replica_route()
            if not route or not route.get("authority") or not self.replacement_is_open(route):
                raise OSError(errno.EPERM, "the replacement's status is available only to a former authority")
            from lighthouse.core.db import write_gate

            return channels.connect({"path": write_gate.probe_socket(self.owner.home)})
        if name in ("handoff", "move-probe"):
            from lighthouse.core.db import write_gate
            from . import remote

            home = self.owner.home
            phase, move = write_gate.read_state(home)
            selected = write_gate.destination(home) if phase == "fenced" else move
            listed = any(row.get("standby") is True
                         and (phase == "open" or row.get("copy") == selected)
                         and row.get("link") == self.name and row.get("home") == self.entry["home"]
                         for row in remote.kept(home).values())
            if name == "handoff" and phase == "fenced":
                plan = write_gate.client_plan(home)
                target = plan.get("roster", {}).get("instances", {}).get(plan.get("target"), {})
                listed = listed or (plan.get("move") == move and plan.get("destination_copy") == selected
                                    and target.get("link") == self.name and target.get("home") == self.entry["home"])
            if phase not in ("open", "paused", "fenced") or not listed:
                raise OSError(errno.EPERM, "handoff is available only to the source's prepared standby")
            if name == "handoff":
                if phase != "fenced":
                    raise OSError(errno.EPERM, "the source must be fenced before exporting its data")
                where, what = write_gate.export_socket, "server handoff"
            else:
                where, what = write_gate.probe_socket, "server move probe"
        else:
            if not homes.is_server(self.owner.home):
                raise OSError(errno.ECONNREFUSED, "this machine no longer serves that replica")
            where, what = SERVER_SOCKETS[name]
        path = where(self.owner.home)
        try:
            if name in ("router", "db"):
                from lighthouse.core.router import bound_socket
                copy = self.router_copy()
                if copy:
                    return bound_socket.connect(path, copy)
            return channels.connect({"path": path})
        except OSError as exc:
            raise OSError(exc.errno or errno.ECONNREFUSED,
                          f"the server's {what} does not answer at {path}: {exc.strerror or exc}") from None

    def router_copy(self) -> Optional[str]:
        """The replica on this configured link, from this server's own records."""
        if not self.instance:
            from . import endpoints
            return (endpoints.return_route(self.owner.home) or {}).get("copy")
        from . import remote
        matches = [row.get("copy") for row in remote.kept(self.owner.home).values()
                   if row.get("link") == self.name and row.get("home") == self.entry["home"]]
        return matches[0] if len(matches) == 1 else None

    def _back_ended(self, runner: Any) -> None:
        with self.lock:
            self.backs.discard(runner)

    def end_backs(self) -> int:
        """What the way back runs here for it ended now -> how many."""
        with self.lock:
            backs, self.backs = list(self.backs), set()
        for r in backs:
            r.stop()
        return len(backs)

    def close(self) -> None:
        """Its link closed and its socket on the home removed (removed, or the service's end) -- a link still starting
        (its far end not said hello yet: an ssh that hangs) its reach's process group told to end first, its pipes
        left open here: their end wakes the start's wait on them (bundle's `_ready`), where closing them here would
        not -- a selector stops watching a file closed under it, and waits on to its START_WAIT."""
        self.stopped.set()
        self.wake.set()
        with self.lock:
            link, proc = self.link, self.proc
        if link is not None:
            link.stop("its machine was removed")
        elif proc is not None and proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except OSError:
                pass
        if self.listener is not None:
            self.listener.close()
        self.end_backs()
        self.thread.join(15.0)
        if proc is not None and proc.poll() is None:
            self._end(proc)

    # -- who may do what there

    def admit(self, conn: Any) -> None:
        """A connection to its socket: its hello read, its token's client asked of the home's supervisor, and said
        hello to the machine's supervisor as that client, through the link (module doc) -- or refused."""
        try:
            line, rest = near.read_line(conn, HELLO_WAIT)
        except EOFError:
            conn.close()
            return
        try:
            hello = json.loads(line)
        except ValueError:
            hello = None
        rid = hello.get("id") if isinstance(hello, dict) else None

        def refuse(words: str) -> None:
            try:
                conn.sendall(_line({"id": rid, "error": words}))
            except OSError:
                pass
            conn.close()
        if not isinstance(hello, dict) or hello.get("op") != "hello":
            return refuse("say hello first, with a token")
        try:
            who = self.owner.whois(str(hello.get("token") or ""))
        except (sv.Refused, OSError) as exc:
            return refuse(f"the home's supervisor did not say whose the token is: {exc}")
        if who["client"] is None:
            return refuse("not a token of the home's supervisor's")
        acting = hello.get("as")
        if who["client"] == "owner":
            as_client, may_connect = acting, hello.get("connect") is True
        elif acting is not None:
            return refuse("only the owner says hello as another client")
        else:
            as_client, may_connect = who["client"], bool(who["connect"])
        with self.lock:
            link, token, state = self.link, self.token, dict(self.state)
        if link is None or link.ended.is_set() or not token:
            since = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(state["since"]))
            return refuse(f"machine {self.name} is {state['state']} since {since}"
                          + (f": {state['why']}" if state.get("why") else ""))
        said: Dict[str, Any] = {"id": rid, "op": "hello", "token": token}
        if as_client is not None:
            said.update({"as": as_client, "connect": may_connect})

        def refusal(error: str) -> bytes:
            return _line({"id": rid, "error": f"machine {self.name}'s supervisor: {error}"})
        link.channel(conn, "supervisor", _line(said) + rest, refusal)


class Machines:
    """machines.json's ops (machines_client.Handlers), and each machine listed kept (module doc). `runner`: what runs
    the commands of an add or a remove by kind (a test's own)."""

    def __init__(self, home: str, runner: Any = None):
        self.home = home
        self.lock = threading.Lock()
        self.machines: Dict[str, Machine] = {}
        self.watchers: List["queue.Queue[Dict[str, Any]]"] = []
        self.client_lock = threading.Lock()
        self._client: Optional[sv.Client] = None
        self.server: Optional[rpc.Server] = None     # (what serves it, once it does: its `stopping` ends a watch)
        folder = os.path.dirname(homes.machine_run(home, "x"))
        os.makedirs(folder, mode=0o700, exist_ok=True)
        os.chmod(folder, 0o700)
        try:
            listed = store.load(home)
        except ValueError as exc:
            say(f"no machine kept: {exc}")
            listed = []
        for entry in listed:
            try:
                self._keep(entry)
            except OSError as exc:                   # (its socket not made: said, the others kept)
                say(f"{entry['name']} not kept: {exc}")
        say(f"keeping {len(listed)} machine{'s' if len(listed) != 1 else ''}"
            + (f": {', '.join(e['name'] for e in listed)}" if listed else ""))
        self.made = Made(home)
        if self.made.carried:
            say(f"{self.made.carried} machine{'s' if self.made.carried != 1 else ''} the Sandboxes app added carried "
                f"over into {self.made.path}")
        self.work = Jobs(self, runner or Runner(), self.made)
        self.served = Servers(self.work, home, on_unlent=self._unlent)

    def _keep(self, entry: store.Entry) -> Machine:
        m = Machine(self, entry)
        with self.lock:
            self.machines[entry["name"]] = m
        self.changed(m.current())
        return m

    def owner_token(self) -> Optional[str]:
        try:
            with open(homes.supervisor_token(self.home), encoding="utf-8") as fh:
                return fh.read().strip() or None
        except OSError:
            return None

    def whois(self, token: str) -> Dict[str, Any]:
        """Whose `token` is, as the home's supervisor says (its owner's client, connected again if lost)."""
        with self.client_lock:
            client = self._client
            if client is None or client.lost is not None:
                client = self._client = sv.connect(self.home)
        return client.whois(token)

    def changed(self, state: Dict[str, Any]) -> None:
        with self.lock:
            watchers = list(self.watchers)
        for q in watchers:
            q.put(dict(state))

    # -- the ops (machines.json)

    def add(self, name: str, reach: Sequence[str], home: str = store.DEFAULT_HOME, client: bool = False,
            used: Optional[bool] = None, folders: Optional[List[str]] = None,
            window: Optional[bool] = None, instance: bool = False) -> store.Entry:
        if instance and not homes.is_server(self.home):
            raise rpc.Refused(f"only a server's folder lists its Lighthouse instances on other machines: {self.home} is "
                              "not one (no role.json saying so)")
        try:
            entry = store.add(self.home, name, list(reach), home, client, used, folders, window, instance)
        except ValueError as exc:
            raise rpc.Refused(str(exc)) from None
        try:
            self._keep(entry)
        except OSError as exc:
            store.remove(self.home, name)
            raise rpc.Refused(f"{name}'s socket on the home: {exc}") from None
        say(f"{name} added: {' '.join(entry['reach'])}, its home there {entry['home']}"
            + (" -- a Lighthouse instance of this server's" if instance else ""))
        return entry

    def _no_instance(self, name: str, doing: str) -> None:
        """(1.9) rpc.Refused where machine `name` is a Lighthouse instance of this server's: `doing` is a client's."""
        if any(e["name"] == name and store.instance(e) for e in store.load(self.home)):
            raise rpc.Refused(f"{name} is a Lighthouse instance of this server: its link carries the server's database, "
                              f"log and router to it, and nothing else -- not {doing}")

    def remove(self, name: str) -> bool:
        listed = store.remove(self.home, name)
        with self.lock:
            m = self.machines.pop(name, None)
        if m is not None:
            m.close()
            shutil.rmtree(homes.machine_run(self.home, name), ignore_errors=True)
            self.changed(dict(m.current(), state="unreachable", since=time.time(), why="removed"))
            say(f"{name} removed: what runs there runs on")
        return listed or m is not None

    def list(self) -> List[store.Entry]:
        return [dict(e, dialed=store.dialed(e), used=store.used(e)) for e in store.load(self.home)]

    def listed(self) -> Dict[str, Dict[str, Any]]:
        """Each machine listed, by name: its entry and its link's state (jobs.py's view of the list)."""
        with self.lock:
            states = {name: m.current() for name, m in self.machines.items()}
        return {e["name"]: {**(states.get(e["name"]) or {"state": "connecting"}), **e} for e in store.load(self.home)}

    # -- by kind, as jobs (jobs.py)

    def create(self, name: str, kind: str, fields: Optional[Dict[str, Any]] = None, folder: Optional[str] = None,
               to: Optional[str] = None, home: str = store.DEFAULT_HOME, folders: Optional[List[str]] = None
               ) -> Dict[str, Any]:
        return self.work.create(name, kind, fields or {}, folder, to, home, folders)

    def delete(self, name: str) -> Dict[str, Any]:
        return self.work.delete(name)

    def jobs(self) -> List[Dict[str, Any]]:
        return self.work.jobs()

    def answer(self, job: str, choice: str, folder: Optional[str] = None) -> Dict[str, Any]:
        return self.work.answer(job, choice, folder)

    def details(self) -> List[Dict[str, Any]]:
        return self.work.details()

    # -- a Lighthouse home on a machine (servers.py, step 27)

    def serve(self, name: str, home: Optional[str] = None, port: Optional[int] = None,
              to: Optional[str] = None) -> Dict[str, Any]:
        self._no_instance(name, "a home served there")
        return self.served.serve(name, home, port, to)

    def unserve(self, name: str) -> Dict[str, Any]:
        return self.served.unserve(name)

    def servers(self) -> List[Dict[str, Any]]:
        return self.served.servers()

    def join(self, name: str, home: Optional[str] = None, code: Optional[str] = None) -> Dict[str, Any]:
        return self.served.join(name, home, code)

    # -- (1.7, step 34) the instances on each machine, and which this home uses as clients (found.py)

    def _sup(self, name: str) -> sv.Client:
        token = self.owner_token()
        if not token:
            raise RuntimeError("this home's supervisor token can't be read")
        return sv.Client(homes.machine_socket(self.home, name), token)

    def instances(self) -> List[Dict[str, Any]]:
        """Each machine's Lighthouse folders looked through, reading only: this one's here, each other one reachable
        over its link, all at once -- one down, or not answering in time, said so. Then (the user's) the home folders
        the clients found name for their servers, where no server found is theirs, looked through on every machine
        too (found.followed): a found client's server is found wherever it is."""
        entries = [e for e in store.load(self.home) if not store.instance(e)]     # (1.9: no supervisor there)
        first = self._look(entries, None)
        data = homes.data(self.home)
        if homes.is_server(data):
            current = next((item for item in first[0]["found"] if item.get("this")), None)
            if current is not None:
                try:
                    current["registered_clients"] = remote.registered_clients(data)
                except remote.RemoteError as exc:
                    say(f"couldn't read the full clients' group sharing: {exc}")
        wanted = found.followed(first, found.home_id(self.home))
        if not wanted:
            return first
        more = self._look(entries, wanted)
        return [found.with_followed(a, b, wanted) for a, b in zip(first, more)]

    def listing(self, name: str, dir: Optional[str] = None) -> Dict[str, Any]:
        """(step 35) The folders in `dir` (none: the machine's home folder) on machine `name` (`local`: this one), as
        listdir.list_dir says them -> {dir, home, folders, more}. Reading only: no executor placed there, nothing kept.
        NotFound where `name` is not listed; Unavailable where its link is down or it does not answer; Invalid where
        `dir` is not a folder there."""
        if name == store.LOCAL:
            try:
                return listdir.list_dir(dir or "")
            except OSError as exc:
                raise rpc.Invalid(str(exc)) from None
        with self.lock:
            m = self.machines.get(name)
        if m is None:
            raise rpc.NotFound(f"no machine {name} is listed")
        st = m.current()
        if st.get("state") != "reachable":
            raise rpc.Unavailable(f"{name} is {st.get('state')}" + (f": {st['why']}" if st.get("why") else ""))
        try:
            sup = self._sup(name)
        except Exception as exc:  # noqa: BLE001 - said
            raise rpc.Unavailable(f"couldn't reach {name}'s supervisor: {exc}") from None
        try:
            out = found._once(sup, ["python3", "-I", "-c", _listdir_source(), json.dumps({"dir": dir or ""})],
                              "listdir", found.WAIT)
            got = json.loads(out.strip().splitlines()[-1])
        except (RuntimeError, ValueError, IndexError, OSError) as exc:
            raise rpc.Unavailable(f"couldn't list {name}: {exc}") from None
        except Exception as exc:  # noqa: BLE001 - the supervisor's own errors, said
            raise rpc.Unavailable(f"couldn't list {name}: {exc}") from None
        finally:
            sup.close()
        if "error" in got:
            raise rpc.Invalid(str(got["error"]))
        return got["got"]

    def _look(self, entries: List[store.Entry], folders: Optional[List[str]]) -> List[Dict[str, Any]]:
        """One look at each machine: its own Lighthouse folders, or `folders` on every one."""
        out: List[Optional[Dict[str, Any]]] = [None] * (len(entries) + 1)

        def here() -> None:
            out[0] = found.look_here(self.home, folders)

        def there(i: int, e: store.Entry) -> None:
            name = e["name"]
            said = folders if folders is not None else store.folders(self.home, name)
            with self.lock:
                m = self.machines.get(name)
            st = m.current() if m is not None else {"state": "connecting", "why": None}
            if st.get("state") != "reachable":
                out[i] = found._found(name, said, error=f"{name} is {st.get('state')}"
                                      + (f": {st['why']}" if st.get("why") else ""))
                return
            try:
                sup = self._sup(name)
            except Exception as exc:  # noqa: BLE001
                out[i] = found._found(name, said, error=f"couldn't reach {name}'s supervisor: {exc}")
                return
            try:
                out[i] = found.look_there(self.home, sup, name, said)
            finally:
                sup.close()

        threads = [threading.Thread(target=here, daemon=True)]
        threads += [threading.Thread(target=there, args=(i + 1, e), daemon=True) for i, e in enumerate(entries)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(found.WAIT + 5)
        names = [store.LOCAL, *[e["name"] for e in entries]]
        return [o if o is not None else found._found(n, [], error="no answer in time") for o, n in zip(out, names)]

    def _used(self, name: str, used: bool) -> store.Entry:
        if used:
            self._no_instance(name, "a client used")
        try:
            entry = store.set_used(self.home, name, used)
        except KeyError:
            raise rpc.NotFound(f"no machine {name} is listed") from None
        say(f"{name} {'used' if used else 'no longer used'} as a client of this home")
        with self.lock:
            m = self.machines.get(name)
        if m is not None:                               # (its watchers told the list changed: they read it again)
            self.changed(dict(m.current(), relisted=True))
        self.mark_soon(name)
        return dict(entry, dialed=store.dialed(entry), used=store.used(entry))

    def use(self, name: str) -> store.Entry:
        return self._used(name, True)

    def unuse(self, name: str) -> store.Entry:
        return self._used(name, False)

    def folders(self, name: str, folders: Optional[List[str]] = None) -> List[str]:
        """Machine `name`'s Lighthouse folders: as they are (`folders` none), or said ([]: the defaults again)."""
        if name != store.LOCAL and not any(e["name"] == name for e in store.load(self.home)):
            raise rpc.NotFound(f"no machine {name} is listed")
        if folders is None:
            return store.folders(self.home, name)
        return store.set_folders(self.home, name, folders)

    # -- (1.7, step 34) the starts the user asks for (starts.py): `starting` says what one runs, `start` runs it

    def _plan(self, what: str, machine: str, path: Optional[str], folder: Optional[str],
              port: Optional[int], client: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        try:
            if what == "client-add-groups":
                return self._client_group_plan(machine, path, client or {})
            if machine != store.LOCAL and not any(e["name"] == machine for e in store.load(self.home)):
                raise rpc.NotFound(f"no machine {machine} is listed")
            if machine != store.LOCAL:
                self._no_instance(machine, "what starts there")
            if what == "client-unlist":
                entry = next((e for e in store.load(self.home) if e["name"] == machine), None)
                if not entry or not store.dialed(entry) or entry["home"] != path:
                    raise ValueError("the selected client registration has changed")
                return {"what": what, "machine": machine, "folder": path, "port": None,
                        "command": starts.said(["lighthouse", "--home", self.home, "machines", "remove", machine])}
            if what in ("client-connect", "client-direct", "client-copy", "client-copy-direct",
                        "client-upgrade", "client-disconnect"):
                return self._client_plan(what, machine, path, folder, client or {})
            if what in ("prepare-move", "prepare-client", "switch-move", "abort-move", "stage-replicas"):
                from lighthouse.core.machines.server_moves import RETURN_DESTINATION, moved_source

                folder_here = homes.data(self.home)
                local_server = homes.split_here(self.home) and homes.is_server(folder_here)
                returning = path == RETURN_DESTINATION and what in ("switch-move", "abort-move")
                if not local_server and not (moved_source(folder_here) and (what == "switch-move" or returning)):
                    raise ValueError("moving requires a local split Lighthouse server")
                if what == "prepare-move":
                    if machine == store.LOCAL or not (folder or "").strip():
                        raise ValueError("choose another machine and a new folder there")
                    return starts.prepare_move(self.home, machine, str(folder).strip())
                if machine != store.LOCAL or not path:
                    raise ValueError("choose a standby of this server")
                if what in ("stage-replicas", "prepare-client"):
                    return starts.switch_move(self.home, path, what)
                status = self._move_status(path)
                if what == "abort-move":
                    if not (status.get("can_resume") or status.get("can_cancel")):
                        raise ValueError("the source has no matching pause or preparation to release")
                    return starts.switch_move(self.home, path, what)
                if not status["ready"]:
                    raise ValueError(status["why"] or "the standby is still copying")
                return starts.switch_move(self.home, path)
            if what == "server" and machine == store.LOCAL:
                return starts.server_here(folder or "", port)
            if what == "server":
                home = (folder or "").strip() or servers.DEFAULT_HOME
                p = int(port or servers.DEFAULT_PORT)
                return {"what": "server", "machine": machine, "folder": home, "port": p, "argv": None,
                        "command": f"lighthouse machines serve {machine} --home {home} --port {p} (this checkout copied "
                                   f"to ~/lighthouse on {machine}, installed, built, and its home started there)"}
            if not (path or "").strip():
                raise ValueError("which server: its home's folder, as found")
            if what == "found":
                return starts.found_server(machine, str(path), port)
            if what == "client":
                if machine == store.LOCAL:          # (a client joins a home on another machine: step 32)
                    raise ValueError("that server is on this machine: a client joins a server on another machine")
                entry = next(e for e in store.load(self.home) if e["name"] == machine)
                return starts.client_here(machine, list(entry["reach"]), str(path), folder or "")
            raise ValueError(f"what to start: server, found or client, not {what!r}")
        except ValueError as exc:
            raise rpc.Invalid(str(exc)) from None

    def _client_group_plan(self, machine: str, copy_id: Optional[str], client: Dict[str, Any]) -> Dict[str, Any]:
        from lighthouse.core.db import write_gate

        data = homes.data(self.home)
        if not homes.is_server(data) or write_gate.read_state(data)[0] != "open":
            raise ValueError("Open Settings on the active data server to add groups to this client.")
        try:
            row = next((c for c in remote.registered_clients(data) if c["id"] == copy_id
                        and c["machine"] == machine and not c["standby"]), None)
        except remote.RemoteError as exc:
            raise ValueError(str(exc)) from None
        if row is None:
            raise ValueError("the selected client registration has changed")
        if row["groups"] is None:
            raise ValueError("this client already has access to all groups")
        groups = starts.client_groups(client)
        return {"what": "client-add-groups", "machine": machine, "folder": row["path"], "port": None,
                "command": f"Share {', '.join(groups)} with {row['name']}. The client will refresh its local data.",
                "copy": row["id"], "data": data, "groups": groups}

    def _client_plan(self, what: str, machine: str, path: Optional[str], folder: Optional[str],
                     client: Dict[str, Any]) -> Dict[str, Any]:
        entries = {entry["name"]: entry for entry in store.load(self.home)}
        if machine != store.LOCAL and machine not in entries:
            raise rpc.NotFound(f"{machine}: no such machine")
        if machine != store.LOCAL and (store.dialed(entries[machine]) or store.instance(entries[machine])):
            raise ValueError("manage the client on its machine or through a direct machine connection")
        if what in ("client-direct", "client-copy-direct"):
            local_data = homes.data(self.home)
            target = found.moved_server(local_data, path) if path else None
            entry = entries.get(machine)
            if not target or target["machine"] != machine or not entry or store.client(entry):
                raise ValueError("choose a backend client on this Lighthouse's active data server")
            groups = starts.client_groups(client) if what == "client-copy-direct" else None
            return starts.client_direct(machine, folder or "", str(path), target, groups)
        if what == "client-copy":
            data = homes.data(self.home)
            if (machine == store.LOCAL or not homes.split_here(self.home) or not homes.is_server(data)
                    or not path or os.path.realpath(path) != os.path.realpath(self.home)
                    or client.get("id") != homes.home_id(self.home)):
                raise ValueError("Open Settings on the active data server to choose which groups to share.")
            name = client.get("name")
            if not isinstance(name, str) or not name or name in entries:
                raise ValueError("choose a new client name")
            return starts.scoped_client(machine, folder or "", data, self.home, name, starts.client_groups(client))
        if what != "client-connect":
            return starts.client_action(what, machine, path or "", folder or "")
        if machine == store.LOCAL:
            raise ValueError("choose another machine for the full client")
        server, named, reach, identity = (client.get(key) for key in ("server", "name", "reach", "id"))
        if not all(isinstance(value, str) and value.strip() for value in (server, named, reach, identity)):
            raise ValueError("enter the server alias, client name and connection command")
        if client.get("replace") and (not path or os.path.realpath(path) != os.path.realpath(self.home)
                                      or identity != homes.home_id(self.home)
                                      or named == machine or (named in entries and not store.client(entries[named]))):
            raise ValueError("choose a new client name to upgrade this Lighthouse's backend-only connection")
        if client.get("replace"):
            from lighthouse.core.db import copy

            local_data = homes.data(self.home)
            role = copy.role(local_data)
            if role and (target := found.moved_server(local_data, role["server"])) and target["machine"] == machine:
                raise ValueError("this client can connect directly to the active server; reopen its upgrade form")
        return starts.client_connect(machine, server, shlex.split(reach), path or "", folder or "", named, identity)

    def _manage_client(self, plan: Dict[str, Any], client: Optional[Dict[str, Any]],
                       path: Optional[str]) -> Dict[str, Any]:
        what, machine = plan["what"], plan["machine"]
        action = {"client-connect": "Connecting the full client", "client-direct": "Starting a full client on the data server",
                  "client-add-groups": "Adding groups to the full client",
                  "client-copy": "Creating a client with selected groups",
                  "client-copy-direct": "Creating a client with selected groups on the data server",
                  "client-upgrade": "Enabling the client's window",
                  "client-disconnect": "Disconnecting the client", "client-unlist": "Removing client registration"}[what]

        def work(job: Any) -> None:
            job.step(f"{action} on {machine}: {plan['folder']}")
            if what == "client-unlist":
                self._plan(what, machine, path, None, None)
                self.remove(machine)
                return
            if what == "client-add-groups":
                from lighthouse.core.machines.server_moves import ServerError, _switch_lock
                from lighthouse.core.db import write_gate

                data = plan["data"]
                try:
                    with _switch_lock(data):
                        if not homes.is_server(data) or write_gate.read_state(data)[0] != "open":
                            raise ServerError("the data server is held by a server move")
                        groups = remote.add_client_groups(data, plan["copy"], machine, plan["groups"])
                except (ServerError, remote.RemoteError, OSError, ValueError) as exc:
                    raise rpc.Refused(str(exc)) from None
                job.said(f"Shared {', '.join(groups)}. The client will refresh when it syncs."
                         if groups else "The selected groups are already shared with this client.")
                return
            argv = plan["argv"]
            copy_wait = servers.INSTALL_WAIT + servers.BUILD_WAIT + servers.START_WAIT + starts.WAIT
            if what == "client-copy":
                code, tail = starts.run_here(argv, None, copy_wait, on_step=job.step)
            elif machine == store.LOCAL:
                import sys

                code, tail = starts.run_here([sys.executable, "-P", "-m", "lighthouse.cli", *argv], None, starts.WAIT)
            else:
                direct = what in ("client-direct", "client-copy-direct")
                script = starts.DIRECT_CLIENT if direct else starts.CLIENT_THERE
                wait = copy_wait if what == "client-copy-direct" else starts.WAIT
                ran = self.served._there(self.served._transport(machine), script, argv, wait)
                code = 0 if ran.ok else 1
                tail = ran.out.decode("utf-8", "replace").strip()
                if not ran.ok:
                    last = tail.splitlines()[-1] if tail else ""
                    tail = "\n".join(dict.fromkeys(line for line in (ran.said(), last) if line))
            if code:
                raise rpc.Refused(tail[-600:] or f"exit {code}")
            if tail.strip():
                job.said(tail.strip().splitlines()[-1])
            if what in ("client-connect", "client-direct", "client-copy", "client-copy-direct"):
                searched = store.folders(self.home, machine)
                if plan["folder"] not in searched:
                    store.set_folders(self.home, machine, [*searched, plan["folder"]])
                if what in ("client-direct", "client-copy-direct") or (
                        what == "client-copy" and client and client.get("replace")):
                    self.unuse(machine)
                    job.said("The previous connection can finish its existing work")
                elif client and client.get("replace"):
                    entry = next((e for e in store.load(self.home) if e["name"] == client["name"]), None)
                    if not entry or not store.client(entry) or not store.dialed(entry):
                        raise rpc.Refused("The new client is not registered here. The old connection is still enabled.")
                    self.unuse(machine)
                    job.said("The previous connection can finish its existing work")

        return self.work._job(what, machine, action, work)

    def _move_status(self, name: Optional[str]) -> Dict[str, Any]:
        from lighthouse.core.machines import server_moves
        from lighthouse.core.machines.server_moves import (RETURN_DESTINATION, ServerError, local_return_plan, moved_source,
                                                        return_status)
        from lighthouse.core.db import client as db, copy, server_move, write_gate
        from . import remote

        folder = homes.data(self.home)
        moved = moved_source(folder)
        if not moved and not (homes.split_here(self.home) and homes.is_server(folder)):
            return {"available": False, "ready": False, "standbys": [],
                    "why": "Open Settings in a client on the current data server's machine to start a move."}
        plan = write_gate.client_plan(folder)
        if (moved and plan.get("target") and write_gate.read_state(folder) == ("fenced", plan["move"])
                and not server_moves.forward_plan(folder)):
            if not plan.get("complete"):
                row = plan["roster"]["instances"][plan["target"]]
                destination = {"name": row["name"], "machine": row["machine"], "folder": row["home"], "client": True}
                return {"available": True, "ready": True, "standbys": [destination],
                        "why": "Retry reconnecting the former server."}
            return {"available": False, "ready": False, "standbys": [],
                    "why": "The data server now runs on the selected client."}
        returning = local_return_plan(folder)
        if moved or name == RETURN_DESTINATION or (returning is not None and not returning.get("complete")):
            local = {"name": RETURN_DESTINATION, "machine": "This client", "folder": folder}
            state = return_status(folder)
            if moved:
                phase, move = write_gate.read_state(folder)
                role = copy.role(folder)
                record = next((row for row in remote.kept(folder).values() if row.get("copy") == move), None)
                if (phase == "fenced" and record and role and role["copy"] == f"former-{move}"
                        and not (db.wait_for(homes.db_socket(folder), 0.3)
                                 and os.path.exists(homes.router_socket(folder)))):
                    standby = {"name": record["name"], "machine": record["machine"], "folder": record["home"]}
                    if name == record["name"]:
                        return {"available": True, "ready": True, "standbys": [local, standby],
                                "why": "Retry connecting the local replica to the new server."}
                    return dict(state, available=True, standbys=[local, standby])
            return dict(state, available=True, standbys=[local])
        mover = remote.Remote(folder)
        standbys = [{"name": key, "machine": row["machine"], "folder": row["home"]}
                    for key, row in remote.kept(folder).items() if row.get("standby")]
        roster = remote.move_roster(folder)
        clients = {key: row for key, row in roster["instances"].items()
                   if roster["copies"].get(row["copy"], {}).get("scope") == "whole"
                   and (not row.get("move_link") or row["move_link"]["anchor"]["folder"] == folder)}
        standbys += [{"name": key, "machine": row["machine"], "folder": row["home"], "client": True}
                     for key, row in clients.items()]
        result: Dict[str, Any] = {"available": True, "standbys": standbys, "ready": False, "why": ""}
        if name is not None and name in clients:
            try:
                return dict(result, **server_moves.client_status(folder, name))
            except (ServerError, ValueError, OSError, rpc.Error) as exc:
                return dict(result, can_prepare=True,
                            can_cancel=(plan.get("target") == name and
                                        write_gate.read_state(folder) == ("open", plan.get("prior"))),
                            why=str(exc))
        if name:
            try:
                record = mover.find(name)
                if not record.get("standby"):
                    return result
                state = write_gate.read_state(folder)
                move = str(record["copy"])
                result["can_resume"] = state == ("paused", move)
                unready = mover.unstaged_instances(record)
                if unready:
                    result["can_stage"] = state[0] == "open" and any(
                        row["name"] in unready for row in mover.replica_routes(record))
                    result["why"] = "Instances without a route to the new server: " + ", ".join(unready)
                    return result
                # A switch can be retried even if promotion already stopped replication.
                if state == ("fenced", move):
                    result["ready"] = True
                else:
                    observed = mover.standby_progress(record)
                    progress = server_move.copy_progress(observed["positions"])
                    result["copy_progress"] = dict(progress, transferring=observed["transferring"])
                    result["ready"] = progress["ready"] == progress["total"]
            except (remote.RemoteError, ValueError, OSError) as exc:
                result["why"] = str(exc)
        return result

    def starting(self, what: str, machine: str, path: Optional[str] = None, folder: Optional[str] = None,
                 port: Optional[int] = None, client: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """What starting it would run -- the machine, the folder, the port, the exact command -- running nothing."""
        if what == "move-status":
            return self._move_status(path)
        plan = self._plan(what, machine, path, folder, port, client)
        return {k: plan[k] for k in ("what", "machine", "folder", "port", "command")}

    def start(self, what: str, machine: str, path: Optional[str] = None, folder: Optional[str] = None,
              port: Optional[int] = None, client: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """It started, as a job (the user's click, once confirmed: never from a look)."""
        plan = self._plan(what, machine, path, folder, port, client)
        if what.startswith("client-"):
            return self._manage_client(plan, client, path)
        if what == "server" and machine != store.LOCAL:
            return self.served.serve(machine, plan["folder"], plan["port"])
        titles = {"prepare-move": "Preparing a server move", "prepare-client": "Preparing the selected client",
                  "switch-move": "Switching the data server",
                  "abort-move": "Resuming writes on the source server",
                  "stage-replicas": "Preparing routes for replicas"}
        if what in titles:
            title = titles[what]

            def move(job: Any) -> None:
                job.step(title)
                code, tail = starts.run_here(plan["argv"], None, starts.WAIT * 4, on_step=job.step)
                if code != 0:
                    raise rpc.Refused(tail or f"server move exited with code {code}")
                if tail:
                    job.said(tail.splitlines()[-1])

            return self.work._job(what, str(plan["machine"]), title, move)
        titles = {"server": f"Starting a server in {plan['folder']}",
                  "found": f"Starting the server in {plan['folder']}",
                  "client": f"Making this machine a client, in {plan['folder']}"}

        def work(job: Any) -> None:
            job.step(f"Running {plan['command']}")
            if plan["machine"] == store.LOCAL:              # (a client starts here, whatever its server's machine)
                code, tail = starts.run_here(plan["argv"], plan["folder"] if what != "client" else None,
                                             starts.WAIT)
            else:
                ran = self.served._there(self.served._transport(machine), starts.FOUND,
                                         [plan["folder"], str(plan["port"])], starts.WAIT)
                code = 0 if ran.ok else 1
                tail = "\n".join(((ran.out or b"") + (ran.err or b"")).decode("utf-8", "replace").strip()
                                 .splitlines()[-20:])
            job.said(tail[-600:])
            if code != 0:
                raise rpc.Refused(f"it did not start: {tail[-400:] or f'exit {code}'}")
        return self.work._job("start", str(plan["machine"]), titles[str(plan["what"])], work)

    def mark_soon(self, name: str) -> None:
        """This home's folder on machine `name` marked (node.json: whose it is, whether it is a client), in the
        background, where the machine is reachable; a mark that can't be written now is written when it is next."""
        def write() -> None:
            with self.lock:
                m = self.machines.get(name)
            entry = next((e for e in store.load(self.home) if e["name"] == name), None)
            st = m.current() if m is not None else {}
            there = st.get("there")
            if entry is None or store.instance(entry) or st.get("state") != "reachable" or not isinstance(there, str) \
                    or not there:
                return
            try:
                sup = self._sup(name)
                try:
                    found.mark(sup, there, found.node_mark(self.home, name, store.used(entry)))
                finally:
                    sup.close()
            except Exception as exc:  # noqa: BLE001 - said; written again when it is next reachable
                say(f"{name}: its folder there not marked now: {exc}")
        threading.Thread(target=write, name=f"mark-{name}", daemon=True).start()

    # -- this machine lent to a home on a machine (servers.py's LENDING, 27.3)

    def lend(self, name: str, named: Optional[str] = None, window: Optional[bool] = None) -> Dict[str, Any]:
        self._no_instance(name, "this machine lent to it")
        return self.served.lend(name, named, window)

    def unlend(self, name: str) -> Dict[str, Any]:
        return self.served.unlend(name)

    def lends(self, name: str) -> bool:
        return self.served.lent(name)

    def _unlent(self, name: str) -> None:
        with self.lock:
            m = self.machines.get(name)
        ended = m.end_backs() if m is not None else 0
        if ended:
            say(f"{name}: no longer lent -- {ended} command{'s' if ended != 1 else ''} it ran here ended")

    def retry(self, name: str) -> Dict[str, Any]:
        """(1.4) Machine `name`'s link tried at once (Machine's `retry`) -> its state as it was asked."""
        with self.lock:
            m = self.machines.get(name)
        if m is None:
            raise rpc.NotFound(f"no machine {name} is listed")
        return m.retry()

    def state(self, name: Optional[str] = None) -> List[Dict[str, Any]]:
        with self.lock:
            kept = list(self.machines.values())
        if name is not None:
            kept = [m for m in kept if m.name == name]
            if not kept:
                raise rpc.NotFound(f"no machine {name} is listed")
        return [m.current() for m in kept]

    def watch(self) -> Iterator[Dict[str, Any]]:
        request = rpc.current()
        q: "queue.Queue[Dict[str, Any]]" = queue.Queue()
        with self.lock:
            self.watchers.append(q)
            kept = list(self.machines.values())
        try:
            for m in kept:
                yield m.current()
            while (request is None or not request.stopped()) and not self.stopping():
                try:
                    yield q.get(timeout=1.0)
                except queue.Empty:
                    continue
        finally:
            with self.lock:
                if q in self.watchers:
                    self.watchers.remove(q)

    def stopping(self) -> bool:
        """Whether the server serving it is stopping (module doc, "its stop")."""
        return self.server is not None and self.server.stopping

    def close(self) -> None:
        with self.lock:
            kept, self.machines = list(self.machines.values()), {}
        for m in kept:
            m.close()
        with self.client_lock:
            if self._client is not None:
                self._client.close()


_interface: Optional[rpc.Interface] = None


def interface() -> rpc.Interface:
    global _interface
    if _interface is None:
        _interface = rpc.Interface.load(INTERFACE_FILE)
    return _interface


def declared() -> Declared:
    """The machines service as core/services runs it: needing none, restarted if it dies."""
    return Declared(NAME, "lighthouse.core.machines.service", SOCKET, needs=(), restart="always", stop_wait=STOP_WAIT,
                    log=LOG, labels={"kind": "machines"}, start_wait=START_WAIT)


def server_declared() -> Declared:
    """(1.9, step 45) The machines service of a server's folder that lists a Lighthouse instance on another machine
    (store.py's `instances`), as its supervisor runs it beside the log service, db-watch and the router: the same code
    and socket (the folder's run/machines.sock), named apart (SERVER_NAME) -- lighthouse/cli/supervised.py's `declared`."""
    return Declared(SERVER_NAME, "lighthouse.core.machines.service", SOCKET, needs=(), restart="always",
                    stop_wait=STOP_WAIT, log=LOG, labels={"kind": "machines", "server": True}, start_wait=START_WAIT)


def main(argv: Optional[List[str]] = None) -> int:
    made: List[Machines] = []

    def handlers(started: process.Started) -> Machines:
        made.append(Machines(started.home))
        return made[-1]
    try:
        return process.main(interface(), handlers, argv, name=NAME, stop_wait=STOP_WAIT,
                            served=lambda started, server: setattr(made[-1], "server", server))
    finally:
        for m in made:
            m.close()


if __name__ == "__main__":
    import sys
    sys.exit(main())
