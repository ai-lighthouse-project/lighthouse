"""What agents do, handed to the context sources that watch it as it is stored (the view, DESIGN.md "Steps 16-21", 3.6:
a source's `watches`): the log's rows of some types after a cursor, each read as AgentAPI's events read it -- a
conversation's event into its parts through its harness's class (parts.py), a record by its payload, an answer's piece
(`reply_part`) into the parts of the event it will be -- with what a reader of plain parts needs besides: the agent
(its channel), its group, the folder it works in (the event's `cwd`, else the agent's newest known), its harness, and,
for a result of a call that runs a script calling other tools (codex's code mode), those calls each with its own result
(`script`: the harness's `script_results`; a call of chat_say, the agent's message, left out, as the call's `calls`
leave it out (parts.py), so each other call is the one at its place there; a result that is the script's whole output,
not the call's own, marked `own: false`: shell.py's `own_output`).

    Feed(home)                 one per host, its caches kept between reads
      .dbs()                   the databases to follow: the home's one, else each group's own
      .high(db)                the newest row of one
      .row_since(db, seconds)  the row before the first of the last `seconds` (a source's first run starts there)
      .read(db, after, types, limit) -> (events, the last row read)
      .read_before(db, group, agent, before, types, limit)   one agent's newest rows before a row (a source's look back)
      .belongs(group, agent)    whether an agent is of a group

A lighthouse_exec program's machine call (its `exec_call` record) comes with the call and its result as parts
(`program`: `program_call`), its id the one its executor's records carry, for an app that checks a command's files.

Each event: {db, row, type, at, agent, group, cwd, harness, properties, parts, payload (a record's), script?,
program?}."""

import json
import os
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lighthouse.agents.model.plain import is_object
from lighthouse.agents.execution import harnesses
from lighthouse.agents.model import agent as kept_agents
from lighthouse.agents.model import message_types
from lighthouse.agents.knowledge.agents import agent_records
from lighthouse.agents.organization import members as store_groups
from lighthouse.agents import log as agent_log
from lighthouse.core import home as paths
from lighthouse.agents.knowledge.agents import placement
from lighthouse.agents.knowledge.history import parts as view_parts
from lighthouse.agents.knowledge.history import programs
from lighthouse.agents.model import event_types
from lighthouse.agents.model.agent import GroupId
from lighthouse.core.log import query
from lighthouse.utils.files.shell import own_output

KEPT_CALLS = 2000           # script calls kept per feed, for their results that come later


def script_of(rules: harnesses.Harness, call: Dict[str, Any],
              result: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], str]:
    """A script's result (`result`, a result part) split into the calls its script (`call`, its call part) made, each
    with its own result, by its harness's rules (`script_results`) -- [{id, name, input, result: {text, error, own?} or
    None}] -- and what the script printed. A call of chat_say is the agent's message: left out, as the call's `calls`
    leave it out (parts.py), so each other call is the one at its place there. A result that is the script's whole
    output, not the call's own, says so (`own`: false; shell.py's `own_output`)."""
    shown = result.get("shown") if result.get("shown") is not None else result.get("text")
    inner, printed = rules.script_results(harnesses.ToolCall(call["id"], call.get("name") or "", call.get("input")),
                                          (shown or "", bool(result.get("error"))))
    return [{"id": iid, "name": name, "input": inp,
             "result": None if got is None else {"text": got[0], "error": bool(got[1]),
                                                 **({} if own_output(got) else {"own": False})}}
            for iid, name, inp, got in inner or [] if message_types.said(name, inp) is None], printed


def program_call(call: Dict[str, Any], stored: Optional[float]) -> Optional[Dict[str, Any]]:
    """A lighthouse_exec program's machine call (its exec_call record, `call`; `stored`, when the record was) as a reader of
    plain parts has a call and its result: {call: a call part, result: a result part -- its id `<run>:<n>`, the one its
    executor's records of it carry (programs.py's `call_id`) --, began, at: from when to when it ran}; a cut output not
    the call's own (`own`: false). None: no machine call's (an app's tool, the platform's)."""
    if call.get("kind") != "machine":
        return None
    given_at, given_took = call.get("at"), call.get("took")
    at: Optional[float] = float(given_at) if isinstance(given_at, (int, float)) else stored
    took = float(given_took) if isinstance(given_took, (int, float)) else 0.0
    cid = programs.call_id(call)
    return {"call": {"kind": "call", "id": cid, "name": str(call.get("tool") or ""), "input": call.get("input"),
                     "action": None, "view": programs.view(call)},
            "result": {"kind": "result", "id": cid, "text": programs.shown(call), "error": not call.get("ok"),
                       **({"own": False} if programs.cut(call) else {})},
            "began": None if at is None else at - took, "at": at}


