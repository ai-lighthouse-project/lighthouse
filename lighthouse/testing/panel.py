"""A panel's own connection to the platform, by hand, for an app's tests: what its panel's `Lighthouse.connect()` opens --
a WebSocket on the app's own origin (/_lighthouse/ws), speaking lighthouse_interface's protocol -- so a test makes the calls
its panel makes, as its panel: checked as a panel's are, each connection a panel of its own (its `id`, which its
requests name: `headers`).

    with Panel(d, "my_app", inst) as p:                 # d: a Platform (platform.py); inst: an instance it opened
        got = p.call("requests.stream", {"path": "edit/open", "query": {"path": f}})   # {"stream": its id}
        frame = p.item(got["stream"])                   # a stream's next item (a backend's frame: {head, data})
        p.call("docs.listing", {"dir": d, "root": d})   # {"value": ...}, or {"error", "message"}

Its handlers, as a panel registers them: `p.handle("panel_tool", fn)` -- fn(args) -> its answer (a tool's: text,
JSON, or {content, isError}), or raises to refuse it (a tool's error result) -- answered whenever the panel reads the platform's call of it; `with
p.serving():` reads (and answers) in a thread of its own meanwhile, for a call the test makes that waits on the panel
(Platform.panel_tool). `p.asked("settings_changed")`: the args of the platform's next call of a handler, kept for it.
`p.id`: the connection's id, as the app's backend is told it (panels.on_open) and its requests carry it
(X-Lighthouse-Panel: `headers`).

`Panel.page(d)`: the page's own connection instead (`/_lighthouse/ws` on the platform's own origin: the compositor's,
bound to no instance -- application_layer/server/api/page_socket.py), as the page's `lighthouse` makes its calls.

Bytes go as the protocol carries them: each bytes value of a message `{"$bytes": [offset, length]}` in it, the bytes
in a binary frame after it. What comes that is not the answer waited for (a stream's items, a handler's call of the
platform's) is kept, for `item` and `next`. Uses wsproto, a dependency of the platform's."""

import contextlib
import itertools
import json
import selectors
import socket
import threading
import time
from collections import deque
from typing import Any, Optional, Tuple

PATH = "/_lighthouse/ws"


def _pack(value: Any) -> Tuple[Any, bytes]:
    blob = bytearray()

    def walk(v: Any) -> Any:
        if isinstance(v, (bytes, bytearray, memoryview)):
            at = len(blob)
            blob.extend(bytes(v))
            return {"$bytes": [at, len(v)]}
        if isinstance(v, dict):
            return {k: walk(x) for k, x in v.items()}
        if isinstance(v, (list, tuple)):
            return [walk(x) for x in v]
        return v
    return walk(value), bytes(blob)


def _unpack(value: Any, blob: bytes) -> Any:
    if isinstance(value, dict):
        if set(value) == {"$bytes"} and isinstance(value["$bytes"], list) and len(value["$bytes"]) == 2:
            at, n = value["$bytes"]
            return blob[at:at + n]
        return {k: _unpack(v, blob) for k, v in value.items()}
    if isinstance(value, list):
        return [_unpack(v, blob) for v in value]
    return value


