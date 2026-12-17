"""An instance's side of the server's router (the package's doc; DESIGN.md, step 43, I2): its connection to the router
made as it starts and kept, joined as the instance it is; made again by itself, with backoff, whenever it ends -- the
router restarted, the server stopped and started again -- so a restart needs nothing of the instance. What the router
passes to it (`serve`) is answered by the function it is given; what it asks of another instance (`call`) is sent.

    RouterLink(socket, instance, name, home, serve)
        start()                 kept connected from now on, on a thread of its own
        call(to, op, args, wait)  `op` of the instance `to`, through the router: its answer's value. Unavailable,
                                plainly: the router is not there now (waited for up to GRACE first: a restart), the
                                instance is not connected, or a connection ended before the answer -- whether it was done
                                then is not known
        up()                    {instance id: whether it is up} as the router says (`instances`: GRACE after one went)
        connected               whether it is joined now
        close()

A home with no router (a whole home: its only instance needs none) is simply never joined: nothing calls through it, as
every agent there is its own."""

import os
import select
import socket
import threading
import time
from typing import Any, Callable, Dict, Optional, Tuple

from lighthouse.core import home as homes
from lighthouse.core.router import bound_socket, launch, server as router
from lighthouse.utils.rpc.client import open_socket
from lighthouse.utils import rpc

BACKOFF = 0.2                   # the first wait before joining again; doubled each time, to a third of the grace at
                                # most -- so a router back within the grace is joined again within it
GRACE = router.GRACE            # how long a call waits for the router to be joined again, before it is refused
ABSENT = 1.0                    # how long a status read waits where the router's socket is not there at all: a router
                                # restarting here binds it again within this; one gone with its machine's link (the
                                # server not reached) is not waited for -- every read of the home waited out the grace


def say(text: str) -> None:
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} router link {os.getpid()}: {text}", flush=True)


