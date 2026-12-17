"""The connection between an app's process and Lighthouse: its stdin and stdout, both ways on the one pair. Either side
asks the other; the `lighthouse` object's calls go one way and the app's handlers the other (definition.py).

Each message is one line of JSON. A message may say `"bytes": n`, and exactly n raw bytes follow its line -- never
base64: video frames, screenshots, uploads. Each bytes value in the message stands in its place as
`{"$bytes": [offset, length]}`, a slice of those n bytes (`pack`, `unpack`).

    {"hello": {"protocol": "1.0", "app", "library",         the app's first message; "reattach": it takes a
               "reattach": true}}                           reattach (below)
    {"hello": {"protocol": "1.0", "calls": [...]}}          Lighthouse's answer: the calls it serves; with "refused"
                                                            when it refuses the app (another major)
    {"hello": {..., "reattach": true}}                      Lighthouse, mid-session: attached again (below); the app
                                                            answers with its hello again
    {"id", "call", "args"}                                  a request, either way
    {"reply": id, "value"}                                  its answer
    {"reply": id, "error": kind, "message"}                 or its failure (errors.py)
    {"event": name, "args"}                                 told, never answered; in order
    {"reply": id, "stream": true}                           an answer that is a stream: then its items,
    {"stream": id, "item"}                                  each as it comes,
    {"stream": id, "end": true}                             until its end
    {"stream": id, "error": kind, "message"}                or its failure
    {"cancel": id}                                          a stream (or a call) no longer wanted, by either side

- **Ids** are each side's own: the app's odd, Lighthouse's even, so an id names one request whichever side sends on it.
- **Both majors the same**, or both sides refuse, each saying so (`refusal`): a minor is only additions.
- **A stream may run both ways**: the side that asked sends `{"stream": id, "item"}` on it too (the desktop link), which
  the side answering takes as `Incoming.upstream`, until it sends `{"stream": id, "end": true}` (its items over) or
  cancels (the whole stream over). The side answering ends it for both with its own `end`.
- **Each request is answered in a thread of its own**, so a call back made while a call waits (the app asking Lighthouse
  while Lighthouse waits for its tool's answer) is answered meanwhile. Events are told in order, on a thread of their own.
- **The other side gone** -- its end of the pipe closed, the process dead -- fails every call waiting (`Gone`), ends
  every stream (`Gone`), and cancels every stream being answered.
- **`protocol.*` calls are the connection's own**, answered whatever the app is: `protocol.echo`, a two-way stream
  sending back each item it is sent (bytes too) until either side ends it -- what the conformance check streams with.
- **A reattach** (DESIGN.md, step 23, 6): an app whose stdin and stdout outlive the platform's hold on them (a
  supervisor's process: a dropped stream does not end it) is attached again by a new stream, Lighthouse's first message
  on it `{"hello": {..., "reattach": true}}`. Only an app whose first hello said `"reattach": true` is reattached (any
  other is restarted). The app then fails every request of its own still waiting (`Gone`), ends its streams both ways
  -- those it was answered with (`Gone`), and those it was answering (cancelled) -- and drops what it was still to send
  for the attachment before (a late answer to a request of Lighthouse's before): what it sends after is the new
  attachment's alone, starting with its hello again (with `refused`, should it refuse the new one). Its handlers and
  its state are kept: the process goes on. Lighthouse, reattaching, passes over whatever comes before that hello (what the
  app sent for the attachment before). Ids go on: the app's own count on; Lighthouse's, a new stream's, start again.

    Connection(reader, writer, side, serve, on_event, on_close, on_reattach)
        exchange(mine, first, check) -> theirs   the hellos, before `start`; the app's `mine` (and `check`) said again
                                                 on a reattach
        start()                                  its reader running
        request(call, args, timeout) -> value, or a Stream
        tell(event, args)
        reattach(mine, timeout) -> theirs        Lighthouse's side of a reattach over the same pipes (a test's)
        close()
        serial                                   its number in this process: no other connection's
        attachments                              how many times it was attached: 1, and one more each reattach
    Stream          an answer that is a stream: iterate it, `get(timeout)`, `send(item)` (two-way), `close()` (cancel)
    Streamed        what a side's `serve` returns to answer with a stream: its items, and what to do on a cancel
    Incoming        a request being answered: its id, call, `cancelled`, and `upstream` (the asker's items)

Standard library only."""

