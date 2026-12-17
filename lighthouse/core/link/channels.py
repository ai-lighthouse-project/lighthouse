"""Channels over one pipe (DESIGN.md, "Step 23", 5): the link's frames, and the loop both of its ends run. Standard
library alone: sent to another machine as it is, and run there by Python 3.9 or newer.

FRAMES. Both ways, each message is a header line of JSON -- an object -- then the raw bytes its "bytes" says:

    {"open": n, "to": "supervisor" | {"port": p} | {"path": s}}
                                  a channel opened (the near end's): the far end connects it to what `to` names on its
                                  machine -- its supervisor's socket, 127.0.0.1:<p>, the Unix socket at <s>
    {"data": n, "bytes": k} + k bytes
                                  what one end of channel n read from its connection, for the other to write to its own
    {"ack": n, "count": k}        k more bytes of channel n written on: its sender may send k more. Each end sends at
                                  most WINDOW bytes of a channel not acknowledged, so no end holds more than that of one
                                  channel, and a channel whose connection does not read stalls nothing but itself
    {"close": n, "error"?: "..."} channel n ended at that end -- its connection closed, or never made (`error`: why);
                                  the other closes its own once what it was sent is written. No half-close: either end's
                                  close ends the channel both ways
    {"ping": t} / {"pong": t}     either end's, every PING seconds: an end that hears nothing for DEAD seconds takes
                                  the pipe for gone
    {"hello": {...}}              the far end's first, before any other (attach.py): read by the near end's start, not
                                  by the loop

A channel's number is its opener's: the near end's odd, the far end's even (none opens any yet). A header not known, or
a field, is passed over: what is added later is not refused by an end of before.

    frame(header, data)           a message's bytes
    Frames                        a byte stream's messages as they come (`feed`, `take`)
    Mux(rfd, wfd, opener, ...)    the loop over a pipe (its two descriptors, or one socket's twice): `run` it (on a
                                  thread of its own: `start`); `channel(sock, to, first)` opens a channel for a
                                  connection (any thread's); `stop(why)`; `ended` (an Event) and `why` once it has ended
"""

import errno
import json
import os
import selectors
import socket
import threading
import time

WINDOW = 1024 * 1024            # a channel's bytes one way not acknowledged, at most
CHUNK = 64 * 1024               # the most one data frame carries
PING = 10.0                     # how often each end pings
DEAD = 35.0                     # nothing heard for this long: the pipe is gone
MAX_HEADER = 1 << 20            # the longest header line


class Broken(Exception):
    """The pipe carries no frames: what came is not one."""


def frame(header, data=b""):
    if data:
        header = dict(header, bytes=len(data))
    return json.dumps(header, separators=(",", ":")).encode() + b"\n" + bytes(data)


class Frames:
    """A byte stream's messages, as its bytes come: `feed` them, `take` every message whole so far."""

    def __init__(self):
        self.buf = bytearray()
        self.need = None                # a header read, its bytes still coming: (header, k)

    def feed(self, data):
        self.buf += data

    def take(self):
        """[(header, bytes)] of every message whole in what was fed. Broken: what came is no frame."""
        out = []
        while True:
            if self.need is not None:
                header, k = self.need
                if len(self.buf) < k:
                    return out
                data = bytes(self.buf[:k])
                del self.buf[:k]
                self.need = None
                out.append((header, data))
                continue
            at = self.buf.find(b"\n")
            if at < 0:
                if len(self.buf) > MAX_HEADER:
                    raise Broken("a header longer than any")
                return out
            line = bytes(self.buf[:at])
            del self.buf[:at + 1]
            try:
                header = json.loads(line)
            except ValueError:
                raise Broken(f"not a header: {line[:80]!r}") from None
            if not isinstance(header, dict):
                raise Broken(f"not a header: {line[:80]!r}")
            k = header.get("bytes") or 0
            if not isinstance(k, int) or k < 0:
                raise Broken(f"a header's bytes: {k!r}")
            if k:
                self.need = (header, k)
            else:
                out.append((header, b""))


