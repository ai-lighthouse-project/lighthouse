"""What the agent layer reads of the files an agent's calls touched, beside its events (DESIGN.md "Step 11b: the plan",
phase 3: a turn's files and commands are Chat's backend's to make, of the events and the calls' readings --
readings.py):

    image(group, row, call)     the image a call's result holds, as stored in its event
    writers(directories, since)    across the groups, who changed which files lately: what the Files app lists beside
                                   each file (AgentAPI's `writers`), LaTeX's who-changed, and `lighthouse actors who`
                                   (listing.py's `who`) -- what each call said it changed (call_files.py; step 39b2)
"""
import base64
import binascii
import json
import sqlite3
import threading
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from lighthouse.agents.model.plain import is_list, is_object
from lighthouse.agents.organization import members as store_groups
from lighthouse.core import home as paths
from lighthouse.agents import log as agent_log
from lighthouse.agents.knowledge.agents import placement
from lighthouse.agents import db as store
from lighthouse.agents.model import event_types
from lighthouse.agents.model.agent import GroupId
from lighthouse.agents.execution import harnesses
from lighthouse.agents.knowledge.history import call_files, calls as call_readings, events, parts as view_parts, programs
from lighthouse.agents.model import agent as kept_agents
from lighthouse.core.log import query  # the log's read schema: direct reads (step 19)
from lighthouse.utils.files import readings, who  # temporary folders; who changed which files lately (the library's rules)

IMAGE_TYPES = {"image/png", "image/jpeg", "image/gif", "image/webp"}

def image(group: GroupId, row_id: int, call_id: str) -> Optional[Tuple[Any, ...]]:
    """The image a call's result holds, as stored in event `row_id`: (media type, bytes), or None.
    Claude Code's {"type": "image", "source": {"media_type", "data"}}, or codex's input_image with a
    data URL."""
    conn = store.group_db(group)
    if conn is None:
        return None
    try:
        row = conn.execute("SELECT payload_json FROM events WHERE row_id = ?", (row_id,)).fetchone()
    finally:
        conn.close()
    try:
        payload = json.loads(row["payload_json"]) if row else None
    except (TypeError, ValueError):
        return None

    def found(value: Any, inside: bool) -> Optional[Tuple[Any, Any]]:
        if is_list(value):
            for v in value:
                got = found(v, inside)
                if got:
                    return got
        elif is_object(value):
            mine = inside or value.get("tool_use_id") == call_id or value.get("call_id") == call_id
            src = value.get("source")
            if mine and value.get("type") == "image" and is_object(src) and src.get("type") == "base64":
                return src.get("media_type"), src.get("data")
            url = value.get("image_url")
            if mine and value.get("type") == "input_image" and isinstance(url, str) and url.startswith("data:"):
                head, _, body = url.partition(",")
                return head[5:].split(";")[0], body
            for v in value.values():
                if is_list(v) or is_object(v):
                    got = found(v, mine)
                    if got:
                        return got
        return None

    got = found(payload, False)
    data = got[1] if got else None
    if not got or got[0] not in IMAGE_TYPES or not isinstance(data, str):
        return None
    try:
        return got[0], base64.b64decode(data, validate=False)
    except (ValueError, binascii.Error):
        return None


# ---------------------------------------------------------------- who changed which files lately (the Files app's list)

GUESS_SPAN = who.GUESS_SPAN     # (the library's rule: a change no call names -- none here since step 39b2)
#: How long what was read of a database is kept (`_Said`): past it, a change is let go -- `who` asks a day back
KEEP_SECONDS = 2 * 24 * 3600.0
#: How long an executor's record is held for its call to be read (a program's call is recorded as it ends, after it)
HELD_SECONDS = 3600.0


