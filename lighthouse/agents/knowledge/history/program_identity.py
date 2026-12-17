"""Chat's read of native tool slots and independently stored program runs, scoped to one event page."""
import sqlite3
from functools import cached_property
from typing import Any, Dict, List, Optional, Set, Tuple
from uuid import UUID

from lighthouse.agents import log as agent_log
from lighthouse.agents.knowledge.history import program_index, programs
from lighthouse.agents.model import event_types as T


def _uuid(value: str) -> bool:
    try:
        return str(UUID(value)) == value
    except (ValueError, AttributeError, TypeError):
        return False


class ProgramRows:
    """Index row numbers, not bodies. A direct call, its direct result, and exactly one run must agree."""
    def __init__(self, conn: sqlite3.Connection, channel: str):
        self.conn, self.channel = conn, channel
        self._first: Dict[str, Dict[Tuple[str, Optional[int]], int]] = {}
        self._details: Dict[str, Dict[str, Any]] = {}

    @cached_property
    def index(self) -> program_index.Index:
        return program_index.read(self.conn, self.channel)

    def match(self, slot: program_index.Slot) -> Optional[str]:
        runs = self.index.owners.get(slot, ())
        calls, outputs = self.index.calls.get(slot, ()), self.index.outputs.get(slot, ())
        if len(runs) != 1 or len(calls) != 1 or len(outputs) != 1:
            return None
        run = next(iter(runs))
        if not _uuid(run) or self.slot(run) != slot:
            return None
        hints = self.index.hints[run]
        items = {item for _, _, item, _ in hints if item}
        threads = {thread for _, _, _, thread in hints if thread}
        call, direct, item = calls[0]
        out, direct_out = outputs[0]
        if item:
            items.add(item)
        if direct and direct_out and call <= out and len(items) <= 1 and len(threads) <= 1:
            return run
        return None

    def slot(self, run: str) -> Optional[program_index.Slot]:
        slots = {(h, cid) for h, cid, _, _ in self.index.hints.get(run, ())}
        return next(iter(slots)) if len(slots) == 1 else None

    def first_rows(self, run: str) -> Dict[Tuple[str, Optional[int]], int]:
        """A replayed record takes no second place. Child n is relative to its run."""
        if run not in self._first:
            rows: Dict[Tuple[str, Optional[int]], int] = {}
            for typ, row, n in self.index.records[run]:
                if typ == T.EXEC_CALL and (type(n) is not int or n < 1):
                    continue
                rows.setdefault((typ, n if typ == T.EXEC_CALL else None), row)
            self._first[run] = rows
        return self._first[run]

    def details(self, run: str) -> Dict[str, Any]:
        """Each command once by (run,n); keep the first returned answer on an early-answer run."""
        if run in self._details:
            return self._details[run]
        first = self.first_rows(run)
        start = first.get((T.EXEC_STARTED, None))
        end = first.get((T.EXEC_ENDED, None))

        def value(row: Optional[int]) -> Dict[str, Any]:
            if row is None:
                return {}
            data = self.conn.execute("SELECT payload_json FROM events WHERE row_id = ?", (row,)).fetchone()
            return agent_log.parsed(data[0]) or {}

        children = [value(row) for (typ, _), row in sorted(first.items()) if typ == T.EXEC_CALL]
        if start:
            children = [p for p in children if p.get("chat")]
        detail = {"run": run, "calls": children, "ended": value(end), "started": value(start)}
        self._details[run] = detail
        return detail

    def affected(self, run: str, child: bool = False) -> Set[int]:
        first = self.first_rows(run)
        if child:
            # A late child changes its parent's projection. Other children keep their positions.
            rows = {first[key] for key in ((T.EXEC_STARTED, None), (T.EXEC_ENDED, None)) if key in first}
        else:
            rows = set(first.values())
        for h, cid, _, _ in self.index.hints.get(run, ()):
            slot = (h, cid)
            if not child:
                for owner in self.index.owners[slot]:
                    rows.update(self.first_rows(owner).values())
            rows.update(r for r, _, _ in self.index.calls.get(slot, ()))
            rows.update(r for r, _ in self.index.outputs.get(slot, ()))
        return rows

    def standalone(self, typ: str, row: int, p: Dict[str, Any]) -> List[Dict[str, Any]]:
        run = p.get("run")
        if not isinstance(run, str):
            return []
        slot = self.slot(run)
        if slot and self.match(slot) == run:
            return []
        first = self.first_rows(run)
        started = (T.EXEC_STARTED, None) in first
        if first.get((typ, p.get("n") if typ == T.EXEC_CALL else None)) != row:
            return []
        if typ == T.EXEC_CALL and not started:
            return []
        if typ == T.EXEC_ENDED and not started:
            # Older Claude producers recorded no start. The end anchors this independent run.
            detail = self.details(run)
            _, views, said = programs.split(detail)
            call: Dict[str, Any] = {"kind": "call", "id": run, "name": programs.EXEC, "input": {},
                                    "view": {}, "calls": views, "label": "Program"}
            messages = [{"kind": "text", "role": "assistant", "text": words, "message_type": kind} for kind, words in said]
            return [call, *messages, *programs.runtime_parts(typ, {**p, "chat": True})]
        return programs.runtime_parts(typ, p)