class Channel:
    """One connection carried over the pipe: its socket, what the other end sent for it not written yet, and how much
    more this end may send."""

    __slots__ = ("n", "sock", "outbuf", "credit", "unacked", "eof", "closing", "connecting", "heard", "refusal")

    def __init__(self, n, sock, connecting=False, refusal=None):
        self.n, self.sock = n, sock
        self.outbuf = bytearray()
        self.credit = WINDOW            # bytes this end may still send before an ack
        self.unacked = 0                # bytes written to its socket, not acknowledged to the other end yet
        self.eof = False                # its connection closed (its close sent): forgotten once its outbuf is written
        self.closing = False            # the other end closed it: forgotten once its outbuf is written
        self.connecting = connecting    # its connection not made yet (the far end's non-blocking connect)
        self.heard = False              # anything came for it
        self.refusal = refusal          # error -> the bytes its connection is told before it is closed, where the
        #                                 other end could not connect it (nothing came for it)


def connect(to, supervisor=None, *, source=None):
    """A socket connecting (non-blocking) to what `to` names on this machine -> (socket, still connecting).
    `supervisor`: the supervisor's socket's path (a callable giving it). OSError where it cannot be."""
    if to == "supervisor":
        if supervisor is None:
            raise OSError(errno.ENOENT, "no supervisor here")
        family, where = socket.AF_UNIX, supervisor() if callable(supervisor) else supervisor
    elif isinstance(to, dict) and isinstance(to.get("port"), int) and 0 < to["port"] < 65536:
        family, where = socket.AF_INET, ("127.0.0.1", to["port"])
    elif isinstance(to, dict) and isinstance(to.get("path"), str) and to["path"]:
        family, where = socket.AF_UNIX, to["path"]
    else:
        raise OSError(errno.EINVAL, f"nothing to connect to: {to!r}")
    sock = socket.socket(family, socket.SOCK_STREAM)
    sock.setblocking(False)
    try:
        if source is not None:
            sock.bind(source)
        err = sock.connect_ex(where)
    except OSError:
        sock.close()
        raise
    if err == 0:
        return sock, False
    if err in (errno.EINPROGRESS, errno.EALREADY) or (family == socket.AF_INET and err == errno.EWOULDBLOCK):
        return sock, True
    sock.close()
    raise OSError(err, f"{os.strerror(err)}: {where}")


