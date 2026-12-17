"""A pool's front (DESIGN.md, "Step 22", "How it runs"; declared.py's Pool): the process on a pooled service's socket,
its workers behind it -- each a process of the service's `run`, an ordinary rpc server of its handlers on a socket of
its own -- all of them the supervisor's. Standard library, lighthouse.core and lighthouse.utils alone.

    python -P -m lighthouse.core.services.front --declared <JSON: running.py's spec>

Started by `ensure` (running.py) with a supervisor token of its own ("client": true): it starts its workers through
the supervisor as its own processes -- taking back those that run already, a front started again finding its workers
there -- connects to each, and only then listens.

ROUTING. It reads each request's header alone and passes the request on, its body unread, with an id of its own: to
the worker its key (the header's `key` field, Pool.key) is held by, else to the least busy worker -- the fewest
requests in flight (but feeds, open for good), then the fewest keys it answered in the last LOAD_WINDOW, then the
least time its answers of that while took (a key told things alone, a change feed's, weighs nothing), then the fewest
keys held -- which then holds the key while it is active: while it has a request in flight, and `idle` seconds after
its last answer. So one key's requests are answered by one worker, in that worker's lanes, in the order they came; a
request with no key goes to the least busy. Answers come back by the same ids, each to the connection that asked, with
its own id; a cancel goes on to the worker, and a client that hangs up has each of its requests in flight cancelled
there (its handler's `stopped()` turns true). Requests go on to a worker over a relay's connection (rpc's RELAYS): each
carries the caller its client's hello said.

A WORKER THAT ENDS -- its connection closed under it -- has each of its requests in flight answered at once with an
error of the kind "lost", its keys let go of, and is started again through the supervisor (collected and started
anew, or restarted where it still runs but no longer answers; three starts in a minute, then a while between), and
connected to once it answers; meanwhile its keys' requests go to the others.

It answers `hello`, `ping` and `pool` itself: `pool` -> {service, pid, in_flight, keys: {key: worker}, workers: [{n,
name, up, pid, keys, in_flight, served, restarts}]}. Stopped (SIGTERM, SIGINT, SIGHUP; its socket gone; the supervisor
gone), it stops listening, gives its requests in flight `stop_wait` seconds -- but feeds, which end with their
connections -- and ends, its workers left running, to be taken back by the next front (running.py's `stop` stops
them). A service's own front is a Front made otherwise (`accepted`: the context service's took its clients of before
too, until step 22.5b), run by its module's `main` (Pool.front).
"""

import argparse
import itertools
import json
import os
import signal
import socket
import sys
import threading
import time
from collections import deque
from typing import Any, Callable, Deque, Dict, List, Optional, Set, Tuple, cast

from lighthouse.core import lifeline
from lighthouse.core.clients import supervisor as sv
from lighthouse.utils import rpc
from lighthouse.utils.rpc import frames
from lighthouse.utils.rpc.client import open_socket
from lighthouse.utils.rpc.link import Link

STARTS = 3                      # a worker started this many times within a minute waits before the next start
LOAD_WINDOW = 60.0              # a worker's load: the time its answers of this many seconds past took
BACKOFF = (1.0, 30.0)           # ... how long: from, at most
HELLO_WAIT = 5.0


def say(text: str) -> None:
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} pool front {os.getpid()}: {text}", flush=True)


class Worker:
    """One worker, as the front holds it."""

    def __init__(self, n: int, name: str, sock: str, log: str):
        self.n, self.name, self.socket, self.log = n, name, sock, log
        self.link: Optional[Link] = None
        self.pid = 0
        self.keys: Set[str] = set()
        self.in_flight = 0
        self.feeds = 0                              # of those, feeds: open for good, no load of their own
        self.served = 0
        self.restarts = 0
        self.starts: List[float] = []
        self.reviving = False
        self.answered: Deque[Tuple[float, float]] = deque()    # (when, how long it took) of its answers lately

    @property
    def up(self) -> bool:
        return self.link is not None and not self.link.closed.is_set()

    def load(self, now: float) -> float:
        """The seconds its answers of the last LOAD_WINDOW took: what it has been busy with (a tell's none)."""
        while self.answered and now - self.answered[0][0] > LOAD_WINDOW:
            self.answered.popleft()
        return sum(took for _, took in self.answered)


