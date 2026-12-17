"""One connection, as either side holds it (the package's doc): frames read on a thread of its own, written whole under
a lock; requests of its own numbered and their answers waited for; what the other side asks handed on. The server's
connections, the client's, and a pool's front (both ways: its clients', and its workers') are each a Link. Standard
library only.

    Link(sock, requests=, answers=, closed=, buffered=)
        requests(link, header, body)   what the other side asks, as it is read (its reader's thread: quick, or handed
                                       on): a request (its header has "op") or a cancel ({"cancel": id}); none given:
                                       each request answered Refused
        answers(link, header, body)    each answer as it is read, raw (a front's); none given: matched to the request
                                       of its id (`ask`, `wait`)
        closed(link)                   told once it has ended, either way
        buffered                       its first bytes, read already by whatever told it apart from another protocol
    link.ask(op, body, key=, lane=, tell=) -> Waiting   a request sent (Lost: the connection has ended)
    link.wait(waiting, timeout)    its next message: (header, body) -- the answer, an error, or a feed's next; a lost
                                   connection is an error of the kind "lost"; queue.Empty after `timeout`
    link.cancel(id)                a request of its own no longer wanted: the other side told, its answers dropped
    link.call(op, body, timeout)   a request sent and its one answer waited for: (header, body) -- an error among them
                                   (a lost connection's, "lost"); TimedOut after `timeout`, the request cancelled. What a
                                   server asks of a client outside a request (a call back: server.py's `Request.ask`)
    link.send(header, body)        a frame (an answer, a feed's item); Lost: the connection has ended
    link.close(why)                ended: what waits is answered Lost
"""

import itertools
import queue
import socket
import threading
from typing import Any, Callable, Dict, Optional, Tuple

from . import frames
from .errors import Invalid, Lost, Refused, TimedOut
from .frames import Header

Message = Tuple[Header, bytes]


class Waiting:
    """A request of this side's: its id, and its messages as they come."""

    __slots__ = ("id", "messages")

    def __init__(self, number: int):
        self.id = number
        self.messages: "queue.SimpleQueue[Message]" = queue.SimpleQueue()


