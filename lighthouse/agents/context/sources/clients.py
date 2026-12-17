"""The context sources' copies on clients (DESIGN.md, "Step 32", 32.3d2): an agent run on a client (32.3c2) works on
that client's files, so a source that finds files on disk runs a copy there, beside its runs -- one
copy of each source on each client with a live run, its host the agent service, as the home's copy's is (hosting.py).

    Clients                  what the agent service tells of its clients (its execution layer's: this one imports none
                             of it): each agent run on one, the machines listed, a client's supervisor, a source's
                             spec worked out there
    ClientSource             a copy's host: its process started on that client's supervisor from the spec the client
                             works out with its own paths and Python (launch_there.py's `source`), owned there by the
                             agent service as its home copy is; its socket reached through that supervisor's `connect`
                             (the agent service may: its spec's `connect`); fed the watched events of that client's
                             agents alone (the home's copy, the others'); asked before a call through a splice the
                             agent service serves here -- run/sources/<name>@<machine>.sock, 0600 in a 0700 folder
                             (core/home.py's `source_socket`) -- its record run/source-<name>@<machine>.json saying the
                             agents it serves, which asking.py picks it for
    follow(hosting)          a thread: a copy started for each client with a live run, stopped -- its process there,
                             its record and splice here -- once it has none or the home lists it no more; and a
                             copy no host keeps (from before the agent service started again: its source run here no
                             more, or no live run of the client's now) stopped there, then its record and splice
                             removed -- while that client is not reached, kept and tried again every RETRY seconds,
                             said once (step 40.1; a client the home lists no more: its record removed alone)

A CLIENT NOT REACHED. Its copy's record says it is off, and why; asks skip it (never the home's copy instead: that one
looks at the home's files); it is tried again every RETRY seconds, quietly -- one line said as it goes off, one as it
comes back, none per try.
"""

import json
import os
import secrets
import socket
import threading
import time
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Protocol, Set, Tuple

from lighthouse.agents.context.sources import found
from lighthouse.agents.model.plain import as_object
from lighthouse.agents.context.sources.hosting import STOP_WAIT, SourceHost, forget, process_name, stop_listed, stopped_said
from lighthouse.core import home as homes

if TYPE_CHECKING:
    from lighthouse.agents.context.sources.hosting import Hosting
    from lighthouse.core.clients import supervisor as sv

FOLLOW = 3.0                         # seconds between looks at the agents on clients
RETRY = 10.0                         # seconds between tries to reach a client's copy that is off
PUMP = 65536


class Clients(Protocol):
    def placed(self) -> Dict[str, Tuple[str, bool]]: ...       # each agent run on a client: {channel: (machine, live)}
    def listed(self) -> Set[str]: ...                           # the machines the home lists
    def supervisor(self, machine: str) -> "sv.Client": ...      # its supervisor, this service's client of it; raises
    def source_spec(self, machine: str, name: str, token: str) -> Dict[str, Any]: ...  # {spec, socket}; raises