class Panel:
    """A panel of `app`'s instance `instance`, connected to platform `d` (a Platform) -- or, `port` and `origin`
    given, to any platform; no instance, the page's own connection -- its hellos exchanged (module doc). `timeout`:
    how long each wait is."""

    def __init__(self, d: Any = None, app: str = "", instance: Any = None, port: Optional[int] = None,
                 origin: Optional[str] = None, timeout: float = 30.0):
        from wsproto import ConnectionType, WSConnection
        from wsproto.events import Request
        from lighthouse_app import PROTOCOL_VERSION
        origin = origin or d.origin(app)
        port = port or int(origin.rsplit(":", 1)[1])
        self.timeout = timeout
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=timeout)
        self.ws = WSConnection(ConnectionType.CLIENT)
        query = f"?gatherer={instance.gatherer}&instance={instance.id}" if instance is not None else ""
        self.sock.sendall(self.ws.send(Request(host=f"127.0.0.1:{port}", target=f"{PATH}{query}",
                                               extra_headers=[(b"origin", origin.encode())])))
        self.got: deque = deque()
        self.kept: list = []
        self.text, self.blob, self.held = "", b"", None
        self.accepted: Optional[bool] = None
        self.closed: Optional[int] = None
        self.ids = itertools.count(1, 2)                  # the panel's ids: odd
        self._until(lambda: self.accepted is not None or self.closed is not None)
        if not self.accepted:
            raise ConnectionError(f"{app or 'the page'}'s connection was refused")
        self.handlers: dict = {}
        self._lock = threading.RLock()
        self.say({"hello": {"protocol": PROTOCOL_VERSION, "library": "lighthouse-testing"}})
        self.hello = self.next()
        self.id = str((self.hello or {}).get("hello", {}).get("conn") or "")

    @classmethod
    def page(cls, d: Any, origin: Optional[str] = None, timeout: float = 30.0) -> "Panel":
        """The page's own connection to platform `d` (module doc): from `origin` (the platform's own, by default)."""
        return cls(port=d.port, origin=origin or d.url, timeout=timeout)

    @property
    def headers(self) -> dict:
        """What its requests of its backend carry: the panel they come from."""
        return {"X-Lighthouse-Panel": self.id}

    # -- the wire

    def _until(self, done) -> None:
        from wsproto.events import AcceptConnection, BytesMessage, CloseConnection, Ping, RejectConnection, TextMessage
        while not done():
            try:
                data = self.sock.recv(1 << 20)
            except OSError:
                data = b""
            self.ws.receive_data(data or None)
            for ev in self.ws.events():
                if isinstance(ev, AcceptConnection):
                    self.accepted = True
                elif isinstance(ev, RejectConnection):
                    self.accepted = False
                elif isinstance(ev, TextMessage):
                    self.text += ev.data
                    if ev.message_finished:
                        m, self.text = json.loads(self.text), ""
                        if isinstance(m, dict) and m.get("bytes"):
                            self.held = m
                        else:
                            m = _unpack(m, b"")               # (its bytes values, if any, all empty)
                            if not self._answered(m):
                                self.got.append(m)
                elif isinstance(ev, BytesMessage):
                    self.blob += bytes(ev.data)
                    if ev.message_finished:
                        m, blob, self.held, self.blob = self.held, self.blob, None, b""
                        if m is not None:
                            m.pop("bytes", None)
                            self.got.append(_unpack(m, blob))
                elif isinstance(ev, Ping):
                    self.sock.sendall(self.ws.send(ev.response()))
                elif isinstance(ev, CloseConnection):
                    self.closed = ev.code
                    return
            if not data:
                self.closed = self.closed or -1
                return

    def _answered(self, m: Any) -> bool:
        """A handler's call of the platform's this panel registered a function for: answered."""
        if not (isinstance(m, dict) and "id" in m and isinstance(m.get("call"), str) and m["call"] in self.handlers):
            return False
        try:
            got = self.handlers[m["call"]](m.get("args") or {})
            if m["call"] == "panel_tool":                  # a tool's answer, as the panel kit makes one
                got = got if isinstance(got, dict) and isinstance(got.get("content"), list) else \
                    {"content": [{"type": "text", "text": got if isinstance(got, str) else json.dumps(got)}]}
            self.say({"reply": m["id"], "value": got})
        except Exception as exc:  # noqa: BLE001 - its refusal, as a panel's is
            if m["call"] == "panel_tool":
                self.say({"reply": m["id"], "value": {"content": [{"type": "text", "text": str(exc)}],
                                                      "isError": True}})
            else:
                self.say({"reply": m["id"], "error": getattr(exc, "kind", "error"), "message": str(exc)})
        return True

    def handle(self, name: str, fn: Any) -> None:
        """fn(args) answers the platform's calls of handler `name` (panel_tool, settings_changed, ...) from now on."""
        self.handlers[name] = fn

    def asked(self, name: str) -> dict:
        """The args of the platform's next call of handler `name` (one come already first), what else came kept."""
        def mine(m: Any) -> bool:
            return isinstance(m, dict) and m.get("call") == name and "id" in m
        deadline = time.time() + self.timeout
        while time.time() < deadline:
            found = next((m for m in self.kept if mine(m)), None)
            if found is not None:
                self.kept.remove(found)
                return found.get("args") or {}
            self._until(lambda: self.got or self.closed is not None)
            if not self.got:
                break
            self.kept.append(self.got.popleft())
        raise AssertionError(f"no call of {name}")

    @contextlib.contextmanager
    def serving(self):
        """Its messages read -- and its handlers' calls answered -- in a thread of its own while the block runs: for a
        call the test makes that waits on the panel (Platform.panel_tool)."""
        stop = threading.Event()
        watch = selectors.DefaultSelector()            # (not select.select: a process of many files has fds past 1024)
        watch.register(self.sock, selectors.EVENT_READ)

        def pump() -> None:
            try:
                while not stop.is_set() and self.closed is None:
                    if watch.select(0.05):
                        with self._lock:
                            self._until(lambda: not watch.select(0))
            finally:
                watch.close()
        t = threading.Thread(target=pump, name="lighthouse-test-panel", daemon=True)
        t.start()
        try:
            yield self
        finally:
            stop.set()
            t.join(5)

    def say(self, message: dict) -> None:
        """A message sent as it is, its bytes values carried as the protocol carries them."""
        from wsproto.events import BytesMessage, TextMessage
        value, blob = _pack(message)
        if blob:
            value = {**value, "bytes": len(blob)}
        self.sock.sendall(self.ws.send(TextMessage(data=json.dumps(value))))
        if blob:
            self.sock.sendall(self.ws.send(BytesMessage(data=blob)))

    def next(self) -> Optional[dict]:
        """The next message (one kept first); None once the connection is gone."""
        if self.kept:
            return self.kept.pop(0)
        self._until(lambda: self.got or self.closed is not None)
        return self.got.popleft() if self.got else None

    # -- calls

    def call(self, name: str, args: Optional[dict] = None) -> dict:
        """`name` called with `args` (its instance implied), as the panel calls it: {"value": its answer}, {"stream":
        its id} for a stream, or {"error": its kind, "message": why}."""
        n = next(self.ids)
        self.say({"id": n, "call": name, "args": args or {}})
        deadline = time.time() + self.timeout
        while time.time() < deadline:
            self._until(lambda: self.got or self.closed is not None)
            if not self.got:
                raise ConnectionError(f"{name}: the panel's connection closed")
            m = self.got.popleft()
            if isinstance(m, dict) and m.get("reply") == n:
                if m.get("error"):
                    return {"error": m["error"], "message": m.get("message", "")}
                return {"stream": n} if m.get("stream") else {"value": m.get("value")}
            self.kept.append(m)
        raise TimeoutError(f"{name}: no answer in {self.timeout} s")

    def item(self, stream: int, name: Optional[str] = None) -> Any:
        """The stream's next item -- of `name`, for a stream of {name, value} items: its value --
        what else came meanwhile kept."""
        def mine(m: Any) -> bool:
            return isinstance(m, dict) and m.get("stream") == stream and "item" in m and \
                (name is None or (m["item"] or {}).get("name") == name)
        deadline = time.time() + self.timeout
        while time.time() < deadline:
            found = next((m for m in self.kept if mine(m)), None)
            if found is not None:
                self.kept.remove(found)
                return found["item"]["value"] if name is not None else found["item"]
            self._until(lambda: self.got or self.closed is not None)
            if not self.got:
                break
            self.kept.append(self.got.popleft())
        raise AssertionError(f"stream {stream}: no {name or 'item'}")

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass

    def __enter__(self) -> "Panel":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()


__all__ = ["Panel"]