class Flight:
    """A request in flight through the front: who asked it (None: hung up), by which id, the worker it went to, and
    whether it is a feed (answered by its worker with one: not waited for at a stop)."""

    __slots__ = ("client", "cid", "worker", "key", "feed", "sent")

    def __init__(self, client: Optional[Any], cid: Any, worker: Worker, key: Optional[str]):
        self.client, self.cid, self.worker, self.key = client, cid, worker, key
        self.feed = False
        self.sent = time.monotonic()


class Front:
    """The front (module doc), from what `ensure` declared of it."""

    def __init__(self, declared: Dict[str, Any], supervisor: sv.Client):
        self.d = declared
        self.name: str = declared["name"]
        self.path: str = declared["socket"]
        self.key_field: str = declared.get("key") or "key"
        self.idle: float = float(declared.get("idle") or 600.0)
        self.stop_wait: float = float(declared.get("stop_wait") or 10.0)
        self.start_wait: float = float(declared.get("start_wait") or 10.0)
        self.supervisor = supervisor
        self.workers = [Worker(n + 1, name, sock, log) for n, (name, sock, log) in
                        enumerate(zip(declared["names"], declared["sockets"], declared["logs"]))]
        self.lock = threading.Lock()
        self.flights: Dict[int, Flight] = {}
        self.sticky: Dict[str, Worker] = {}
        self.used: Dict[str, float] = {}
        self.busy: Dict[str, int] = {}
        self.answered_at: Dict[str, float] = {}     # when each key's last request was answered (its tells: never)
        self.ids = itertools.count(1)
        self.said: Dict[str, Any] = {}              # the workers' hello: their interface and version
        self.links: Set[Link] = set()
        self.listener: Optional[socket.socket] = None
        self.inode: Optional[int] = None
        self.stopping = False
        self.ended = threading.Event()

    # -- the workers

    def worker_spec(self, w: Worker) -> Dict[str, Any]:
        d = self.d
        return {"name": w.name, "argv": [sys.executable, "-P", "-m", d["run"], "--home", d["home"], "--socket",
                                         w.socket, "--worker", str(w.n), *d.get("args", [])],
                "env": sv.without_own(dict(os.environ)), "cwd": d.get("cwd") or d["home"], "restart": "never",
                "stop_wait": self.stop_wait, "log": w.log, "client": bool(d.get("client")),
                "labels": {**(d.get("labels") or {}), "process": "worker", "service": self.name, "worker": w.n,
                           "socket": w.socket}}

    def _client(self) -> sv.Client:
        """Its supervisor's client, connected again where the connection was lost."""
        if self.supervisor.lost is not None:
            found = sv.supervised()
            if found is not None:
                self.supervisor = sv.Client(*found)
        return self.supervisor

    def start_workers(self) -> None:
        """Each worker started unless it runs (taken back), those beyond the pool's number stopped; then each
        connected to, side by side, `start_wait` seconds at most."""
        client = self._client()
        listed = {p["name"]: p for p in client.list()}
        for w in self.workers:
            p = listed.get(w.name)
            if p is not None and p["state"] in ("running", "stopping", "waiting"):
                say(f"took back worker {w.n} ({w.name}, pid {p['pid']})")
                continue
            if p is not None:
                client.collect(w.name)
            got = client.start(self.worker_spec(w))
            w.starts.append(time.monotonic())
            say(f"started worker {w.n} ({w.name}, pid {got['pid']})")
        mine = {w.name for w in self.workers}
        for p in listed.values():
            labels: Dict[str, Any] = p.get("labels") or {}
            if labels.get("process") == "worker" and labels.get("service") == self.name and p["name"] not in mine \
                    and p["state"] != "exited":
                client.stop(p["name"])                  # (a pool made smaller since)
        threads = [threading.Thread(target=self.connect, args=(w, self.start_wait), daemon=True) for w in self.workers]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

    def connect(self, w: Worker, wait: float) -> bool:
        """`w` connected to and said hello to as a relay, tried for `wait` seconds: whether it answers."""
        end = time.monotonic() + wait
        while not self.stopping:
            try:
                sock = open_socket(w.socket, max(0.05, min(0.5, end - time.monotonic())))
            except rpc.Error:
                if time.monotonic() >= end:
                    return False
                continue
            try:
                sock.settimeout(HELLO_WAIT)
                frames.tune(sock)
                frames.send(sock, {"id": 0, "op": "hello"},
                            frames.dumps({"protocol": frames.PROTOCOL, "relay": True, "front": self.name}))
                got = frames.Reader(sock).read()
                sock.settimeout(None)
            except (OSError, EOFError, frames.FrameError):
                sock.close()
                if time.monotonic() >= end:
                    return False
                time.sleep(0.05)
                continue
            if got is None or "error" in got[0]:
                sock.close()
                say(f"worker {w.n} refused its front: {got[0].get('message') if got else 'it closed'}")
                if time.monotonic() >= end:
                    return False
                time.sleep(0.2)
                continue
            said = cast(Dict[str, Any], frames.loads(got[1]) or {})
            link = Link(sock, answers=lambda l, h, b, w=w: self.from_worker(w, l, h, b),
                        closed=lambda l, w=w: self.worker_gone(w, l), name=f"{self.name}-worker-{w.n}")
            with self.lock:
                w.link, w.pid = link, int(said.get("pid") or 0)
                if not self.said:
                    self.said = {k: said[k] for k in ("interface", "version") if k in said}
            link.start()
            return True
        return False

    def worker_gone(self, w: Worker, link: Link) -> None:
        """`w`'s connection ended (module doc): its requests in flight answered "lost", its keys let go of, and it
        started again."""
        with self.lock:
            if w.link is not link:
                return
            w.link = None
            failed = [(fid, f) for fid, f in self.flights.items() if f.worker is w]
            for fid, f in failed:
                del self.flights[fid]
                self._settle(f)
            for key in w.keys:
                if self.sticky.get(key) is w:
                    del self.sticky[key]
                    self.used.pop(key, None)
            w.keys.clear()
            stopping = self.stopping
        why = f"the worker {w.n} of {self.name} ended while answering it ({link.why}); it is started again"
        for _, f in failed:
            if f.client is not None:
                try:
                    f.client.send({"id": f.cid, "error": rpc.Lost.kind, "message": why,
                                   "details": {"worker": w.n}})
                except rpc.Error:
                    pass
        if stopping:
            return
        say(f"worker {w.n} (pid {w.pid}) is gone ({link.why}): {len(failed)} request(s) in flight answered lost")
        threading.Thread(target=self.revive, args=(w,), name=f"{self.name}-revive-{w.n}", daemon=True).start()

    def revive(self, w: Worker) -> None:
        """`w` started again through the supervisor and connected to (module doc), as long as it takes: where its
        process has ended (the supervisor tells within a second), collected and started anew; where it still runs, given
        `start_wait` to answer (it may be starting), then restarted."""
        with self.lock:
            if w.reviving:
                return
            w.reviving = True
        try:
            pause = BACKOFF[0]
            while not self.stopping:
                now = time.monotonic()
                w.starts = [t for t in w.starts if now - t < 60.0]
                if len(w.starts) >= STARTS:
                    say(f"worker {w.n} started {len(w.starts)} times in a minute: the next in {pause:g} s")
                    time.sleep(pause)
                    pause = min(BACKOFF[1], pause * 2)
                    if self.stopping:
                        return
                try:
                    client = self._client()
                    try:
                        code = client.wait(w.name, 1.0)
                        listed = True
                    except sv.Refused:
                        code, listed = None, False                  # (not the supervisor's: started anew)
                    if listed and code is None:
                        if self.connect(w, self.start_wait):        # it runs: its connection alone was lost, or it
                            say(f"worker {w.n} answers again (pid {w.pid})")    # was starting
                            return
                        say(f"worker {w.n} runs but does not answer: restarted")
                        client.restart(w.name)
                    else:
                        if listed:
                            client.collect(w.name)
                        got = client.start(self.worker_spec(w))
                        say(f"worker {w.n} started again (pid {got['pid']})")
                    w.starts.append(time.monotonic())
                    w.restarts += 1
                except sv.Refused as exc:
                    say(f"worker {w.n} not started again: {exc}")
                if self.connect(w, self.start_wait):
                    say(f"worker {w.n} answers again (pid {w.pid})")
                    return
        finally:
            with self.lock:
                w.reviving = False

    # -- what its clients ask

    def listen(self) -> None:
        try:
            os.unlink(self.path)
        except FileNotFoundError:
            pass
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        listener.bind(self.path)                    # (no umask about it: the process's own, which its other threads'
        os.chmod(self.path, 0o600)                  # files and folders take meanwhile; its folder is the owner's)
        listener.listen(512)
        listener.settimeout(0.25)
        self.listener, self.inode = listener, os.stat(self.path).st_ino
        threading.Thread(target=self._accept, name=f"{self.name}-accept", daemon=True).start()

    def gone(self) -> bool:
        try:
            return os.stat(self.path).st_ino != self.inode
        except OSError:
            return True

    def _accept(self) -> None:
        listener = self.listener
        assert listener is not None
        while not self.stopping:
            try:
                sock, _ = listener.accept()
            except socket.timeout:
                continue
            except OSError:
                if self.stopping:
                    break
                time.sleep(0.25)
                continue
            sock.settimeout(None)
            self.accepted(sock)

    def accepted(self, sock: socket.socket, buffered: bytes = b"") -> None:
        """A client's connection, served (`buffered`: its first bytes, read already). A front of a service's own
        overrides it to take connections of another kind too (the context service's did: its clients of before)."""
        link = Link(sock, requests=self.from_client, closed=self.client_gone, name=f"{self.name}-client",
                    buffered=buffered)
        link.data["own"] = {}
        with self.lock:
            self.links.add(link)
        link.start()

    def hello(self) -> Dict[str, Any]:
        return {"protocol": frames.PROTOCOL, "pid": os.getpid(), **self.said,
                "pool": {"service": self.name, "workers": len(self.workers)}}

    def refusal(self, said: Dict[str, Any]) -> Optional[str]:
        if said.get("protocol") != frames.PROTOCOL:
            return (f"the pool {self.name} at {self.path} speaks rpc protocol {frames.PROTOCOL}, its client "
                    f"{said.get('protocol')!r}: they refuse each other")
        if not self.said:
            return None
        if said.get("interface") not in (None, self.said.get("interface")):
            return f"the pool {self.name} at {self.path} serves {self.said.get('interface')}, not {said.get('interface')}"
        if said.get("version") is not None and not rpc.compatible(str(self.said.get("version")), str(said["version"])):
            return (f"the pool {self.name} at {self.path} serves {self.said.get('interface')} "
                    f"{self.said.get('version')}, its client speaks {said['version']}: they refuse each other")
        return None

    def from_client(self, link: Link, header: frames.Header, body: bytes) -> None:
        if "cancel" in header:
            with self.lock:
                fid = link.data["own"].get(header["cancel"])
                f = self.flights.get(fid) if fid is not None else None
                target = f.worker.link if f is not None else None
            if target is not None:
                try:
                    target.send({"cancel": fid})
                except rpc.Error:
                    pass
            return
        rid, op = header.get("id"), header.get("op")
        if op == "hello":
            try:
                said: Any = frames.loads(body) if body else {}
            except ValueError:
                said = None
            why = self.refusal(cast(Dict[str, Any], said)) if isinstance(said, dict) else "a hello is an object"
            if why:
                link.send({"id": rid, **rpc.Mismatch(why).header()})
                link.close("refused at its hello")
                return
            link.data["hello"] = said
            link.send({"id": rid}, frames.dumps(self.hello()))
            return
        if "hello" not in link.data:
            link.send({"id": rid, **rpc.Mismatch("no hello: a connection's first request is its hello").header()})
            link.close("no hello")
            return
        if op == "ping":
            up = sum(1 for w in self.workers if w.up)
            link.send({"id": rid}, frames.dumps(dict(self.hello(), pong=True, up=up)))
            return
        if op == "pool":
            link.send({"id": rid}, frames.dumps(self.status()))
            return
        self.route(link, header, body)

    def route(self, link: Link, header: frames.Header, body: bytes) -> None:
        """A request passed on (module doc, "Routing")."""
        rid, tell = header.get("id"), bool(header.get("tell"))
        key = header.get(self.key_field)
        key = key if isinstance(key, str) else None
        if self.stopping:
            if not tell:
                link.send({"id": rid, **rpc.Unavailable(f"the pool {self.name} is stopping").header()})
            return
        with self.lock:
            w = self.pick(key)
            fid = next(self.ids)
            if w is not None:
                if not tell:
                    self.flights[fid] = Flight(link, rid, w, key)
                    link.data["own"][rid] = fid
                    w.in_flight += 1
                    if key is not None:
                        self.busy[key] = self.busy.get(key, 0) + 1
                if key is not None:
                    self.used[key] = time.monotonic()
            target = w.link if w is not None else None
        if w is None or target is None:
            if not tell:
                link.send({"id": rid, **rpc.Unavailable(f"no worker of {self.name} answers now").header()})
            return
        out = dict(header, id=fid)
        out.pop("caller", None)                     # (its hello's alone: never one a request says of itself)
        caller = cast(Dict[str, Any], link.data["hello"]).get("caller")
        if caller is not None:
            out["caller"] = caller
        try:
            target.send(out, body)
        except rpc.Error:
            with self.lock:
                f = self.flights.pop(fid, None)
                if f is not None:
                    self._settle(f)
            if f is not None and not tell:                  # (else answered by worker_gone)
                link.send({"id": rid, "error": rpc.Lost.kind,
                           "message": f"the worker {w.n} of {self.name} is gone; it is started again"})

    def pick(self, key: Optional[str]) -> Optional[Worker]:
        """Under the lock: the worker `key` is held by, else the least busy (module doc), which then holds it."""
        if key is not None:
            held = self.sticky.get(key)
            if held is not None and held.up:
                return held
            if held is not None:
                del self.sticky[key]
                held.keys.discard(key)
        live = [w for w in self.workers if w.up]
        if not live:
            return None
        now = time.monotonic()

        def active(w: Worker) -> int:
            return sum(1 for k in w.keys if now - self.answered_at.get(k, -LOAD_WINDOW) < LOAD_WINDOW)
        w = min(live, key=lambda w: (w.in_flight - w.feeds, active(w), w.load(now), len(w.keys), w.n))
        if key is not None:
            self.sticky[key] = w
            w.keys.add(key)
        return w

    def _settle(self, f: Flight) -> None:
        """Under the lock: `f` answered (or given up on)."""
        f.worker.in_flight -= 1
        if f.feed:
            f.worker.feeds -= 1
        else:
            now = time.monotonic()
            f.worker.answered.append((now, now - f.sent))
            if f.key is not None:
                self.answered_at[f.key] = now
        if f.key is not None:
            left = self.busy.get(f.key, 1) - 1
            if left:
                self.busy[f.key] = left
            else:
                self.busy.pop(f.key, None)
            self.used[f.key] = time.monotonic()
        if f.client is not None:
            f.client.data["own"].pop(f.cid, None)

    def from_worker(self, w: Worker, link: Link, header: frames.Header, body: bytes) -> None:
        fid = header.get("id")
        last = not (header.get("feed") or header.get("item"))
        with self.lock:
            f = self.flights.get(fid) if isinstance(fid, int) else None
            if f is None:
                return
            if header.get("feed") and not f.feed:
                f.feed = True
                w.feeds += 1
            if last:
                del self.flights[cast(int, fid)]
                self._settle(f)
                w.served += 1
            client, cid = f.client, f.cid
        if client is not None:
            try:
                client.send(dict(header, id=cid), body)
            except rpc.Error:
                pass

    def client_gone(self, link: Link) -> None:
        """A client hung up: each of its requests in flight cancelled at its worker (its answer dropped)."""
        cancels: List[tuple[Link, int]] = []
        with self.lock:
            self.links.discard(link)
            for fid in list(link.data["own"].values()):
                f = self.flights.get(fid)
                if f is not None:
                    f.client = None
                    if f.worker.link is not None:
                        cancels.append((f.worker.link, fid))
        for target, fid in cancels:
            try:
                target.send({"cancel": fid})
            except rpc.Error:
                pass

    def idle_out(self) -> None:
        """Each key with nothing in flight for `idle` seconds let go of."""
        now = time.monotonic()
        with self.lock:
            for key, at in list(self.used.items()):
                if not self.busy.get(key) and now - at >= self.idle:
                    del self.used[key]
                    self.answered_at.pop(key, None)
                    w = self.sticky.pop(key, None)
                    if w is not None:
                        w.keys.discard(key)

    def status(self) -> Dict[str, Any]:
        with self.lock:
            return {"service": self.name, "pid": os.getpid(), "in_flight": len(self.flights),
                    "keys": {k: w.n for k, w in self.sticky.items()},
                    "workers": [{"n": w.n, "name": w.name, "up": w.up, "pid": w.pid, "keys": sorted(w.keys),
                                 "in_flight": w.in_flight, "served": w.served, "restarts": w.restarts}
                                for w in self.workers]}

    # -- its end

    def stop(self) -> None:
        """Stopped (module doc): no new request; those in flight given `stop_wait` seconds; its workers left running."""
        self.stopping = True
        if self.listener is not None:
            try:
                self.listener.close()
            except OSError:
                pass
        if not self.gone():
            try:
                os.unlink(self.path)
            except OSError:
                pass
        end = time.monotonic() + self.stop_wait
        while time.monotonic() < end:
            with self.lock:
                if not any(not f.feed for f in self.flights.values()):     # (a feed ends with its connection)
                    break
            time.sleep(0.02)
        with self.lock:
            links = list(self.links) + [w.link for w in self.workers if w.link is not None]
        for link in links:
            link.close("the pool's front stopped")
        self.ended.set()