class ClientSource(SourceHost):
    def __init__(self, hosting: "Hosting", source: found.Source, machine: str):
        super().__init__(hosting, source)
        self.machine = machine
        self.record_path = homes.source_record(hosting.home, source.name, machine)
        self.splice = homes.source_socket(hosting.home, source.name, machine)
        self.socket = ""                                       # the client's own path, from its spec
        self.agents: List[str] = []
        self.stopped = threading.Event()
        self.listener: Optional[socket.socket] = None
        self.pid: Optional[int] = None

    # -- what differs from the home's copy

    def _said(self) -> Dict[str, Any]:
        return {"machine": self.machine, "agents": sorted(self.agents), "socket": self.splice}

    def supervisor(self) -> "sv.Client":
        assert self.h.clients is not None
        return self.h.clients.supervisor(self.machine)

    def _mine(self, event: Dict[str, Any]) -> bool:
        return self.h.on_client(str(event.get("agent") or "")) == self.machine

    def _open(self) -> socket.socket:
        s = self.supervisor().connect(path=self.socket)
        s.settimeout(5.0)
        return s

    def ensure(self) -> None:
        """Its process on the client, from the spec the client works out (its paths, its Python), with the token kept
        in its record where one was -- one already running from before taken back."""
        assert self.h.clients is not None
        kept = self._kept_token()
        token = kept or secrets.token_hex(16)
        got = self.h.clients.source_spec(self.machine, self.s.name, token)
        spec, self.socket = dict(got["spec"]), str(got["socket"])
        client = self.supervisor()
        listed = next((p for p in client.list() if p["name"] == self.name), None)
        if listed is not None and listed["state"] != "exited" and kept:
            self.token, self.pid = kept, listed.get("pid")
            if self.seen_restarts is None:                     # (counted from here: its crashes since, `_crashed`)
                self.seen_restarts = listed.get("restarts") or 0
            return
        if listed is not None:                                 # (its token not known, or it ended: started again)
            for stop in (lambda: client.stop(self.name, STOP_WAIT), lambda: client.wait(self.name, STOP_WAIT + 5.0),
                         lambda: client.collect(self.name)):
                try:
                    stop()
                except Exception:  # noqa: BLE001
                    pass
        started = client.start(spec)
        self.token, self.pid, self.seen_restarts = token, started.get("pid"), 0

    # -- its life

    def run(self) -> None:
        was_off = False
        while not self.h.closed.is_set() and not self.stopped.is_set():
            try:
                self.ensure()
            except Exception as exc:  # noqa: BLE001 - not reached, or refused there: off, tried again quietly
                why = str(exc) or type(exc).__name__
                if self.off is None:
                    self.h.say(f"context source {self.s.name} on {self.machine}: off ({why}); tried again every "
                               f"{RETRY:.0f} s")
                self.off, was_off = why, True
                self._record(None)
                self.stopped.wait(RETRY)
                continue
            if was_off or self.off is not None:
                self.h.say(f"context source {self.s.name} on {self.machine}: back (pid {self.pid})")
            else:
                self.h.say(f"context source {self.s.name} on {self.machine}: runs (pid {self.pid})")
            self.off, was_off = None, False
            self._record(self.pid)
            self._splicing()
            if self._connected():
                return                                         # (it crashed too often there: off, as the home's)
            if self.stopped.is_set() or self.h.closed.is_set():
                return
            self.stopped.wait(RETRY)                           # (its connection lost: its client, again, from the top)

    def _crashed_there(self) -> bool:
        """The home copy's `_crashed` (CRASHES ends in CRASH_SPAN: turned off, said), for the copy there; not known
        while the client is not reached."""
        try:
            return self._crashed()
        except Exception:  # noqa: BLE001 - not reached: `run` looks again
            return False

    def _connected(self) -> bool:
        """Its connection kept, as the home's copy's is, until it is lost more than CONNECT_AGAIN can mend: then its
        client is looked at again (`run`). True: it crashed too often, and is off."""
        misses = 0
        while not self.h.closed.is_set() and not self.stopped.is_set():
            c = self._connect()
            if c is None:
                if self._crashed_there():
                    return True
                misses += 1
                if misses > int(RETRY / 0.5):
                    return False
                self.stopped.wait(0.5)
                continue
            misses = 0
            self.conn = c
            threading.Thread(target=self._feeding, args=(c,), name=f"source-feed-{self.s.name}@{self.machine}",
                             daemon=True).start()
            self._serve(c)
            self.conn = None
            c.close()
            if not self.h.closed.is_set() and not self.stopped.is_set() and self._crashed_there():
                return True
        return False

    def close(self) -> None:
        """The hosting closing (the agent service ending): its connection and splice closed here, its process there
        left running -- taken back by the next agent service, as the home's copy is."""
        self.stopped.set()
        self.wake.set()
        if self.conn is not None:
            self.conn.close()
        if self.listener is not None:
            try:
                self.listener.close()
            except OSError:
                pass
            self.listener = None

    def stop(self) -> None:
        """No more agents of the client's, or the client gone: its process there stopped (where it is reached), its
        record and splice here removed."""
        self.close()
        try:
            client = self.supervisor()
            client.stop(self.name, STOP_WAIT)
            client.wait(self.name, STOP_WAIT + 5.0)
            client.collect(self.name)
        except Exception:  # noqa: BLE001 - not reached: it ends with its client, or is taken back by a later copy
            pass
        forget(self.h.home, self.s.name, self.machine)

    def serves(self, agents: List[str]) -> None:
        """The agents it serves there, as its record says them (asking.py picks it for theirs)."""
        if sorted(agents) != sorted(self.agents):
            self.agents = list(agents)
            if self.token:
                self._record(self.pid if self.off is None else None)

    # -- its splice: the workers' way to it

    def _splicing(self) -> None:
        if self.listener is not None:
            return
        folder = os.path.dirname(self.splice)
        os.makedirs(folder, mode=0o700, exist_ok=True)
        os.chmod(folder, 0o700)
        try:
            os.unlink(self.splice)
        except FileNotFoundError:
            pass
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        listener.bind(self.splice)
        os.chmod(self.splice, 0o600)
        listener.listen(16)
        self.listener = listener
        threading.Thread(target=self._accepting, args=(listener,), name=f"source-splice-{self.s.name}@{self.machine}",
                         daemon=True).start()

    def _accepting(self, listener: socket.socket) -> None:
        while not self.stopped.is_set() and not self.h.closed.is_set():
            try:
                down, _ = listener.accept()
            except OSError:
                return
            threading.Thread(target=self._spliced, args=(down,), daemon=True).start()

    def _spliced(self, down: socket.socket) -> None:
        try:
            up = self.supervisor().connect(path=self.socket)
        except Exception:  # noqa: BLE001 - not reached now: the worker's ask fails, as a source not answering does
            down.close()
            return
        up.settimeout(None)
        down.settimeout(None)
        threading.Thread(target=_pump, args=(down, up), daemon=True).start()
        _pump(up, down)


