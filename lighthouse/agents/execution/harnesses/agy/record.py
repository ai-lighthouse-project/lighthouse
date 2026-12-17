"""Agy's record (DESIGN.md, "Step 20c": its plugin's `record` part): its own files of a session: its record followed,
its hooks' reports, renaming, saving. Moved from its facts.py."""

import os
import re
import sqlite3
import zlib
from typing import Dict, List, Optional, Tuple
from urllib.parse import quote
from ..base import (Action, AnswerError, Box, Call, CallKind, Fact, Facts, Follower, Harness, Kind, Part, RenameError,
                   Shape, ToolCall, ToolResult, ask_arg, menu_of, other_view, output_of, picked, rule, typed_in)
from ..base import RecordBase
from .files import data_dir  # noqa: F401


#: Its steps' types and statuses, as its protobuf enums number them (CortexStepType, CortexStepStatus).
STEP_ERROR = 17                                  # ERROR_MESSAGE


STATUS_CANCELED, STATUS_INTERRUPTED = 6, 12


STOPPED = frozenset({STATUS_CANCELED, STATUS_INTERRUPTED})   # the user stopped it (Esc): the turn ends there


STILL = frozenset({0, 1, 2, 8, 9, 11})           # unspecified, pending, running, generating, waiting, queued


def _varint(b: bytes, i: int) -> Tuple[int, int]:
    n = shift = 0
    while True:
        x = b[i]
        n |= (x & 0x7f) << shift
        i += 1
        shift += 7
        if not x & 0x80:
            return n, i


def fields(blob) -> Dict[int, list]:
    """A protobuf message's fields: {number: [value, ...]}, a varint an int, a length-delimited one its bytes."""
    out: Dict[int, list] = {}
    b, i = bytes(blob or b""), 0
    try:
        while i < len(b):
            key, i = _varint(b, i)
            wire = key & 7
            if wire == 0:
                value, i = _varint(b, i)
            elif wire == 2:
                n, i = _varint(b, i)
                value, i = b[i:i + n], i + n
            elif wire in (1, 5):
                n = 8 if wire == 1 else 4
                value, i = b[i:i + n], i + n
            else:
                break
            out.setdefault(key >> 3, []).append(value)
    except IndexError:
        pass
    return out


def field(blob, *path):
    """The first value at `path` (field numbers, each into the message before), None where there is none."""
    value = blob
    for n in path:
        got = fields(value).get(n) if isinstance(value, (bytes, bytearray)) else None
        if not got:
            return None
        value = got[0]
    return value


def step_at(payload, which: int = 1) -> Optional[float]:
    """When a step was made, as its payload says (its metadata's `created_at`), or another of its metadata's times
    (`which`: COMPLETED_AT)."""
    secs, nanos = field(payload, 5, which, 1), field(payload, 5, which, 2)
    return secs + (nanos or 0) / 1e9 if isinstance(secs, int) else None


COMPLETED_AT = 8        # a step's metadata's (CortexStepMetadata's) `completed_at`: when it settled, stopped or done


def error_of(payload) -> Tuple[Optional[str], Optional[int]]:
    """(why, the HTTP status) of an ERROR_MESSAGE step, as its payload says."""
    text = field(payload, 24, 3, 2) or field(payload, 24, 3, 1)
    status = field(payload, 24, 3, 7)
    why = text.decode("utf-8", "replace").split(", Details:")[0].strip() if isinstance(text, bytes) else None
    return why or None, status if isinstance(status, int) else None


TITLE = re.compile(r'^title:\s*"((?:[^"\\]|\\.)*)"', re.M)


def _written(path: str) -> Optional[float]:
    """When the file at `path` was last written, None when it is not there."""
    try:
        return os.stat(path).st_mtime
    except OSError:
        return None


def annotations_path(record: str) -> str:
    """The file agy keeps a conversation's name in, beside its record: annotations/<id>.pbtxt."""
    base = os.path.dirname(os.path.dirname(record))
    return os.path.join(base, "annotations", os.path.basename(record)[:-len(".db")] + ".pbtxt")


def title_in(path: str) -> Optional[str]:
    """The conversation's name in its annotations file, None when it has none."""
    try:
        with open(path, encoding="utf-8") as fh:
            m = TITLE.search(fh.read())
    except OSError:
        return None
    if m is None:
        return None
    return re.sub(r"\\(.)", r"\1", m.group(1)).strip() or None