def main(argv: Optional[List[str]] = None, make: Callable[[Dict[str, Any], sv.Client], Front] = Front) -> int:
    """The front's process (module doc); `make`, the Front made of what is declared (a service's own front's)."""
    ap = argparse.ArgumentParser(prog="python -m lighthouse.core.services.front")
    ap.add_argument("--declared", required=True, help="the pool as running.py's spec declares it (JSON)")
    a = ap.parse_args(argv)
    declared = json.loads(a.declared)
    found = sv.supervised()
    if found is None:
        say("a pool's front runs under the supervisor, with a token of its own (its spec's \"client\": true)")
        return 2
    front = make(declared, sv.Client(*found))
    stop = threading.Event()
    def stopped(signum: int, frame: Any) -> None:
        stop.set()
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, stopped)
    lifeline.watch()
    say(f"{front.name}: starting {len(front.workers)} worker(s) of {declared['run']}")
    front.start_workers()
    up = sum(1 for w in front.workers if w.up)
    front.listen()
    say(f"serving {front.path}: {up} of {len(front.workers)} worker(s) answer, keys by {front.key_field!r}, let go of "
        f"after {front.idle:g} s idle")
    for w in front.workers:
        if not w.up:
            threading.Thread(target=front.revive, args=(w,), daemon=True).start()
    tick = max(0.05, min(1.0, front.idle / 4))
    while not stop.wait(tick):
        if front.gone():
            say("its socket is gone: ending")
            break
        front.idle_out()
    say("stopping: what is in flight answered first; the workers go on")
    front.stop()
    say("stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