class Mux:
    """The loop over one pipe, carrying channels both ways (module doc). `opener(to)` -> (socket, connecting): how
    this end connects a channel the other opens (the far end's; None: it opens none). `leftover`: bytes read from the
    pipe before the loop (its start's). `on_end(why)`: told once it has ended, from its thread."""

    def __init__(self, rfd, wfd, opener=None, leftover=b"", ping=PING, dead=DEAD, first=1, on_end=None,
                 name="link"):
        self.rfd, self.wfd = rfd, wfd
        self.opener, self.on_end, self.name = opener, on_end, name
        self.ping, self.dead = ping, dead
        self.frames = Frames()
        self.frames.feed(leftover)
        self.out = bytearray()          # for the pipe, not written yet
        self.channels = {}
        self.next = first               # the number the next channel this end opens takes (then 2 more)
        self.sel = selectors.DefaultSelector()
        self.wake_r, self.wake_w = socket.socketpair()
        self.wake_r.setblocking(False)
        self.wake_w.setblocking(False)
        self.lock = threading.Lock()
        self.queue = []                 # channels asked for by other threads: (sock, to, first, refusal)
        self.stopping = None
        self.why = None
        self.ended = threading.Event()
        self.thread = None
        self.sent = self.received = 0   # the pipe's bytes, each way

    # -- from any thread

    def start(self):
        self.thread = threading.Thread(target=self.run, name=f"{self.name}-mux", daemon=True)
        self.thread.start()
        return self

    def channel(self, sock, to="supervisor", first=b"", refusal=None):
        """A channel opened for `sock` (a connection taken): `to` what the other end connects it to, `first` sent on it
        before what `sock` sends. False where the loop has ended (`sock` closed)."""
        with self.lock:
            if self.ended.is_set() or self.stopping is not None:
                sock.close()
                return False
            self.queue.append((sock, to, first, refusal))
        self._wake()
        return True

    def stop(self, why="stopped"):
        with self.lock:
            if self.stopping is None:
                self.stopping = why
        self._wake()

    def _wake(self):
        try:
            self.wake_w.send(b"x")
        except OSError:
            pass

    # -- the loop

    def run(self):
        try:
            for fd in {self.rfd, self.wfd}:
                os.set_blocking(fd, False)
            self.sel.register(self.wake_r, selectors.EVENT_READ, ("wake", None))
            self._pipe_interest()
            self.heard = self.pinged = time.monotonic()
            self._frames()
            while self.why is None:
                timeout = max(0.0, min(self.pinged + self.ping, self.heard + self.dead) - time.monotonic())
                for key, mask in self.sel.select(min(timeout, 1.0)):
                    kind, what = key.data
                    if kind == "pipe":
                        if mask & selectors.EVENT_READ:
                            self._read_pipe()
                        if mask & selectors.EVENT_WRITE and self.why is None:
                            self._flush_pipe()
                    elif kind == "wake":
                        self._woken()
                    elif kind == "chan" and what.n in self.channels and self.channels[what.n] is what:
                        if mask & selectors.EVENT_WRITE:
                            self._writable(what)
                        if mask & selectors.EVENT_READ and what.n in self.channels:
                            self._read_chan(what)
                    if self.why is not None:
                        break
                self._timers()
        except Broken as exc:
            self.why = self.why or f"the other end sent what is not a frame: {exc}"
        except Exception as exc:  # noqa: BLE001 - the loop's end, said
            self.why = self.why or f"{type(exc).__name__}: {exc}"
        finally:
            self._end()

    def _end(self):
        for ch in list(self.channels.values()):
            self._forget(ch)
        with self.lock:
            queued, self.queue = self.queue, []
        for sock, *_ in queued:
            sock.close()
        for sock in (self.wake_r, self.wake_w):
            sock.close()
        try:
            self.sel.close()
        except OSError:
            pass
        self.ended.set()
        if self.on_end is not None:
            try:
                self.on_end(self.why)
            except Exception:  # noqa: BLE001 - a callback's own trouble
                pass

    def _timers(self):
        now = time.monotonic()
        if self.stopping is not None and self.why is None:
            self.why = self.stopping
        if self.why is None and now - self.heard > self.dead:
            self.why = f"nothing heard from the other end in {self.dead:g} s"
        if self.why is None and now - self.pinged >= self.ping:
            self.pinged = now
            self._send({"ping": round(time.time(), 3)})

    def _woken(self):
        try:
            while self.wake_r.recv(4096):
                pass
        except (BlockingIOError, InterruptedError):
            pass
        with self.lock:
            queued, self.queue = self.queue, []
            if self.stopping is not None and self.why is None:
                self.why = self.stopping
        for sock, to, first, refusal in queued:
            if self.why is not None:
                sock.close()
                continue
            n, self.next = self.next, self.next + 2
            sock.setblocking(False)
            ch = Channel(n, sock, refusal=refusal)
            self.channels[n] = ch
            self._send({"open": n, "to": to})
            if first:
                for at in range(0, len(first), CHUNK):
                    self._send({"data": n}, first[at:at + CHUNK])
                ch.credit -= len(first)
            self._interest(ch)

    # -- the pipe

    def _pipe_interest(self):
        want_w = selectors.EVENT_WRITE if self.out else 0
        if self.rfd == self.wfd:
            self._watch(self.rfd, selectors.EVENT_READ | want_w, ("pipe", None))
        else:
            self._watch(self.rfd, selectors.EVENT_READ, ("pipe", None))
            self._watch(self.wfd, want_w, ("pipe", None))

    def _watch(self, fileobj, events, data):
        try:
            known = fileobj in self.sel.get_map()
        except (KeyError, ValueError):
            return
        if events and known:
            self.sel.modify(fileobj, events, data)
        elif events:
            self.sel.register(fileobj, events, data)
        elif known:
            self.sel.unregister(fileobj)

    def _read_pipe(self):
        try:
            data = os.read(self.rfd, 256 * 1024)
        except (BlockingIOError, InterruptedError):
            return
        except OSError as exc:
            self.why = f"the pipe: {exc}"
            return
        if not data:
            self.why = "the pipe closed"
            return
        self.received += len(data)
        self.heard = time.monotonic()
        self.frames.feed(data)
        self._frames()

    def _send(self, header, data=b""):
        if self.why is not None:
            return
        self.out += frame(header, data)
        self._flush_pipe()

    def _flush_pipe(self):
        while self.out:
            try:
                n = os.write(self.wfd, self.out)
            except (BlockingIOError, InterruptedError):
                break
            except OSError as exc:
                self.why = f"the pipe: {exc}"
                return
            self.sent += n
            del self.out[:n]
        self._pipe_interest()

    def _frames(self):
        for header, data in self.frames.take():
            if self.why is not None:
                return
            if "data" in header:
                ch = self.channels.get(header["data"])
                if ch is not None and not ch.eof:
                    ch.heard = True
                    ch.outbuf += data
                    self._write_chan(ch)
            elif "ack" in header:
                ch = self.channels.get(header["ack"])
                if ch is not None:
                    was = ch.credit
                    ch.credit += int(header.get("count") or 0)
                    if was <= 0 < ch.credit:
                        self._interest(ch)
            elif "open" in header:
                self._opened(header["open"], header.get("to"))
            elif "close" in header:
                ch = self.channels.get(header["close"])
                if ch is not None:
                    ch.closing = True
                    if header.get("error") and not ch.heard and ch.refusal is not None:
                        try:
                            ch.outbuf += ch.refusal(str(header["error"]))
                        except Exception:  # noqa: BLE001 - a callback's own trouble
                            pass
                    if ch.outbuf and not ch.connecting:
                        self._write_chan(ch)
                    else:
                        self._forget(ch)
            elif "ping" in header:
                self._send({"pong": header["ping"]})

    # -- channels

    def _opened(self, n, to):
        if self.opener is None or not isinstance(n, int) or n in self.channels:
            self._send({"close": n, "error": "this end opens no channel"})
            return
        try:
            sock, connecting = self.opener(to)
        except OSError as exc:
            self._send({"close": n, "error": exc.strerror or str(exc)})
            return
        sock.setblocking(False)     # (whatever the opener gave: one blocking would stall the loop on its first full send)
        ch = Channel(n, sock, connecting=connecting)
        self.channels[n] = ch
        self._interest(ch)

    def _interest(self, ch):
        if ch.n not in self.channels:
            return
        read = not (ch.eof or ch.closing or ch.connecting) and ch.credit > 0
        events = (selectors.EVENT_READ if read else 0) | \
            (selectors.EVENT_WRITE if ch.outbuf or ch.connecting else 0)
        self._watch(ch.sock, events, ("chan", ch))

    def _writable(self, ch):
        if ch.connecting:
            err = ch.sock.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
            if err:
                self._send({"close": ch.n, "error": os.strerror(err)})
                self._forget(ch)
                return
            ch.connecting = False
            if ch.closing and not ch.outbuf:
                self._forget(ch)
                return
        self._write_chan(ch)

    def _read_chan(self, ch):
        try:
            data = ch.sock.recv(max(1, min(CHUNK, ch.credit)))
        except (BlockingIOError, InterruptedError):
            return
        except OSError:
            data = b""
        if not data:                                     # its connection closed: the other end told
            ch.eof = True
            self._send({"close": ch.n})
            if ch.outbuf and not ch.closing:
                self._interest(ch)
            else:
                self._forget(ch)
            return
        ch.credit -= len(data)
        self._send({"data": ch.n}, data)
        if ch.credit <= 0:
            self._interest(ch)

    def _write_chan(self, ch):
        if ch.connecting:
            self._interest(ch)
            return
        wrote = 0
        while ch.outbuf:
            try:
                n = ch.sock.send(ch.outbuf)
            except (BlockingIOError, InterruptedError):
                break
            except OSError:                              # its connection gone: the channel with it
                if not ch.eof and not ch.closing:
                    self._send({"close": ch.n})
                self._forget(ch)
                return
            del ch.outbuf[:n]
            wrote += n
        if (ch.eof or ch.closing) and not ch.outbuf:
            self._forget(ch)
            return
        ch.unacked += wrote
        if ch.unacked and (ch.unacked >= WINDOW // 4 or not ch.outbuf):
            self._send({"ack": ch.n, "count": ch.unacked})
            ch.unacked = 0
        self._interest(ch)

    def _forget(self, ch):
        if self.channels.get(ch.n) is ch:
            del self.channels[ch.n]
        try:
            self.sel.unregister(ch.sock)
        except (KeyError, ValueError, OSError):
            pass
        try:
            ch.sock.close()
        except OSError:
            pass