class RouterLink:
    def __init__(self, socket: str, instance: str, name: str, home: str,
                 serve: Callable[[str, str, Dict[str, Any]], Any], grace: float = GRACE,
                 said: Callable[[str], None] = say):
        self.socket, self.instance, self.name, self.home = socket, instance, name, home
        self.serve, self.grace, self.said = serve, grace, said
        self.client: Optional[rpc.Client] = None
        self.joined = threading.Condition()
        self._joined = False
        self._since = time.monotonic()      # when it was last joined (or made): the grace runs from then
        self.longest = max(BACKOFF, grace / 3)
        self.stopping = threading.Event()
        self.thread: Optional[threading.Thread] = None
        self._last = ""

    @property
    def connected(self) -> bool:
        """Whether it is joined now: its connection joined and not ended (seen at once, not at the next look)."""
        client = self.client
        return self._joined and client is not None and client.connected

    def start(self) -> "RouterLink":
        self.thread = threading.Thread(target=self._keep, name="router-link", daemon=True)
        self.thread.start()
        return self

    def close(self) -> None:
        """Stopped: the router told first (`leave`), so another instance's calls are refused at once, not after its
        grace."""
        self.stopping.set()
        client = self.client
        if client is not None:
            if self.connected:
                try:
                    client.call("leave", {}, timeout=2)
                except rpc.Error:
                    pass
            client.close()

    def _say_once(self, text: str) -> None:
        if text != self._last:
            self._last = text
            self.said(text)

    def _serve(self, **args: Any) -> Any:
        op = str(args.get("op") or "")
        body = dict(args.get("args") or {})
        version = str(self.client.server.get("version", "")) if self.connected and self.client else ""
        launch.require_server(op, body, version)
        return self.serve(str(args.get("from") or ""), op, body)

    def _open(self, path: str, wait: float) -> socket.socket:
        if homes.copied(self.home):
            return open_socket(path, wait)
        try:
            sock, connecting = bound_socket.connect(path, self.instance, local=True)
            if connecting:
                _, ready, _ = select.select([], [sock], [], wait)
                if not ready or sock.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR):
                    sock.close()
                    raise OSError("connection could not be established")
            sock.setblocking(True)
            return sock
        except OSError as exc:
            raise rpc.Lost(f"nothing answers at {path}: {exc}") from None

    def _keep(self) -> None:
        """Joined, and joined again whenever the connection ends, with backoff -- until closed."""
        wait = BACKOFF
        while not self.stopping.is_set():
            if not os.path.exists(self.socket):
                self.stopping.wait(wait)            # (no router there: a whole home, or a server not started yet)
                wait = min(wait * 2, self.longest)
                continue
            try:
                client = rpc.Client(self.socket, interface=router.interface(), version="1.1",
                                    handlers={"serve": self._serve}, timeout=None, connect_wait=0.5,
                                    reconnect=False, name="router-link", open_connection=self._open)
                client.call("join", {"instance": self.instance, "name": self.name, "home": self.home}, timeout=10)
            except rpc.Error as exc:
                self._say_once(f"not joined to the server's router at {self.socket} ({exc}): trying again")
                self.stopping.wait(wait)
                wait = min(wait * 2, self.longest)
                continue
            with self.joined:
                self.client, self._joined = client, True
                self.joined.notify_all()
            self._say_once(f"joined the server's router as {self.name or self.instance}")
            wait = BACKOFF
            while not self.stopping.is_set() and client.connected:
                self.stopping.wait(0.05)
            with self.joined:
                self._joined = False
                self._since = time.monotonic()
                self.joined.notify_all()
            client.close()
            if not self.stopping.is_set():
                self._say_once("the server's router went: joining again")

    def _client(self, status: bool = False) -> rpc.Client:
        """The joined connection: waited for up to GRACE (a router's restart); Unavailable, plainly, after. `status`
        (a read of which instances are up, asked at every read of the home): waited for only until GRACE after the
        connection went -- at once after that, while the router stays away (its server not reached) -- and only ABSENT
        where its socket is not there at all (its link down)."""
        with self.joined:
            # (a connection just ended, not yet seen ended by `_keep`: it went now)
            went = self._since if status and not self._joined else time.monotonic()
            end = went + self.grace
            if status and not self.connected and not os.path.exists(self.socket):
                end = min(end, went + ABSENT)
            while not self.connected:
                left = min(end - time.monotonic(), 0.05)        # (a connection seen ended at once, by `connected`)
                if end - time.monotonic() <= 0 or self.stopping.is_set():
                    raise rpc.Unavailable(f"the server's router is not reachable at {self.socket}: requests to other "
                                          "Lighthouse instances wait for it")
                self.joined.wait(left)
            assert self.client is not None
            return self.client

    def call(self, to: str, op: str, args: Optional[Dict[str, Any]] = None, wait: float = router.CALL_WAIT) -> Any:
        client = self._client()
        launch.require_server(op, args, str(client.server.get("version", "")))
        try:
            return client.call("call", {"to": to, "op": op, "args": args or {}, "wait": wait}, timeout=wait + 5)
        except rpc.Lost:
            raise rpc.Unavailable("the server's router went while this was on its way to the other Lighthouse instance: "
                                  "whether it was done is not known") from None

    def up(self) -> Dict[str, bool]:
        try:
            got = self._client(status=True).call("instances", {}, timeout=10)
        except rpc.Error:
            return {}
        return {i["id"]: bool(i["up"]) for i in got.get("instances", [])}

    def seen(self) -> Optional[Tuple[Dict[str, bool], bool]]:
        """(I3) Which instances the router says are up, and whether it has run past its grace (`settled`: one it lists
        not is down) -- None where it did not answer (not known)."""
        try:
            got = self._client(status=True).call("instances", {}, timeout=10)
        except rpc.Error:
            return None
        return {i["id"]: bool(i["up"]) for i in got.get("instances", [])}, bool(got.get("settled"))