class Link:
    """One connection (module doc)."""

    def __init__(self, sock: socket.socket, *, requests: Optional[Callable[["Link", Header, bytes], None]] = None,
                 answers: Optional[Callable[["Link", Header, bytes], None]] = None,
                 closed: Optional[Callable[["Link"], None]] = None, name: str = "rpc",
                 body_limit: int = frames.BODY_LIMIT, buffered: bytes = b""):
        frames.tune(sock)
        self.sock = sock
        self.name = name
        self.requests, self.answers, self.closed_then = requests, answers, closed
        self._reader = frames.Reader(sock, body_limit)
        self._reader.buf += buffered                # what was read of it already (a connection told apart first)
        self._writing = threading.Lock()
        self._state = threading.Lock()
        self._ids = itertools.count(1)
        self._waiting: Dict[int, Waiting] = {}
        self.closed = threading.Event()
        self.why = ""
        self.data: Dict[str, Any] = {}               # what its owner keeps of it (a server: the hello, the caller)
        self._thread: Optional[threading.Thread] = None

    def start(self) -> "Link":
        self._thread = threading.Thread(target=self._read, name=f"{self.name}-read", daemon=True)
        self._thread.start()
        return self

    # -- writing

    def send(self, header: Header, body: bytes = b"") -> None:
        broke: Optional[OSError] = None
        with self._writing:
            if self.closed.is_set():
                raise Lost(self.why or "the connection has ended")
            try:
                frames.send(self.sock, header, body)
            except OSError as exc:
                broke = exc
        if broke is not None:                       # (closed once the write lock is let go of: what its end tells may
            self.close(f"the connection broke: {broke}")    # write to other links, whose writers may wait on this one)
            raise Lost(self.why)

    # -- asking the other side

    def ask(self, op: str, body: bytes = b"", *, key: Optional[str] = None, lane: Optional[str] = None,
            tell: bool = False) -> Waiting:
        with self._state:
            if self.closed.is_set():
                raise Lost(self.why or "the connection has ended")
            waiting = Waiting(next(self._ids))
            if not tell:
                self._waiting[waiting.id] = waiting
        header: Header = {"id": waiting.id, "op": op}
        if key is not None:
            header["key"] = key
        if lane is not None:
            header["lane"] = lane
        if tell:
            header["tell"] = True
        try:
            self.send(header, body)
        except BaseException:
            self.forget(waiting.id)
            raise
        return waiting

    def wait(self, waiting: Waiting, timeout: Optional[float] = None) -> Message:
        return waiting.messages.get(timeout=timeout)

    def call(self, op: str, body: bytes = b"", timeout: Optional[float] = None) -> Message:
        """`op` asked and its one answer waited for (module doc)."""
        waiting = self.ask(op, body)
        try:
            header, got = self.wait(waiting, timeout)
        except Exception:
            self.cancel(waiting.id)
            raise TimedOut(f"{op}: no answer in {timeout:g} s") from None
        if header.get("feed"):
            self.cancel(waiting.id)
            return {"id": waiting.id, **Invalid(f"{op}: answered by a feed, not a value").header()}, b""
        return header, got

    def forget(self, number: int) -> None:
        with self._state:
            self._waiting.pop(number, None)

    def cancel(self, number: int) -> None:
        self.forget(number)
        try:
            self.send({"cancel": number})
        except Lost:
            pass

    @property
    def asked(self) -> int:
        """How many of its own requests wait for an answer (a feed's until its end)."""
        with self._state:
            return len(self._waiting)

    # -- reading

    def _read(self) -> None:
        why = "the other side closed the connection"
        try:
            while True:
                try:
                    got = self._reader.read()
                except frames.TooLarge as exc:
                    self._too_large(exc)
                    continue
                if got is None:
                    break
                header, body = got
                if "op" in header or "cancel" in header:
                    if self.requests is not None:
                        self.requests(self, header, body)
                    elif "op" in header and not header.get("tell"):
                        self.send({"id": header.get("id"), **Refused("this side answers no requests").header()})
                elif self.answers is not None:
                    self.answers(self, header, body)
                else:
                    self._answered(header, body)
        except (OSError, EOFError, frames.FrameError, Lost) as exc:
            why = f"the connection broke: {exc}"
        except Exception as exc:  # noqa: BLE001 - a handler of its own failed: the connection cannot be trusted
            why = f"the connection's reader failed: {exc!r}"
        finally:
            self.close(why)

    def _too_large(self, exc: frames.TooLarge) -> None:
        """A frame too long for this side, its body dropped: a request answered so; an answer, its asker told."""
        header = exc.header
        error = {"error": "invalid", "message": str(exc)}
        if "op" in header:
            if not header.get("tell"):
                self.send({"id": header.get("id"), **error})
        elif "id" in header:
            message: Header = {"id": header["id"], **error}
            if self.answers is not None:
                self.answers(self, message, b"")
            else:
                self._answered(message, b"")

    def _answered(self, header: Header, body: bytes) -> None:
        with self._state:
            waiting = self._waiting.get(header.get("id"))         # type: ignore[arg-type]
            if waiting is not None and not header.get("feed") and not header.get("item"):
                del self._waiting[waiting.id]                     # (its last message: an answer, an error, an end)
        if waiting is not None:
            waiting.messages.put((header, body))

    def close(self, why: str = "closed") -> None:
        """Ended (module doc): every request waiting answered Lost, the socket closed, `closed` told."""
        with self._state:
            if self.closed.is_set():
                return
            self.closed.set()
            self.why = why
            waiting, self._waiting = self._waiting, {}
        for w in waiting.values():
            w.messages.put(({"id": w.id, "error": Lost.kind, "message": why}, b""))
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass
        if self.closed_then is not None:
            try:
                self.closed_then(self)
            except Exception:  # noqa: BLE001 - its owner's own trouble
                pass