def _pump(src: socket.socket, dst: socket.socket) -> None:
    """Bytes from `src` to `dst` until either ends; then both closed."""
    try:
        while True:
            data = src.recv(PUMP)
            if not data:
                break
            dst.sendall(data)
    except OSError:
        pass
    finally:
        for s in (src, dst):
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            s.close()


def kept_copies(home: str) -> Set[Tuple[str, str]]:
    """The copies on clients a record in run/ says: {(source, machine)}."""
    out: Set[Tuple[str, str]] = set()
    for path in homes.source_records(home):
        try:
            with open(path) as fh:
                r = as_object(json.load(fh))
        except (OSError, ValueError):
            continue
        if r is not None and r.get("machine") and r.get("name"):
            out.add((str(r["name"]), str(r["machine"])))
    return out


def look(h: "Hosting") -> None:
    """One look (`follow`'s): a copy for each client with a live run, the agents each serves, and the rest stopped."""
    assert h.clients is not None
    placed = h.placed()
    try:
        listed = h.clients.listed()
    except Exception:  # noqa: BLE001 - not read now: nothing stopped for it
        return
    wanted = {m for m, live in placed.values() if live and m in listed}
    for name, s in sorted(h.sources.items()):
        if not (s.watches or s.before_call):
            continue
        for machine in sorted(wanted):
            host = h.client_hosts.get((name, machine))
            if host is None:
                host = h.client_hosts[(name, machine)] = ClientSource(h, s, machine)
                threading.Thread(target=host.run, name=f"source-host-{name}@{machine}", daemon=True).start()
            if isinstance(host, ClientSource):
                host.serves([ch for ch, (m, _) in placed.items() if m == machine])
    for key, host in list(h.client_hosts.items()):
        if key[1] not in wanted and isinstance(host, ClientSource):
            h.say(f"context source {key[0]} on {key[1]}: stopped ("
                  f"{'no run of its there now' if key[1] in listed else 'the home lists that machine no more'})")
            host.stop()
            del h.client_hosts[key]
    for name, machine in sorted(kept_copies(h.home) - set(h.client_hosts)):
        if machine in listed and not _left_stopped(h, name, machine):
            continue                                     # (its client not reached now: kept, tried again)
        forget(h.home, name, machine)


def _left_stopped(h: "Hosting", name: str, machine: str) -> bool:
    """(step 40.1) A copy left there from before that no host here keeps, stopped there, said -> True once it has
    (or none runs there), False while that client is not reached: tried again every RETRY seconds, said once."""
    assert h.clients is not None
    key = (name, machine)
    tried = h.leftover_tries.get(key)
    if tried is not None and time.monotonic() - tried < RETRY:
        return False
    why = "no run of its there now" if name in h.sources else "its source is run here no more"
    try:
        was = stop_listed(h.clients.supervisor(machine), process_name(name))
    except Exception as exc:  # noqa: BLE001 - not reached now: tried again, said once
        if tried is None:
            h.say(f"context source {name} on {machine}: left running from before ({why}), not stopped yet ({exc}); "
                  f"tried again every {RETRY:.0f} s")
        h.leftover_tries[key] = time.monotonic()
        return False
    h.leftover_tries.pop(key, None)
    if was is not None:
        h.say(f"context source {name} on {machine}: stopped ({stopped_said(was)}), left from before: {why}")
    return True


def follow(h: "Hosting") -> None:
    """`look`, every FOLLOW seconds, until the hosting closes -- or, where no source runs here, until no copy left
    there from before remains (step 40.1)."""
    while not h.closed.is_set():
        try:
            look(h)
        except Exception as exc:  # noqa: BLE001 - said, and looked again
            h.say(f"context sources on clients: {exc!r}")
        if not h.sources and not kept_copies(h.home):
            return
        h.closed.wait(FOLLOW)
