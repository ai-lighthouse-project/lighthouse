"""The frames (the package's doc, "Frames"): a header line of JSON -- an object, at most HEADER_LIMIT bytes with its
newline -- then the `bytes` raw bytes it says (none where it says none). Whatever routes a frame reads its header
alone; the body is read whole as bytes and parsed, if at all, by whoever answers it. Standard library only.

    send(sock, header, body)   one frame written whole on a blocking socket: `bytes` set from the body; the header and
                               a large body handed to the kernel together (sendmsg), the body never copied
    Reader(sock)               frames read off a blocking socket: `read()` -> (header, body), or None at the end
                               of the connection between two frames
    read_async(reader)         the same off an asyncio StreamReader
    tune(sock)                 a socket's kernel buffers made BUFFER bytes each way: macOS gives a Unix socket 8 KiB,
                               and a 1.6 MB body there and back then took 2.7-3.3 ms where it takes 0.9-1.0 with these
    dumps(value), loads(body)  a JSON body made, and read (what is not JSON: ValueError)
    FrameError                 what was read is not a frame (no header, not an object, too long): the connection
                               cannot go on
    TooLarge                   a frame whose body is longer than the reader's limit: its body read and dropped, so the
                               connection goes on; `header` its header
"""

import asyncio
import json
import re
import socket
from typing import Any, Callable, Dict, List, Optional, Tuple, cast

PROTOCOL = 1                    # the frames' and the built-in ops' version: the hello's "protocol", the same both sides
HEADER_LIMIT = 1 << 16          # the longest header line
BODY_LIMIT = 1 << 30            # the longest body a reader takes, by default (a whole history, as JSON)
BUFFER = 1 << 20                # each socket's kernel buffers, each way
CHUNK = 1 << 18                 # what a read asks the kernel for, at most, while it looks for a header's end
SMALL = 1 << 16                 # a body this short goes out joined to its header (one copy, one call)

Header = Dict[str, Any]


class FrameError(ValueError):
    """Not a frame: the connection cannot go on."""


class TooLarge(FrameError):
    """A frame whose body is longer than the limit: its body read and dropped; the connection goes on."""

    def __init__(self, header: Header, limit: int):
        super().__init__(f"a body of {header.get('bytes')} bytes: the most taken is {limit}")
        self.header = header


def tune(sock: socket.socket) -> None:
    for option in (socket.SO_SNDBUF, socket.SO_RCVBUF):
        try:
            sock.setsockopt(socket.SOL_SOCKET, option, BUFFER)
        except OSError:
            pass                                        # (the system's cap: what it gives is what it is)


#: A body's JSON is ASCII, what is not written as its escape: measured on the agent layer's answers (pages of events,
#: the home's read, the listing), 40% quicker to write and to read than UTF-8 text -- the decoder's fast path.
_BODIES = json.JSONEncoder(ensure_ascii=True, separators=(",", ":"), allow_nan=False)
_READ = json.JSONDecoder()


def dumps(value: Any) -> bytes:
    """`value` as a body: compact JSON, ASCII (each other character its escape), no NaN. TypeError/ValueError for
    what JSON does not hold."""
    return _BODIES.encode(value).encode("utf-8")


def loads(body: bytes) -> Any:
    """A body's value: None for none. ValueError: not JSON (UnicodeDecodeError among them: not UTF-8)."""
    return _READ.decode(body.decode("utf-8")) if body else None


_PLAIN = re.compile(r"[A-Za-z0-9_.:/@+-]*")      # text a JSON string holds as it is (no quote, backslash, control)
_ENCODER = json.JSONEncoder(ensure_ascii=False, separators=(",", ":"))
_type_of = cast(Callable[[Any], Any], type)       # (a value's exact type, any)
_DECODER = json.JSONDecoder()


def _value(value: Any) -> Optional[str]:
    """A header's value as JSON, where it is one written without the encoder (most are): None for any other."""
    kind = _type_of(value)
    if kind is int:
        return str(value)
    if kind is str and _PLAIN.fullmatch(value):
        return f'"{value}"'
    if kind is bool:
        return "true" if value else "false"
    return None


def head(header: Header, body: bytes) -> bytes:
    """A frame's header line, `bytes` said where there is a body. Its plain values (an id, an op's name, a size, a
    flag, a plain key) written as they are; any other header by the JSON encoder -- the same line either way."""
    if len(header) == 1 and _type_of(header.get("id")) is int:          # (an answer's, the commonest: {"id": n})
        rid = header["id"]
        return (f'{{"id":{rid},"bytes":{len(body)}}}\n' if body else f'{{"id":{rid}}}\n').encode()
    parts: List[str] = []
    for key, value in header.items():
        if key == "bytes":
            continue
        made = _value(value) if _PLAIN.fullmatch(key) else None
        if made is None:
            parts = []
            break
        parts.append(f'"{key}":{made}')
    else:
        if body:
            parts.append(f'"bytes":{len(body)}')
        return ("{" + ",".join(parts) + "}\n").encode("utf-8")
    if body:
        header = dict(header, bytes=len(body))
    elif "bytes" in header:
        header = {k: v for k, v in header.items() if k != "bytes"}
    return _ENCODER.encode(header).encode("utf-8") + b"\n"