class Record(Follower):
    """agy's record of a conversation (module doc), read whole each time it changes: an ERROR_MESSAGE step a turn
    stopped on an error (`turn_stopped`), a step the user stopped (canceled or interrupted); and its name (`name`), from its annotations file. The
    offset is the first step not settled yet (its status may still change)."""
    database = True

    def __init__(self, path: str):
        self.path = path
        self.names = annotations_path(path)
        self.told: set = set()                       # the keys of the facts given: a step re-read gives none again

    def stamp(self, path: str) -> Optional[Tuple[int, int, int]]:
        """Its database, its write-ahead log (where agy's writes go first) and its annotations file, as one."""
        try:
            main = os.stat(path)
        except OSError:
            return None
        size, mtime = main.st_size, main.st_mtime_ns
        for other in (path + "-wal", self.names):
            try:
                st = os.stat(other)
            except OSError:
                continue
            size, mtime = size + st.st_size, max(mtime, st.st_mtime_ns)
        return main.st_ino, size, mtime

    def anew(self, now, seen, offset: int) -> bool:
        return now[0] != seen[0]

    def read_on(self, path: str, offset: int) -> Tuple[List[Fact], int]:
        facts: List[Fact] = []
        try:
            conn = sqlite3.connect(f"file:{quote(path)}?mode=ro", uri=True, timeout=1.0)
            try:
                rows = conn.execute("SELECT idx, step_type, status, step_payload FROM steps WHERE idx >= ? "
                                    "ORDER BY idx", (offset,)).fetchall()
            finally:
                conn.close()
        except sqlite3.Error:
            rows = []
        settled = True
        for idx, kind, status, payload in rows:
            if kind == STEP_ERROR:
                why, code = error_of(payload)
                facts.append(Fact(Facts.TURN_STOPPED, f"step{idx}", step_at(payload) or _written(path),
                                  {"how": "error", "error": why, "status": code, "turn": None}))
            elif status in STOPPED:                 # when it was stopped: not made, which may be before the call
                at = step_at(payload, COMPLETED_AT) or step_at(payload) or _written(path)   # whose answer it is of
                facts.append(Fact(Facts.TURN_STOPPED, f"step{idx}.interrupted", at,
                                  {"how": "interrupted", "error": None, "status": None, "turn": None}))
            if settled and status not in STILL:
                offset = idx + 1
            else:
                settled = False
        title = title_in(self.names)
        if title is not None:
            facts.append(Fact(Facts.NAMED, f"title.{zlib.crc32(title.encode()):08x}", _written(self.names),
                              {"text": title, "by": "antigravity"}))
        new = [f for f in facts if f.key not in self.told]
        self.told.update(f.key for f in new)
        return new, offset


class AgyRecord(RecordBase):
    """Agy's record part (its harness class's members of it)."""

    def rename(self, session: str, name: str, record: Optional[str] = None, env: Optional[Dict[str, str]] = None,
               cwd: Optional[str] = None) -> str:
        """The name written where agy keeps it (`annotations/<id>.pbtxt`, `title:"..."`), its other lines kept."""
        base = data_dir(env)
        if not os.path.exists(os.path.join(base, "conversations", f"{session}.db")):
            raise RenameError("agy has no such conversation")
        name = " ".join(str(name or "").split())
        if not name:
            raise RenameError("no name given")
        path = os.path.join(base, "annotations", f"{session}.pbtxt")
        try:
            with open(path, encoding="utf-8") as fh:
                kept = [line for line in fh.read().splitlines() if not TITLE.match(line)]
        except OSError:
            kept = []
        escaped = name.replace("\\", "\\\\").replace('"', '\\"')
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path + ".tmp", "w", encoding="utf-8") as fh:
                fh.write("\n".join([f'title:"{escaped}"', *kept]) + "\n")
            os.replace(path + ".tmp", path)
        except OSError as exc:
            raise RenameError(f"could not write agy's name for it: {exc}") from exc
        return "named in agy's annotations"
    # ---- its record of a conversation

    def record_path(self, session: str, cwd: Optional[str] = None, config: Optional[str] = None) -> Optional[str]:
        path = os.path.join(config or data_dir(), "conversations", f"{session}.db")
        return path if os.path.exists(path) else None

    def follower(self, path: str) -> Follower:
        return Record(path)