import itertools
import json
import queue
import sys
import threading
import time
import traceback
from dataclasses import asdict, is_dataclass
from typing import Any, BinaryIO, Callable, Dict, Iterable, Iterator, List, Optional, Tuple

from .definition import PROTOCOL
from .errors import LighthouseError, Gone, Invalid, NotFound, Refused, error

VERSION = "%d.%d" % PROTOCOL
APP, LIGHTHOUSE = "app", "lighthouse"
_SERIALS = itertools.count(1)      # each connection's `serial`, in this process: none another's
BYTES = "$bytes"
MAX_LINE = 256 * 1024 * 1024       # the longest line read: past it, the other side is not speaking this protocol


# ---------------------------------------------------------------- values with bytes


def pack(value: Any) -> Tuple[Any, bytes]:
    """`value` as JSON can carry it, and the bytes it holds: each bytes value in it `{"$bytes": [offset, length]}`
    into the one blob that follows the message."""
    parts: List[bytes] = []
    size = 0

    def walk(v: Any) -> Any:
        nonlocal size
        if isinstance(v, (bytes, bytearray, memoryview)):
            b = bytes(v)
            parts.append(b)
            size += len(b)
            return {BYTES: [size - len(b), len(b)]}
        if isinstance(v, dict):
            return {str(k): walk(x) for k, x in v.items()}
        if isinstance(v, (list, tuple)):
            return [walk(x) for x in v]
        if is_dataclass(v) and not isinstance(v, type):
            return walk(v.to_dict() if hasattr(v, "to_dict") else asdict(v))
        return v
    out = walk(value)
    return out, b"".join(parts)


def unpack(value: Any, blob: bytes) -> Any:
    """`pack`'s value back: each `{"$bytes": [offset, length]}` the bytes it stands for."""
    def walk(v: Any) -> Any:
        if isinstance(v, dict):
            if len(v) == 1 and BYTES in v and isinstance(v[BYTES], list) and len(v[BYTES]) == 2:
                at, n = v[BYTES]
                return blob[at:at + n]
            return {k: walk(x) for k, x in v.items()}
        if isinstance(v, list):
            return [walk(x) for x in v]
        return v
    return walk(value)


