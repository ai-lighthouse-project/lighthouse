"""A read-side index of program record rows and native tool slots. It holds no command or result bodies."""
import json
import os
import sqlite3
import threading
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Set, Tuple

from lighthouse.agents import log as agent_log
from lighthouse.agents.execution import harnesses
from lighthouse.agents.knowledge.history import programs
from lighthouse.agents.model import event_types as T
from lighthouse.core.db import changes
from lighthouse.core.log import query, schema

Slot = Tuple[str, str]
Hint = Tuple[str, str, Optional[str], Optional[str]]
Record = Tuple[str, int, Optional[int]]
Call = Tuple[int, bool, Optional[str]]

# One channel can contain records from several harnesses after a switch.
_NATIVE_READERS = {name: h for name, h in harnesses.HARNESSES.items() if h.indexes_native_tools}


@dataclass
class Index:
    top: int
    records: Dict[str, List[Record]]
    owners: Dict[Slot, Set[str]]
    hints: Dict[str, Set[Hint]]
    calls: Dict[Slot, List[Call]]
    outputs: Dict[Slot, List[Tuple[int, bool]]]

    def extended(self, delta: "Index") -> "Index":
        # The prior snapshot can still be in use. Replace only entries that gained a row.
        return Index(delta.top,
                     {**self.records, **{k: self.records.get(k, []) + v for k, v in delta.records.items()}},
                     {**self.owners, **{k: self.owners.get(k, set()) | v for k, v in delta.owners.items()}},
                     {**self.hints, **{k: self.hints.get(k, set()) | v for k, v in delta.hints.items()}},
                     {**self.calls, **{k: self.calls.get(k, []) + v for k, v in delta.calls.items()}},
                     {**self.outputs, **{k: self.outputs.get(k, []) + v for k, v in delta.outputs.items()}})

    def program(self, typ: str, row: int, p: Dict[str, Any]) -> None:
        run = p.get("run")
        if not isinstance(run, str):
            return
        self.records.setdefault(run, []).append((typ, row, p.get("n")))
        hint = agent_log.obj(p.get("native_call"))
        h, cid, item = hint.get("harness"), hint.get("call_id"), hint.get("item_id")
        if typ in (T.EXEC_STARTED, T.EXEC_ENDED) and isinstance(h, str) and h in _NATIVE_READERS \
                and isinstance(cid, str) and cid:
            thread = hint.get("thread_id")
            self.hints.setdefault(run, set()).add((h, cid, item if isinstance(item, str) else None,
                                                   thread if isinstance(thread, str) else None))
            self.owners.setdefault((h, cid), set()).add(run)

    def slot(self, typ: str, row: int, p: Dict[str, Any]) -> None:
        call = typ == T.TOOL_CALL
        for name, reader in _NATIVE_READERS.items():
            for native in reader.native_tool_slots(p, call):
                slot = (name, native.call_id)
                if call:
                    direct = native.direct and programs.is_program(native.name)
                    self.calls.setdefault(slot, []).append((row, direct, native.item_id))
                else:
                    self.outputs.setdefault(slot, []).append((row, native.direct))


_LOCK = threading.Lock()
_RECENT: "OrderedDict[Tuple[Any, ...], Index]" = OrderedDict()


def forget(path: Optional[str] = None) -> None:
    with _LOCK:
        for key in [k for k in _RECENT if path is None or k[0] == path]:
            del _RECENT[key]


def read(conn: sqlite3.Connection, channel: str) -> Index:
    top = query.high_water(conn)
    db = schema.where(conn)
    path = next((r[2] for r in conn.execute("PRAGMA database_list") if r[1] == db), "")
    pos = changes.held(conn) or {}
    key = None
    if path and not conn.total_changes:
        st = os.stat(path)
        key = (path, st.st_dev, st.st_ino, channel, pos.get("scope"), json.dumps(pos.get("channels")))
    with _LOCK:
        old = _RECENT.get(key) if key else None
    if old and old.top == top:
        return old
    if old is None or old.top > top:
        old = Index(0, {}, {}, {}, {}, {})
    delta = Index(top, {}, {}, {}, {}, {})
    by_type = agent_log.type_index(conn)

    def events(kinds: Tuple[str, ...], after: int) -> sqlite3.Cursor:
        args = ", ".join("?" for _ in kinds)
        return conn.execute(
            f"SELECT t.name, e.row_id, e.payload_json FROM event_types t JOIN events e{by_type} USING(event_type_id) "
            f"WHERE ifnull(e.p_channel, '') = ? AND t.name IN ({args}) AND e.row_id > ? AND e.row_id <= ? "
            f"ORDER BY e.row_id", (channel, *kinds, after, top))

    for typ, row, raw in events(tuple(T.EXEC_RECORDS), old.top):
        delta.program(typ, row, agent_log.parsed(raw) or {})
    if old.owners or delta.owners:
        # Old-format conversations need no native slot index. Build it on the first tagged import.
        for typ, row, raw in events((T.TOOL_CALL, T.TOOL_OUTPUT), old.top if old.owners else 0):
            delta.slot(typ, row, agent_log.parsed(raw) or {})
    value = old.extended(delta) if delta.records or delta.calls or delta.outputs else Index(
        top, old.records, old.owners, old.hints, old.calls, old.outputs)
    if key:
        with _LOCK:
            _RECENT[key] = value
            _RECENT.move_to_end(key)
            while len(_RECENT) > 8:
                _RECENT.popitem(last=False)
    return value
