"""A context source's marks, one per source and conversation, in the context side's `_polls` (DESIGN.md "Steps 16-21",
3.6): when its answer for the conversation was last stored (`polled_at`: the time of that ask, which `since` is next),
and, for one given the conversation's texts, the raw part it was told of then -- the row where the part started
(`start_row`), the newest row it was told up to (`last_row`) and how many rows with text the part held up to it
(`kept`). The next ask tells it what came after `last_row` -- unless the part now starts elsewhere or holds another
number of rows up to `last_row` (a build, a compaction, a policy's own rebuild: what the newest read sent verbatim is not
what it was): then it is told the whole part again (`reset`).

    name(source, own)              a mark's name: "source:<app> <the conversation's properties, as JSON>"
    get(conn, name), keep(...)     read and keep one; a mark never goes back in time
    pollers_mark(conn, own)        when any poller last polled for the conversation (the mark a source's first ask
                                   starts from, so nothing is lost across the switch from pollers)
    Raw(conn, own)                 the conversation's raw part as the policy reads it (ag's store: own_raw_texts):
                                   its start, its rows' count up to a row, its texts after a row"""

import json
import sqlite3
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from lighthouse.agents.context.store import operations as store
from lighthouse.agents.model import event_types

SKIP = (event_types.ENVIRONMENT_UPDATE, event_types.CONTEXT_STREAM)
_COLUMNS = (("start_row", "INTEGER"), ("last_row", "INTEGER"), ("kept", "INTEGER"))
_READY: Set[str] = set()


def name(source: str, own: Dict[str, Any]) -> str:
    return f"source:{source} {_props(own)}"


def _props(own: Dict[str, Any]) -> str:
    return json.dumps(own, sort_keys=True, ensure_ascii=False, default=str)


def ready(conn: sqlite3.Connection) -> None:
    """`_polls` with the columns a source's mark has (added once a database: an older process writes its name and time
    alone, as before)."""
    path = next((r[2] for r in conn.execute("PRAGMA database_list") if r[1] == "main"), "")
    if path in _READY:
        return
    have = {r[1] for r in conn.execute("PRAGMA table_info(_polls)")}
    for col, kind in _COLUMNS:
        if col not in have:
            try:
                with conn:
                    conn.execute(f"ALTER TABLE _polls ADD COLUMN {col} {kind}")
            except sqlite3.OperationalError as exc:       # another process added it meanwhile
                if "duplicate column" not in str(exc):
                    raise
    _READY.add(path)


class Mark:
    __slots__ = ("at", "start", "last", "kept")

    def __init__(self, at: float, start: Optional[int], last: Optional[int], kept: Optional[int]):
        self.at, self.start, self.last, self.kept = at, start, last, kept


def get(conn: sqlite3.Connection, mark: str) -> Optional[Mark]:
    ready(conn)
    r = conn.execute("SELECT polled_at, start_row, last_row, kept FROM _polls WHERE name = ?", (mark,)).fetchone()
    return Mark(*r) if r else None


def keep(conn: sqlite3.Connection, mark: str, at: float, start: Optional[int], last: Optional[int],
         kept: Optional[int]) -> None:
    ready(conn)
    with conn:
        conn.execute("INSERT INTO _polls (name, polled_at, start_row, last_row, kept) VALUES (?, ?, ?, ?, ?) "
                     "ON CONFLICT (name) DO UPDATE SET polled_at = excluded.polled_at, start_row = excluded.start_row, "
                     "last_row = excluded.last_row, kept = excluded.kept WHERE excluded.polled_at >= _polls.polled_at",
                     (mark, at, start, last, kept))


def pollers_mark(conn: sqlite3.Connection, own: Dict[str, Any]) -> Optional[float]:
    """The newest time any poller was asked for this conversation (a poller following it kept its mark as
    "<its name> <the conversation's properties>": ag's manager's `own_mark`); None: never."""
    tail = " " + _props(own)
    r = conn.execute("SELECT max(polled_at) FROM _polls WHERE substr(name, -?) = ? AND name NOT LIKE 'source:%'",
                     (len(tail), tail)).fetchone()
    return r[0] if r and r[0] is not None else None


class Raw:
    """One conversation's raw part, as the policy reads it (module doc)."""

    def __init__(self, conn: sqlite3.Connection, own: Dict[str, Any]):
        self.conn, self.own = conn, own
        self.latest = store.latest_read(conn, own)
        self.after = (self.latest[1] or 0) if self.latest is not None else 0
        self.sent = sorted(store.raw_sent(conn, self.latest))
        self.start = self.sent[0] if self.sent else self._first()

    def _first(self) -> int:
        """Its first row when the newest read sent none verbatim (or before any read): the first of the rows after
        that read's that it sees (0: none yet)."""
        theirs = "".join(f"ifnull({store.property_column(k)}, '') IN (?, '') AND " for k in self.own)
        r = self.conn.execute(f"SELECT min(row_id) FROM events WHERE {theirs}text IS NOT NULL AND row_id > ?",
                              (*self.own.values(), self.after)).fetchone()
        return r[0] if r and r[0] is not None else 0

    def texts(self, skip: Sequence[str], after_row: int = 0, upto: Optional[int] = None) -> List[str]:
        return store.own_raw_texts(self.conn, self.own, skip, self.latest, after_row=after_row, upto=upto,
                                   sent=self.sent)

    def count(self, skip: Sequence[str], upto: int) -> int:
        """How many of its rows with text there are up to row `upto`, those of the types `skip` left out."""
        kinds = f"t.name NOT IN ({','.join('?' * len(skip))}) AND " if skip else ""
        sent = [r for r in self.sent if r <= upto]
        n = 0
        for i in range(0, len(sent), 500):
            chunk = sent[i:i + 500]
            n += self.conn.execute(f"SELECT count(*) FROM {store.EVENT_ROWS} WHERE {kinds}e.text IS NOT NULL AND "
                                   f"e.row_id IN ({','.join('?' * len(chunk))})", (*skip, *chunk)).fetchone()[0]
        if upto > self.after:
            theirs = "".join(f"ifnull(e.{store.property_column(k)}, '') IN (?, '') AND " for k in self.own)
            n += self.conn.execute(f"SELECT count(*) FROM {store.EVENT_ROWS} WHERE {theirs}{kinds}e.text IS NOT NULL AND "
                                   f"e.row_id > ? AND e.row_id <= ?",
                                   (*self.own.values(), *skip, self.after, upto)).fetchone()[0]
        return n


def told(conn: sqlite3.Connection, raw: Raw, mark: Optional[Mark], upto: int,
         outputs: Sequence[str] = ()) -> Tuple[List[str], bool, int]:
    """What a source given texts is told now, its mark `mark`: (texts, reset, kept) -- what is new after its mark's
    last row, up to `upto`, unless the raw part is not what it was told of (module doc): then all of it, `reset`. Left
    out, as the policy's raw texts leave them out: the context types (SKIP), and the source's own (`outputs`)."""
    skip = tuple(dict.fromkeys(SKIP + tuple(outputs)))
    if mark is not None and mark.last is not None and mark.start == raw.start and mark.kept is not None \
            and raw.count(skip, mark.last) == mark.kept:
        texts = raw.texts(skip, after_row=mark.last, upto=upto)
        return texts, False, mark.kept + len(texts)
    texts = raw.texts(skip, upto=upto)
    return texts, True, len(texts)