def encode(message: dict) -> bytes:
    """A message as it goes: its line, and after it the bytes it holds (`"bytes": n`). TypeError: not JSON."""
    value, blob = pack(message)
    if blob:
        value["bytes"] = len(blob)
    line = json.dumps(value, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")
    return line + b"\n" + blob


def read_message(reader: BinaryIO) -> Optional[dict]:
    """The next message from `reader`, its bytes put back in place; None at the end. Invalid: not a message."""
    line = reader.readline(MAX_LINE + 1)
    if not line:
        return None
    if not line.endswith(b"\n"):
        if len(line) > MAX_LINE:
            raise Invalid("a line longer than the protocol allows")
        return None                                    # cut off mid-line: the other side is gone
    try:
        msg = json.loads(line)
    except ValueError:
        raise Invalid(f"not JSON: {line[:200]!r}") from None
    if not isinstance(msg, dict):
        raise Invalid(f"not a message: {line[:200]!r}")
    n = msg.pop("bytes", None)
    if n is None:                                      # (no bytes after it: its bytes values, if any, all empty)
        return unpack(msg, b"") if b'"' + BYTES.encode() + b'"' in line else msg
    if not isinstance(n, int) or n < 0:
        raise Invalid(f"bytes: {n!r}")
    blob = b""
    while len(blob) < n:
        got = reader.read(n - len(blob))
        if not got:
            return None
        blob += got
    return unpack(msg, blob)


def refusal(mine: str, theirs: Any, who: str, me: str) -> Optional[str]:
    """Why a side speaking protocol `mine` can't work with one speaking `theirs` (another major, or none), in the
    words both sides say; None: they can."""
    try:
        major = int(str(theirs).split(".", 1)[0])
    except ValueError:
        major = None
    if major is not None and major == int(mine.split(".", 1)[0]):
        return None
    return (f"{who} speaks Lighthouse's app protocol {theirs or '(none)'} and {me} speaks {mine}: a different major "
            f"version, so they refuse each other. Update whichever is older (the platform, or the app's lighthouse_app).")


# ---------------------------------------------------------------- streams


_END = object()


class Stream:
    """An answer that is a stream of items: iterate it (each item as it comes, until its end), or `get(timeout)`. It
    raises its failure where its items stop. `send(item)` sends one the other way (a two-way stream); `close()` says
    it is no longer wanted (`{"cancel"}`). A context manager: closed on leaving."""

    EMPTY = object()        # get(timeout): nothing came within it
    END = _END              # get(): the stream is over

    def __init__(self, conn: "Connection", sid: int, attachment: int = 1):
        self._conn, self.id = conn, sid
        self._attachment = attachment                    # the connection's attachment it was answered on
        self._items: "queue.Queue" = queue.Queue()
        self.ended = False
        self._failed: Optional[LighthouseError] = None

    def __iter__(self) -> Iterator[Any]:
        return self

    def __next__(self) -> Any:
        got = self.get(None)
        if got is _END:
            raise StopIteration
        return got

    def get(self, timeout: Optional[float] = None) -> Any:
        """The next item; `Stream.END` once it is over (its failure raised instead, if it failed); `Stream.EMPTY` if
        none came within `timeout` seconds."""
        try:
            got = self._items.get(timeout=timeout)
        except queue.Empty:
            return Stream.EMPTY
        if got is _END:
            self._items.put(_END)                       # over for every later get too
            if self._failed is not None:
                raise self._failed
        return got

    def send(self, item: Any) -> None:
        """An item the other way, on a stream that runs both ways. Gone: it is over."""
        if self.ended:
            raise Gone("the stream is over")
        if not self._conn._send({"stream": self.id, "item": item}, self._attachment):
            raise Gone("the stream is over: its connection was attached again")

    def close(self) -> None:
        """No longer wanted: the other side told (`cancel`), and the items stop here."""
        if self._conn._forget_receiving(self.id):
            try:
                self._conn._send({"cancel": self.id}, self._attachment)
            except LighthouseError:
                pass
        self._end(None)

    def _put(self, item: Any) -> None:
        self._items.put(item)

    def _end(self, failed: Optional[LighthouseError]) -> None:
        if not self.ended:
            self.ended = True
            self._failed = failed
            self._items.put(_END)

    def __enter__(self) -> "Stream":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


class Streamed:
    """What `serve` returns to answer with a stream: its `items` (any iterable, a generator say), sent as each comes;
    `cancel` called (from the connection's reader) when the asker cancels it or goes, so that a producer waiting on
    something can stop waiting."""

    def __init__(self, items: Iterable[Any], cancel: Optional[Callable[[], None]] = None):
        self.items, self.cancel = items, cancel


class Incoming:
    """A request being answered: its `id` and `call`; `cancelled`, set once the asker cancels it or goes; and
    `upstream`, the items the asker sends on it (a two-way stream), until it ends it."""

    def __init__(self, conn: "Connection", rid: int, call: str, attachment: int = 1):
        self.conn, self.id, self.call = conn, rid, call
        self.attachment = attachment                     # the connection's attachment it came on: answered on it alone
        self.cancelled = threading.Event()
        self._up: "queue.Queue" = queue.Queue()
        self._up_ended = False
        self.on_cancel: Optional[Callable[[], None]] = None

    def upstream(self, timeout: Optional[float] = None) -> Iterator[Any]:
        """The asker's items on this stream, as each comes, until it ends it or cancels (or the connection goes)."""
        while True:
            try:
                got = self._up.get(timeout=timeout)
            except queue.Empty:
                continue
            if got is _END:
                self._up.put(_END)
                return
            yield got

    def _up_put(self, item: Any) -> None:
        self._up.put(item)

    def _up_end(self) -> None:
        if not self._up_ended:
            self._up_ended = True
            self._up.put(_END)

    def _cancel(self) -> None:
        if self.cancelled.is_set():
            return
        self.cancelled.set()
        self._up_end()
        if self.on_cancel is not None:
            try:
                self.on_cancel()
            except Exception:  # noqa: BLE001 - a producer's trouble stopping is its own
                pass


# ---------------------------------------------------------------- the connection


def _close(f: Any) -> None:
    try:
        f.close()
    except (OSError, ValueError):
        pass


class _Waiting:
    def __init__(self) -> None:
        self.done = threading.Event()
        self.value: Any = None
        self.error: Optional[LighthouseError] = None


class Connection:
    """One side of the protocol over `reader` and `writer` (binary file objects). `side`: APP or LIGHTHOUSE (which ids
    are its own). `serve(call, args, incoming)` answers each request of the other side's -- a value, or `Streamed` --
    raising a LighthouseError to refuse it; `on_event(name, args)` takes each event; `on_close(why)` is told once, when
    the connection is over; `on_reattach(theirs)` (the app's side) once Lighthouse has attached again, with its new
    hello, before the app's own hello again is sent -- so what it takes of the new hello (its calls, its protocol) is
    taken before Lighthouse, given that hello, asks the app anything; it sends nothing (Lighthouse passes over what comes
    before the hello)."""

    def __init__(self, reader: BinaryIO, writer: BinaryIO, side: str,
                 serve: Optional[Callable[[str, dict, Incoming], Any]] = None,
                 on_event: Optional[Callable[[str, dict], None]] = None,
                 on_close: Optional[Callable[[str], None]] = None, name: str = "",
                 on_reattach: Optional[Callable[[dict], None]] = None):
        if side not in (APP, LIGHTHOUSE):
            raise ValueError(f"side: {APP} or {LIGHTHOUSE}")
        self._in, self._out = reader, writer
        self.side, self.name = side, name or side
        self.serial = next(_SERIALS)                     # this connection's, in this process (a restarted app's: new)
        self._ids = itertools.count(1 if side == APP else 2, 2)
        self._serve, self._on_event, self._on_close = serve, on_event, on_close
        self._on_reattach = on_reattach
        self._writing = threading.Lock()
        self._tables = threading.Lock()
        self._waiting: Dict[int, _Waiting] = {}
        self._receiving: Dict[int, Stream] = {}
        self._serving: Dict[int, Incoming] = {}
        self._events: "queue.Queue" = queue.Queue()
        self.closed = threading.Event()
        self.why = ""
        self.peer: dict = {}
        self._reader: Optional[threading.Thread] = None
        self.attachments = 1                             # the attachment now: one more each reattach (module doc)
        self._mine: Optional[dict] = None                # my hello and what checks theirs, as `exchange` was given
        self._check: Optional[Callable[[dict], Optional[str]]] = None   # them: said again on a reattach (the app's)
        self._awaiting: Optional[threading.Event] = None    # Lighthouse's reattach, its hello sent: the app's awaited

    # -- the hellos

    def exchange(self, mine: dict, first: bool, check: Optional[Callable[[dict], Optional[str]]] = None) -> dict:
        """The hellos: `mine` sent first (the app) or after the other's (Lighthouse), which `check` reads -- what it says
        is why the other is refused, sent in my hello as `refused` (Lighthouse's), or raised (the app's). -> theirs.
        Refused: either side refused."""
        self._mine, self._check = dict(mine), check
        if first:
            self._send({"hello": mine})
            theirs = self._hello()
            said = theirs.get("refused") or (check(theirs) if check else None)
            if said:
                self._lost(str(said))
                raise Refused(str(said))
            return theirs
        theirs = self._hello()
        said = check(theirs) if check else None
        self._send({"hello": {**mine, **({"refused": said} if said else {})}})
        if said:
            self._lost(said)
            raise Refused(said)
        return theirs

    def _hello(self) -> dict:
        try:
            msg = read_message(self._in)
        except (OSError, ValueError) as exc:
            msg, why = None, str(exc)
        else:
            why = "it ended before saying hello"
        if msg is None:
            self._lost(why)
            raise Gone(f"{self.name}: {why}")
        if not isinstance(msg.get("hello"), dict):
            self._lost("its first message was not a hello")
            raise Invalid(f"{self.name}: its first message was not a hello: {str(msg)[:200]}")
        self.peer = msg["hello"]
        return self.peer

    def start(self) -> "Connection":
        """Its reader and its events' thread running: requests served from now on."""
        self._reader = threading.Thread(target=self._reading, name=f"lighthouse-{self.name}-reads", daemon=True)
        self._reader.start()
        threading.Thread(target=self._telling, name=f"lighthouse-{self.name}-events", daemon=True).start()
        return self

    # -- asking

    def request(self, call: str, args: Optional[dict] = None, timeout: Optional[float] = None,
                cancelled: Optional[threading.Event] = None) -> Any:
        """`call` asked of the other side with `args`: its answer, or a Stream; its failure raised (errors.py). With
        `timeout`, a LighthouseError of kind "timeout" after that many seconds (the request cancelled); (2026-12-10) with
        `cancelled`, one of kind "cancelled" once it is set before the answer came -- the other side told `{"cancel"}`,
        which sets its Incoming's `cancelled`, as the platform's cancel of an agent's call does."""
        if self.closed.is_set():
            raise Gone(f"{call}: {self.name} is closed ({self.why})")
        rid = next(self._ids)
        w = _Waiting()
        with self._tables:
            self._waiting[rid] = w
            attachment = self.attachments
        try:
            self._send({"id": rid, "call": call, "args": args or {}}, attachment)   # (attached again meanwhile:
        except LighthouseError:                                                       # not sent, failed below)
            with self._tables:
                self._waiting.pop(rid, None)
            raise
        if cancelled is None:
            answered = w.done.wait(timeout)
        else:                                            # (looked at often: its cancel, and its time)
            end = None if timeout is None else time.monotonic() + timeout
            while not (answered := w.done.wait(0.05)):
                if cancelled.is_set() or (end is not None and time.monotonic() >= end):
                    break
        if not answered:
            with self._tables:
                self._waiting.pop(rid, None)
            try:
                self._send({"cancel": rid}, attachment)
            except LighthouseError:
                pass
            if cancelled is not None and cancelled.is_set():
                raise LighthouseError(f"{call}: cancelled", "cancelled")
            raise LighthouseError(f"{call}: no answer within {timeout:g} s", "timeout")
        if w.error is not None:
            raise w.error
        return w.value

    def tell(self, event: str, args: Optional[dict] = None) -> None:
        """An event, answered by nothing."""
        self._send({"event": event, "args": args or {}})

    def close(self) -> None:
        """Over from this side: the other side sees its input end, and every call waiting here fails (Gone)."""
        try:
            with self._writing:
                self._out.close()
        except (OSError, ValueError):
            pass
        self._lost("closed")

    def wait(self, timeout: Optional[float] = None) -> bool:
        """Whether it is over, waiting up to `timeout` for it."""
        return self.closed.wait(timeout)

    # -- a reattach (module doc)

    def reattach(self, mine: dict, timeout: Optional[float] = None) -> dict:
        """Lighthouse's side of a reattach, over the same pipes -- a test's, standing in for a platform that attached a
        new stream to the app's process: what this side waited for failed (Gone), its streams ended, what it was
        answering dropped; then `{"hello": {**mine, "reattach": true}}` sent, and the app's hello again waited for (up
        to `timeout`), what came before it passed over. -> the app's hello. Refused: the app's first hello did not say
        it takes a reattach (a platform restarts it instead), or its hello again refused this one."""
        if self.side != LIGHTHOUSE:
            raise ValueError("a reattach is Lighthouse's: the app answers one")
        if not self.peer.get("reattach"):
            raise Refused(f"{self.name}: the app did not say it takes a reattach: restart it instead")
        came = threading.Event()
        with self._writing:
            ended = self._detach(f"{self.name}: attached again", came)
            gone = self._write({"hello": {**mine, "reattach": True}})
        ended()
        if gone:
            self._lost(gone)
            raise Gone(f"{self.name}: {gone}")
        if not came.wait(timeout):
            raise LighthouseError(f"{self.name}: no hello again within {timeout:g} s", "timeout")
        if self.closed.is_set():
            raise Gone(f"{self.name}: {self.why}")
        said = self.peer.get("refused")
        if said:
            self._lost(str(said))
            raise Refused(str(said))
        return self.peer

    def _reattached(self, theirs: Any) -> None:
        """A hello mid-session, from the reader: the app's side of a reattach -- the new hello taken (`on_reattach`),
        what was the attachment before's ended and dropped, and its hello said again, at once (nothing of the new
        attachment's goes before it); or, on Lighthouse's side, the app's hello again (`reattach`'s)."""
        if self.side == LIGHTHOUSE:
            done = self._awaiting
            if done is None or not isinstance(theirs, dict):
                print(f"lighthouse: {self.name}: a hello mid-session, unasked: passed over", file=sys.stderr, flush=True)
                return
            self.peer, self._awaiting = theirs, None
            done.set()
            return
        if not isinstance(theirs, dict) or not theirs.get("reattach") or not (self._mine or {}).get("reattach"):
            print(f"lighthouse: {self.name}: a hello mid-session that is no reattach (or one it did not say it takes): "
                  f"passed over", file=sys.stderr, flush=True)
            return
        said = self._check(theirs) if self._check else None
        if not said and self._on_reattach is not None:
            # taken before the hello again goes: Lighthouse, given it, may ask at once, and a handler of the app's
            # answering would find the hello before's calls (a test's `has` did, on a busy machine)
            try:
                self._on_reattach(theirs)
            except Exception:  # noqa: BLE001 - the app's own trouble with it
                traceback.print_exc(file=sys.stderr)
        with self._writing:
            ended = self._detach(f"{self.name}: Lighthouse attached again")
            self.peer = theirs
            try:
                gone = self._write({"hello": {**(self._mine or {}), **({"refused": said} if said else {})}})
            except Gone:
                gone = self.why or "closed"
        ended()
        if gone or said:
            self._lost(str(gone or said))

    def _detach(self, why: str, awaiting: Optional[threading.Event] = None) -> Callable[[], None]:
        """The attachment over (`_writing` held, so nothing of it is sent after: each answer of it dropped, `_send`'s
        attachment) -> what ends what it held, called once `_writing` is let go: what waited failed, the streams
        ended, what was being answered cancelled."""
        with self._tables:
            self.attachments += 1
            self._awaiting = awaiting
            waiting, self._waiting = self._waiting, {}
            receiving, self._receiving = self._receiving, {}
            serving, self._serving = list(self._serving.values()), {}

        def ended() -> None:
            gone = Gone(why)
            for w in waiting.values():
                w.error = gone
                w.done.set()
            for s in receiving.values():
                s._end(gone)
            for inc in serving:
                inc._cancel()
        return ended

    # -- sending

    def _send(self, message: dict, attachment: Optional[int] = None) -> bool:
        """`message` sent -> True; False: it was for `attachment`, over since (a reattach), so dropped. Gone: the
        connection is lost; Invalid: not something the protocol carries."""
        try:
            raw = encode(message)
        except (TypeError, ValueError) as exc:
            raise Invalid(f"not something the protocol carries: {exc}") from None
        with self._writing:
            if attachment is not None and attachment != self.attachments:
                return False
            gone = self._write(raw)
        if gone:
            self._lost(gone)
            raise Gone(f"{self.name}: {gone}")
        return True

    def _write(self, raw: Any) -> Optional[str]:
        """A message (or its bytes, encoded) written, `_writing` held -> None; or why it could not be, the other side
        gone (the caller, `_writing` let go, loses the connection so). Gone: it is closed already."""
        if isinstance(raw, dict):
            raw = encode(raw)
        if self.closed.is_set() and self.why:
            raise Gone(f"{self.name} is closed ({self.why})")
        try:
            self._out.write(raw)
            self._out.flush()
        except (OSError, ValueError) as exc:
            return f"the other side is gone ({exc.__class__.__name__})"
        return None

    def _forget_receiving(self, sid: int) -> bool:
        with self._tables:
            return self._receiving.pop(sid, None) is not None

    # -- reading

    def _reading(self) -> None:
        why = "the other side ended"
        while True:
            try:
                msg = read_message(self._in)
            except Invalid as exc:
                why = f"the other side broke the protocol: {exc}"
                break
            except (OSError, ValueError) as exc:
                why = f"its input failed: {exc}"
                break
            if msg is None:
                break
            try:
                self._take(msg)
            except Exception:  # noqa: BLE001 - one message's trouble ends nothing
                traceback.print_exc(file=sys.stderr)
        self._lost(why)
        _close(self._in)

    def _take(self, msg: dict) -> None:
        if "hello" in msg:
            return self._reattached(msg["hello"])
        if self._awaiting is not None:
            return                                         # (Lighthouse reattaching: the app's, before its hello again)
        if "call" in msg and "id" in msg:
            rid, call = msg["id"], str(msg["call"])
            args = msg.get("args") if isinstance(msg.get("args"), dict) else {}
            with self._tables:
                inc = self._serving[rid] = Incoming(self, rid, call, self.attachments)
            threading.Thread(target=self._answer, args=(inc, args), name=f"lighthouse-{self.name}-{call}",
                             daemon=True).start()
        elif "reply" in msg:
            with self._tables:
                w = self._waiting.pop(msg["reply"], None)
                if w is not None and msg.get("stream"):
                    w.value = self._receiving[msg["reply"]] = Stream(self, msg["reply"], self.attachments)
            if w is None:
                return
            if "error" in msg:
                w.error = error(str(msg.get("error") or "error"), str(msg.get("message") or ""))
            elif not msg.get("stream"):
                w.value = msg.get("value")
            w.done.set()
        elif "stream" in msg:
            sid = msg["stream"]
            with self._tables:
                s = self._receiving.get(sid)
                inc = self._serving.get(sid) if s is None else None
                if s is not None and ("end" in msg or "error" in msg):
                    self._receiving.pop(sid, None)
            if s is not None:
                if "item" in msg:
                    s._put(msg["item"])
                elif "error" in msg:
                    s._end(error(str(msg["error"]), str(msg.get("message") or "")))
                elif "end" in msg:
                    s._end(None)
            elif inc is not None:
                if "item" in msg:
                    inc._up_put(msg["item"])
                else:
                    inc._up_end()
        elif "cancel" in msg:
            sid = msg["cancel"]
            with self._tables:
                inc = self._serving.get(sid)
                s = self._receiving.pop(sid, None)
            if inc is not None:
                inc._cancel()
            if s is not None:
                s._end(None)
        elif "event" in msg:
            self._events.put((str(msg["event"]), msg.get("args") if isinstance(msg.get("args"), dict) else {}))

    def _telling(self) -> None:
        while True:
            got = self._events.get()
            if got is None:
                return
            if self._on_event is not None:
                try:
                    self._on_event(*got)
                except Exception:  # noqa: BLE001 - an event's trouble is its own
                    traceback.print_exc(file=sys.stderr)

    # -- answering

    def _answer(self, inc: Incoming, args: dict) -> None:
        try:
            try:
                if inc.call.startswith("protocol."):
                    value = self._protocol(inc)
                elif self._serve is None:
                    raise NotFound(f"{inc.call}: {self.name} answers no calls")
                else:
                    value = self._serve(inc.call, args, inc)
            except LighthouseError as exc:
                return self._reply_error(inc, exc.kind, str(exc))
            except Exception as exc:  # noqa: BLE001 - a handler's bug is its call's failure, not the connection's
                traceback.print_exc(file=sys.stderr)
                return self._reply_error(inc, "error", f"{inc.call}: {type(exc).__name__}: {exc}")
            if isinstance(value, Streamed):
                return self._stream_out(inc, value)
            try:
                self._send({"reply": inc.id, "value": value}, inc.attachment)
            except Invalid as exc:
                self._reply_error(inc, "invalid", f"{inc.call}: its answer: {exc}")
        except LighthouseError:
            pass                                               # gone meanwhile: nobody to answer
        finally:
            with self._tables:
                if self._serving.get(inc.id) is inc:           # (not a later attachment's of the same id)
                    del self._serving[inc.id]

    def _reply_error(self, inc: Incoming, kind: str, message: str) -> None:
        try:
            self._send({"reply": inc.id, "error": kind, "message": message}, inc.attachment)
        except LighthouseError:
            pass

    def _stream_out(self, inc: Incoming, streamed: Streamed) -> None:
        inc.on_cancel = streamed.cancel
        if inc.cancelled.is_set() and streamed.cancel is not None:
            streamed.cancel()
        it = iter(streamed.items)
        at = inc.attachment
        try:
            if not self._send({"reply": inc.id, "stream": True}, at):
                return                                         # (attached again meanwhile: nobody to answer)
            for item in it:
                if inc.cancelled.is_set() or self.closed.is_set():
                    return
                if not self._send({"stream": inc.id, "item": item}, at):
                    return
            if not inc.cancelled.is_set():
                self._send({"stream": inc.id, "end": True}, at)
        except LighthouseError as exc:
            if not inc.cancelled.is_set() and not self.closed.is_set():
                try:
                    self._send({"stream": inc.id, "error": exc.kind, "message": str(exc)}, at)
                except LighthouseError:
                    pass
        except Exception as exc:  # noqa: BLE001 - a producer's bug ends its stream, not the connection
            traceback.print_exc(file=sys.stderr)
            try:
                self._send({"stream": inc.id, "error": "error", "message": f"{inc.call}: {type(exc).__name__}: {exc}"},
                           at)
            except LighthouseError:
                pass
        finally:
            close = getattr(it, "close", None)
            if close is not None:
                try:
                    close()
                except Exception:  # noqa: BLE001
                    pass

    def _protocol(self, inc: Incoming) -> Any:
        """The connection's own calls (module doc)."""
        if inc.call == "protocol.echo":
            return Streamed(inc.upstream())
        raise NotFound(f"{inc.call}: not a call of the protocol's")

    # -- the end

    def _lost(self, why: str) -> None:
        with self._tables:
            if self.closed.is_set():
                return
            self.why = why
            self.closed.set()
            waiting, self._waiting = self._waiting, {}
            receiving, self._receiving = self._receiving, {}
            serving = list(self._serving.values())
            awaiting, self._awaiting = self._awaiting, None
        if awaiting is not None:
            awaiting.set()                                 # (a reattach waiting: it is over)
        gone = Gone(f"{self.name}: {why}")
        for w in waiting.values():
            w.error = gone
            w.done.set()
        for s in receiving.values():
            s._end(gone)
        for inc in serving:
            inc._cancel()
        self._events.put(None)
        with self._writing:
            _close(self._out)
        if self._reader is None:                           # never read: nothing else holds its input
            _close(self._in)
        if self._on_close is not None:
            try:
                self._on_close(why)
            except Exception:  # noqa: BLE001
                traceback.print_exc(file=sys.stderr)


__all__ = ["VERSION", "APP", "LIGHTHOUSE", "Connection", "Stream", "Streamed", "Incoming", "pack", "unpack", "encode",
           "read_message", "refusal"]