def send(sock: socket.socket, header: Header, body: bytes = b"") -> None:
    """One frame written whole (the caller holds the socket's write lock). OSError as the socket raises it."""
    line = head(header, body)
    if len(body) < SMALL:
        sock.sendall(line + body if body else line)
        return
    sent = sock.sendmsg([line, body])
    if sent < len(line):
        sock.sendall(line[sent:])
        sock.sendall(body)
    elif sent < len(line) + len(body):
        sock.sendall(memoryview(body)[sent - len(line):])


def _header(line: bytes) -> Header:
    try:
        header = _DECODER.decode(line.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise FrameError(f"a header that is not JSON: {exc}") from None
    if not isinstance(header, dict):
        raise FrameError("a header that is not an object")
    header = cast(Header, header)
    size = header.get("bytes", 0)
    if not isinstance(size, int) or isinstance(size, bool) or size < 0:
        raise FrameError(f"a header's bytes: {size!r}")
    return header


class Reader:
    """Frames off a blocking socket (module doc). Not thread-safe: one reader a socket."""

    def __init__(self, sock: socket.socket, body_limit: int = BODY_LIMIT, header_limit: int = HEADER_LIMIT):
        self.sock, self.body_limit, self.header_limit = sock, body_limit, header_limit
        self.buf = bytearray()

    def _fill(self) -> bool:
        chunk = self.sock.recv(CHUNK)
        if not chunk:
            return False
        self.buf += chunk
        return True

    def read(self) -> Optional[Tuple[Header, bytes]]:
        """The next frame; None: the connection ended between frames. EOFError: it ended within one; FrameError: what
        came is not one (TooLarge: one too long, its body dropped); OSError as the socket raises it."""
        if not self.buf:                            # (the commonest: one read holds the frame whole, nothing after)
            chunk = self.sock.recv(CHUNK)
            if not chunk:
                return None
            at = chunk.find(b"\n")
            if 0 <= at <= self.header_limit:
                header = _header(chunk[:at])
                size: int = header.get("bytes", 0)
                if at + 1 + size == len(chunk) and size <= self.body_limit:
                    return header, chunk[at + 1:]
            self.buf += chunk
        start = 0
        while True:
            at = self.buf.find(b"\n", start)
            if at >= 0:
                break
            if len(self.buf) > self.header_limit:
                raise FrameError(f"a header longer than {self.header_limit} bytes")
            start = len(self.buf)
            if not self._fill():
                if self.buf:
                    raise EOFError("the connection ended within a header")
                return None
        if at > self.header_limit:
            raise FrameError(f"a header longer than {self.header_limit} bytes")
        header = _header(bytes(self.buf[:at]))
        del self.buf[:at + 1]
        size: int = header.get("bytes", 0)
        if size > self.body_limit:
            self._skip(size)
            raise TooLarge(header, self.body_limit)
        if not size:
            return header, b""
        if len(self.buf) >= size:
            body = bytes(self.buf[:size])
            del self.buf[:size]
            return header, body
        body = bytearray(size)
        have = len(self.buf)
        body[:have] = self.buf
        self.buf.clear()
        view = memoryview(body)
        while have < size:
            got = self.sock.recv_into(view[have:], size - have)
            if not got:
                raise EOFError("the connection ended within a body")
            have += got
        return header, bytes(body)

    def _skip(self, size: int) -> None:
        dropped = min(size, len(self.buf))
        del self.buf[:dropped]
        while dropped < size:
            chunk = self.sock.recv(min(CHUNK, size - dropped))
            if not chunk:
                raise EOFError("the connection ended within a body")
            dropped += len(chunk)


async def read_async(reader: asyncio.StreamReader, body_limit: int = BODY_LIMIT,
                     header_limit: int = HEADER_LIMIT) -> Optional[Tuple[Header, bytes]]:
    """The next frame off an asyncio stream (as `Reader.read`)."""
    try:
        line = await reader.readuntil(b"\n")
    except asyncio.IncompleteReadError as exc:
        if exc.partial:
            raise EOFError("the connection ended within a header") from None
        return None
    except asyncio.LimitOverrunError:
        raise FrameError(f"a header longer than {header_limit} bytes") from None
    if len(line) > header_limit + 1:
        raise FrameError(f"a header longer than {header_limit} bytes")
    header = _header(line[:-1])
    size: int = header.get("bytes", 0)
    try:
        if size > body_limit:
            left = size
            while left:
                left -= len(await reader.readexactly(min(CHUNK, left)))
            raise TooLarge(header, body_limit)
        return header, (await reader.readexactly(size) if size else b"")
    except asyncio.IncompleteReadError:
        raise EOFError("the connection ended within a body") from None