@dataclass
class _Said:
    """What the calls of one database said they changed (call_files.py), read on from the newest row read (`row`):
    each change (row, channel, at, path, how) -- every call's own words, and for the
    executor's file tools its records (`file_touched`), held (`held`) until their call is read; `since`, from when
    it holds them. Not of a file in a temporary folder: the user's choice (step 39b2), the library's rule
    (readings.py's `temporary`)."""
    since: float = 0.0
    row: int = 0
    changes: List[Tuple[int, str, float, str, str]] = field(default_factory=lambda: list[Tuple[int, str, float, str, str]]())
    tools: Dict[str, str] = field(default_factory=lambda: dict[str, str]())               # call id -> its tool
    held: List[Tuple[int, str, float, str, str, str]] = field(
        default_factory=lambda: list[Tuple[int, str, float, str, str, str]]())             # (+ its call's id)
    harness: Dict[str, Optional[str]] = field(default_factory=lambda: dict[str, Optional[str]]())


_SAID: Dict[str, _Said] = {}
_SAID_LOCK = threading.Lock()


def _first_row(conn: sqlite3.Connection, at: float) -> int:
    """The first row stored at `at` or after (by halves over the rows' ids: their times go up with them)."""
    lo, hi = 0, query.high_water(conn)
    while lo < hi:
        mid = (lo + hi) // 2
        got = conn.execute("SELECT row_id, inserted_at FROM events WHERE row_id >= ? ORDER BY row_id LIMIT 1",
                           (mid,)).fetchone()
        if got is None:
            hi = mid
            continue
        when = agent_log.seconds(got[1])
        if when is not None and when < at:
            lo = got[0] + 1
        else:
            hi = mid
    return lo


def _said(conn: sqlite3.Connection, since: float) -> List[Tuple[int, str, float, str, str]]:
    """The changes the database's calls said they made since `since` (`_Said`): read on from what is kept, or -- a
    first read, or one asking further back than it holds -- from the first row stored then."""
    path = next((str(r[2]) for r in conn.execute("PRAGMA database_list") if r[1] == "main"), "")
    top = query.high_water(conn)
    with _SAID_LOCK:
        kept = _SAID.get(path) if path else None
        if kept is None or kept.row > top or since < kept.since:
            kept = _Said(since=since)
            kept.row = _first_row(conn, since) - 1
        _read_on(conn, kept, top)
        if kept.changes and kept.changes[-1][2] - kept.changes[0][2] > KEEP_SECONDS:   # (a day back is what `who` asks)
            horizon = kept.changes[-1][2] - KEEP_SECONDS
            kept.changes = [c for c in kept.changes if c[2] >= horizon]
            kept.since = max(kept.since, horizon)
        if path:
            _SAID[path] = kept
        return [c for c in kept.changes if c[2] >= since]


