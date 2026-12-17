"""Frames: a stream of items over one HTTP body, each a head (JSON) and data (bytes, or none) -- what a request answered
with Response.stream sends its panel (protocol 1.2), and the panel kit's `lighthouse.stream` reads. Written here once for
Lighthouse's side: the platform frames each item an app's process streams it (as {head, data}, its bytes raw over the
protocol), and a test reads them back with `Reader`. The panel kit reads them in JavaScript.

    frame := head length (4 bytes) | data length (4 bytes; 0xFFFFFFFF: no data) | head | data

Lengths are unsigned, big-endian; the head is UTF-8 JSON (an object). The body's Content-Type is definition.FRAMES.

    encode(head, data)      one frame's bytes
    item(x)                 what an app's stream yields, as (head, data): a (head, data) pair, or a head alone
    Reader                  frames back from the body's bytes as they come: feed(chunk) -> [(head, data), ...]

Standard library only."""

import json
import struct
from typing import Any, List, Optional, Tuple

from .definition import FRAMES

NO_DATA = 0xFFFFFFFF
_LENGTHS = struct.Struct(">II")
MAX_HEAD = 16 * 1024 * 1024         # a head longer than this is not a frame: the body is something else


def encode(head: Any, data: Optional[bytes] = None) -> bytes:
    """One frame: `head` (a JSON object) and `data` (bytes, or None). TypeError: a head that is not a JSON object."""
    if not isinstance(head, dict):
        raise TypeError(f"a frame's head is a JSON object, not {type(head).__name__}")
    raw = json.dumps(head, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    if data is None:
        return _LENGTHS.pack(len(raw), NO_DATA) + raw
    data = bytes(data)
    return _LENGTHS.pack(len(raw), len(data)) + raw + data


def item(x: Any) -> Tuple[dict, Optional[bytes]]:
    """What an app's Response.stream yields, as (head, data): a pair (head, data), a dict {head, data} (as it crosses
    the protocol), or a head alone (a dict with no `head` key)."""
    if isinstance(x, tuple) and len(x) == 2:
        head, data = x
    elif isinstance(x, dict) and set(x) <= {"head", "data"} and "head" in x:
        head, data = x["head"], x.get("data")
    else:
        head, data = x, None
    if not isinstance(head, dict):
        raise TypeError(f"a frame's head is a JSON object, not {type(head).__name__}")
    if data is not None and not isinstance(data, (bytes, bytearray, memoryview)):
        raise TypeError(f"a frame's data is bytes or None, not {type(data).__name__}")
    return head, (bytes(data) if data is not None else None)


class Reader:
    """Frames read back from a body as its bytes come (`feed`); ValueError when they are not frames."""

    def __init__(self) -> None:
        self._buf = bytearray()

    def feed(self, chunk: bytes) -> List[Tuple[dict, Optional[bytes]]]:
        self._buf.extend(chunk)
        out = []
        while len(self._buf) >= _LENGTHS.size:
            hn, dn = _LENGTHS.unpack_from(self._buf)
            if hn > MAX_HEAD:
                raise ValueError("not frames: a head too long")
            size = _LENGTHS.size + hn + (0 if dn == NO_DATA else dn)
            if len(self._buf) < size:
                break
            head = json.loads(bytes(self._buf[_LENGTHS.size:_LENGTHS.size + hn]).decode("utf-8"))
            data = None if dn == NO_DATA else bytes(self._buf[_LENGTHS.size + hn:size])
            del self._buf[:size]
            out.append((head, data))
        return out

    @property
    def rest(self) -> int:
        """Bytes read and not yet a whole frame (at the body's end: 0, or it was cut off)."""
        return len(self._buf)


def decode(body: bytes) -> List[Tuple[dict, Optional[bytes]]]:
    """Every frame of a whole body. ValueError: not frames, or cut off."""
    r = Reader()
    got = r.feed(body)
    if r.rest:
        raise ValueError("frames cut off")
    return got


__all__ = ["FRAMES", "NO_DATA", "encode", "item", "Reader", "decode"]