class Feed:
    def __init__(self, home: str):
        self.home = home
        self.lock = threading.Lock()
        self.cwds: Dict[Tuple[str, str], Optional[str]] = {}
        self.harnesses: Dict[Tuple[str, str], Optional[str]] = {}
        self.scripts: Dict[str, Dict[str, Any]] = {}            # a script call's part, by its id

    def dbs(self) -> List[Tuple[str, Optional[str]]]:
        """[(database, its group: None for the home's one)]."""
        if paths.merged():
            return [(paths.home_db(), None)]
        return [(paths.db_path(g), g) for g in store_groups.group_names() if os.path.exists(paths.db_path(g))]

    @staticmethod
    def _open(db: str) -> sqlite3.Connection:
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=8)
        conn.row_factory = sqlite3.Row
        return conn

    def high(self, db: str) -> int:
        try:
            conn = self._open(db)
        except sqlite3.Error:
            return 0
        try:
            return query.high_water(conn)
        finally:
            conn.close()

    def row_since(self, db: str, seconds: float) -> int:
        """The row before the first stored in the last `seconds` (the newest row: none was), found by the rows' order
        (row ids grow as rows are stored): a few lookups by row id, whatever the log's size."""
        try:
            conn = self._open(db)
        except sqlite3.Error:
            return 0
        try:
            top = query.high_water(conn)
            since = time.time() - seconds
            lo, hi = 0, top                             # the answer: the last row stored before `since`
            while lo < hi:
                mid = (lo + hi + 1) // 2
                r = conn.execute("SELECT inserted_at FROM events WHERE row_id >= ? ORDER BY row_id LIMIT 1",
                                 (mid,)).fetchone()
                at = agent_log.seconds(r[0]) if r else None
                if at is not None and at < since:
                    lo = mid
                else:
                    hi = mid - 1
            return lo
        finally:
            conn.close()

    def belongs(self, group: GroupId, channel: str) -> bool:
        """Whether agent `channel` is of `group`: in the home's one database, its latest `group` record names it;
        else it has an event in the group's own."""
        db = paths.home_db() if paths.merged() else paths.db_path(group)
        try:
            conn = self._open(db)
        except sqlite3.Error:
            return False
        try:
            if paths.merged():
                return placement.of(conn).groups.get(channel) == group
            return conn.execute("SELECT 1 FROM events WHERE ifnull(p_channel, '') = ? LIMIT 1",
                                (channel,)).fetchone() is not None
        except sqlite3.Error:
            return False
        finally:
            conn.close()

    def read_before(self, db: str, group: Optional[GroupId], channel: str, before: int, types: Sequence[str],
                    limit: int) -> List[Dict[str, Any]]:
        """One agent's newest rows of some types before row `before`, newest first (`limit` at most): what a source
        looks back for -- the answer whose results came while it was not following."""
        try:
            conn = self._open(db)
        except sqlite3.Error:
            return []
        try:
            ids = query.type_ids(conn, list(types))
            names = {v: k for k, v in ids.items()}
            if not ids:
                return []
            cols = query.columns(conn)
            props = [c for c in cols if c.startswith("p_")]
            marks = ", ".join("?" * len(ids))
            rows = conn.execute(f"SELECT row_id, event_type_id, inserted_at, text, payload_json"
                                f"{''.join(', ' + c for c in props)} FROM events WHERE ifnull(p_channel, '') = ? AND "
                                f"row_id < ? AND event_type_id IN ({marks}) ORDER BY row_id DESC LIMIT ?",
                                (channel, before, *ids.values(), limit)).fetchall()
            places = placement.of(conn) if group is None else None
            out: List[Dict[str, Any]] = []
            for r in rows:
                properties = {c[2:]: r[c] for c in props if r[c] is not None}
                ch = str(properties.pop("channel", "") or "")
                out.append(self._event(conn, db, r, names[r["event_type_id"]], ch, properties,
                                       group if group is not None else (places.groups.get(ch) if places else None)))
            return out
        finally:
            conn.close()

    def read(self, db: str, group: Optional[GroupId], after: int, types: Sequence[str], limit: int) -> Tuple[List[Dict[str, Any]], int]:
        try:
            conn = self._open(db)
        except sqlite3.Error:
            return [], after
        try:
            ids = query.type_ids(conn, list(types))
            names = {v: k for k, v in ids.items()}
            if not ids:
                return [], query.high_water(conn)
            cols = query.columns(conn)
            props = [c for c in cols if c.startswith("p_")]
            marks = ", ".join("?" * len(ids))
            rows = conn.execute(f"SELECT row_id, event_type_id, inserted_at, text, payload_json"
                                f"{''.join(', ' + c for c in props)} FROM events WHERE row_id > ? AND event_type_id IN "
                                f"({marks}) ORDER BY row_id LIMIT ?", (after, *ids.values(), limit)).fetchall()
            last = rows[-1]["row_id"] if len(rows) >= limit else query.high_water(conn)
            places = placement.of(conn) if group is None else None
            out: List[Dict[str, Any]] = []
            for r in rows:
                properties = {c[2:]: r[c] for c in props if r[c] is not None}
                channel = str(properties.pop("channel", "") or "")
                out.append(self._event(conn, db, r, names[r["event_type_id"]], channel, properties,
                                       group if group is not None else (places.groups.get(channel) if places else None)))
            return out, max(last, after)
        finally:
            conn.close()

    def _cwd(self, conn: sqlite3.Connection, db: str, channel: str, given: Optional[str]) -> Optional[str]:
        key = (db, channel)
        with self.lock:
            if given:
                self.cwds[key] = given
                return given
            if key in self.cwds:
                return self.cwds[key]
        got = None
        if channel and "p_cwd" in query.columns(conn):
            r = conn.execute("SELECT p_cwd FROM events WHERE ifnull(p_channel, '') = ? AND p_cwd IS NOT NULL "
                             "ORDER BY row_id DESC LIMIT 1", (channel,)).fetchone()
            got = r[0] if r else None
        if got is not None:                    # none yet (its first watched event before any that says its folder --
            with self.lock:                    # a program's records, before the call stored with the next request):
                self.cwds[key] = got           # looked for again next time
        return got

    def _harness(self, conn: sqlite3.Connection, db: str, channel: str, typ: str, payload: Any) -> Optional[str]:
        key = (db, channel)
        if typ == "model_call" and is_object(payload) and payload.get("harness"):
            with self.lock:
                self.harnesses[key] = payload["harness"]
        with self.lock:
            if key in self.harnesses:
                return self.harnesses[key]
        got = agent_records.harness_in(conn, channel) if channel else None
        with self.lock:
            self.harnesses[key] = got
        return got

    def _event(self, conn: sqlite3.Connection, db: str, r: sqlite3.Row, typ: str, channel: str, properties: Dict[str, Any], group: Optional[GroupId]) -> Dict[str, Any]:
        raw, text = r["payload_json"], r["text"]
        record = typ in agent_log.RECORDS or typ in agent_log.APP_RECORDS or "." in typ
        payload = agent_log.parsed(raw) if record else None
        harness = self._harness(conn, db, channel, typ, payload)
        parts = [] if record else view_parts.parts(typ, raw, text, None, harness, properties.get("kind"))
        if typ == "reply_part" and is_object(payload):
            parts = view_parts.parts(str(payload.get("type") or "?"), json.dumps(payload.get("payload")),
                                     payload.get("text"), None, harness)
        cwd = self._cwd(conn, db, channel, properties.get("cwd") if isinstance(properties.get("cwd"), str) else None)
        out: Dict[str, Any] = {"db": db, "row": r["row_id"], "type": typ, "at": agent_log.seconds(r["inserted_at"]), "agent": channel,
               "group": group, "cwd": cwd, "harness": harness, "properties": properties, "parts": parts,
               "payload": payload}
        if typ == event_types.EXEC_CALL and is_object(payload):
            ran = program_call(payload, out["at"])
            if ran is not None:
                out["program"] = ran
        rules = harnesses.get(kept_agents.harness_of(harness))
        for p in parts:
            if p.get("kind") == "call" and p.get("calls") and p.get("id"):
                with self.lock:
                    self.scripts[p["id"]] = p
                    while len(self.scripts) > KEPT_CALLS:
                        self.scripts.pop(next(iter(self.scripts)))
            elif p.get("kind") == "result" and p.get("id") and rules is not None:
                with self.lock:
                    call = self.scripts.get(p["id"])
                if call is not None:
                    try:
                        p["script"], p["printed"] = script_of(rules, call, p)
                    except Exception:  # noqa: BLE001 - a script its rules can't split: as it is
                        continue
        return out