def _read_on(conn: sqlite3.Connection, kept: _Said, top: int) -> None:
    """The calls and the executor's records of rows after `kept.row`, to `top`, taken into `kept` -- of a record and a
    program's call, the fields read alone (json_extract), not their whole payloads (a record's lines, a write's text)."""
    ids = query.type_ids(conn, ["tool_call", event_types.EXEC_CALL, "file_touched"])
    if not ids or top <= kept.row:
        kept.row = max(kept.row, top)
        return
    cwd = "e.p_cwd" if "p_cwd" in query.columns(conn) else "NULL"
    tool_call, exec_call = ids.get("tool_call", -1), ids.get(event_types.EXEC_CALL, -1)

    def of(key: str) -> str:
        return f"json_extract(e.payload_json, '$.{key}')"
    rows = conn.execute(
        f"SELECT e.row_id, e.event_type_id, ifnull(e.{agent_log.CHANNEL}, ''), e.inserted_at, {cwd}, "
        f"CASE WHEN e.event_type_id = ? THEN e.payload_json END, CASE WHEN e.event_type_id = ? THEN e.text END, "
        f"{of('call')}, {of('path')}, {of('how')}, {of('tool')}, {of('run')}, {of('n')}, "
        f"CASE WHEN e.event_type_id = ? AND {of('tool')} = 'executor_run' THEN {of('input')} END "
        f"FROM events e WHERE e.event_type_id IN ({', '.join('?' * len(ids))}) AND e.row_id > ? AND e.row_id <= ? "
        f"ORDER BY e.row_id", (tool_call, tool_call, exec_call, *ids.values(), kept.row, top))
    for row, typ, channel, at_raw, here, raw, text, cid, file, how, tool, run, n, given in rows:
        at = agent_log.seconds(at_raw) or 0.0
        here = here if isinstance(here, str) else ""
        if typ == exec_call:                                 # a lighthouse_exec program's call, as the platform recorded it
            call_id, tool = f"{run}:{n}", str(tool or "")
            kept.tools[call_id] = tool
            if given is not None:                            # (a command's: what it says it changes)
                inp = agent_log.parsed(given) or {}
                _take(kept, row, channel, at, here, {"id": call_id, "name": tool, "input": inp,
                                                     "view": programs.view({"kind": "machine", "short": "run",
                                                                            "tool": tool, "input": inp})})
            continue
        if typ != tool_call:                                 # a record: the executor's, of a call of its file tools
            if how in readings.CHANGES and isinstance(file, str) and cid:
                kept.held.append((row, channel, at, file, str(how), str(cid)))
            continue
        if channel not in kept.harness:
            kept.harness[channel] = events.agent_harness(conn, channel)
        harness = kept.harness[channel]
        rules = harnesses.get(kept_agents.harness_of(harness))
        for part in view_parts.parts("tool_call", raw, text, None, harness):
            if part.get("kind") != "call" or programs.is_program(part.get("name")):
                continue                                     # (a program's calls: its exec_call records)
            inner = call_readings.opened(rules, part, None) if part.get("calls") else [(part, None)]
            for q, _ in inner:
                if q.get("id"):
                    kept.tools[str(q["id"])] = str(q.get("name") or "")
                if not call_files.executor_own(q.get("name")):
                    _take(kept, row, channel, at, here, q)
    still: List[Tuple[int, str, float, str, str, str]] = []
    newest = max((h[2] for h in kept.held), default=0.0)
    for h in kept.held:                                      # the executor's records of its own tools' calls
        tool_of = kept.tools.get(h[5])
        if (tool_of is not None and call_files.executor_own(tool_of)) or h[5].startswith("executor-"):
            if not readings.temporary(h[3]):
                kept.changes.append(h[:5])
        elif tool_of is None and newest - h[2] < HELD_SECONDS:   # (its call not read yet)
            still.append(h)
    kept.held = still
    kept.changes.sort(key=lambda c: c[0])
    kept.row = top


def _take(kept: _Said, row: int, channel: str, at: float, cwd: str, call: Dict[str, Any]) -> None:
    """What a call says it changed (call_files.py's `changed`, from the session's folder `cwd`), but in a temporary
    folder, as changes."""
    for path, how in call_files.changed(call, cwd):
        if not readings.temporary(path):
            kept.changes.append((row, channel, at, path, how))


def writers(directories: List[str], since: float) -> Dict[str, List[Dict[str, Any]]]:
    """The actors that changed a file under any of `directories` since `since` (seconds), by the file's path from
    its directory: [{gatherer, channel, at, how}], each actor's latest change, the latest first -- what each call said
    it changed (call_files.py: its own words; the executor's file tools, their records), but a file in a temporary
    folder (step 39b2: no watcher's records). Read on from what was read before (`_said`). By the paths' order, the
    same in every process (`who.writers`); the folders read in theirs, not as a set's hashing has them."""
    prefixes = sorted({d.rstrip("/") + "/" for d in directories})
    found: Dict[str, List[Dict[str, Any]]] = {}     # by path: its changes
    names = store_groups.group_names()
    for group in names[:1] if paths.merged() else names:        # the home's one database: read once
        conn = store.group_db(group)
        if conn is None:
            continue
        try:
            owner = {ch: g for g in names for ch in placement.members(conn, g) or ()} if paths.merged() else None
            for _row, channel, at, path, how in _said(conn, since):
                mine = group if owner is None else owner.get(channel)    # its group's, in the one database
                if mine is not None and any(path.startswith(prefix) for prefix in prefixes):
                    found.setdefault(path, []).append({"gatherer": mine, "channel": channel, "at": at, "how": how,
                                                       "named": True, "lines": (frozenset(), frozenset())})
        except sqlite3.Error:                       # being written, or not ag's: the next listing
            continue
        finally:
            conn.close()
    return who.writers(found, prefixes, since)


def forget() -> None:
    """What `writers` read of each database forgotten (a test's database made again at the same path)."""
    with _SAID_LOCK:
        _SAID.clear()
