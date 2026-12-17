"""What the runtime did to an agent, kept in ag's log as events of its channel (DESIGN.md, "The agent layer": the
runtime reports what it did as events, and never decides status; `state` reads them). ag's policies read only their
own event types, so none of these reaches a model.

    session_made       harness, cwd, permission_mode, model, role, over, adopted: a session the runtime runs, made (or
                       one started elsewhere, taken in to be messaged: `adopted`)
    session_state      status, turns, last_error, kept, ended: its runtime row as it is now, each time one of these
                       changed -- status: starting | running (a headless turn) | idle (between headless turns) |
                       terminal (its terminal open) | stopped | failed; kept: when its process was ended to be resumed
                       (0: not); ended: when it was closed (0: not)
    session_discarded  a session that never started, forgotten

The sessions kept from before facts were kept are given theirs once (`keep_all_once`): each one's `session_made` and
its `session_state` as its row now says, so `state` knows every session the runtime has.

Each carries `at`, when it happened, and `seq`, its place among this process's facts. They are written by one thread,
in the order they happened, so ag's rows keep that order for a channel; a write that fails is a line in the platform's
log, never in the way of what the runtime does. Only a runtime that serves a page writes them (`actions.ENABLED`).

On a copy, a session this instance runs on this machine has each fact written to this machine's journal as it is
made (local_records.py's `after`: no thread's queue between, so one made is one kept), committed here in that order.
"""

import itertools
import queue
import sys
import threading
import time
from typing import Any, Dict, Iterable, List, Optional, Tuple

from lighthouse.agents.model.agent import Agent, GroupId
from lighthouse.agents.execution.runtime import actions
from lighthouse.agents import db as store
from lighthouse.agents import log as agent_log
from lighthouse.agents.model import event_types

SESSION_MADE, SESSION_STATE, SESSION_DISCARDED = (event_types.SESSION_MADE, event_types.SESSION_STATE,
                                                  event_types.SESSION_DISCARDED)
FACTS = (SESSION_MADE, SESSION_STATE, SESSION_DISCARDED)
STATE_FIELDS = ("status", "turns", "last_error", "kept", "ended")
KEPT_ALL = "runtime_facts_kept"         # agent.db: when every session from before was given its facts (`keep_all_once`)
store.table(KEPT_ALL, "CREATE TABLE IF NOT EXISTS runtime_facts_kept (at REAL NOT NULL)")

_order = itertools.count(1)
_waiting: "queue.Queue[Tuple[Optional[GroupId], Optional[str], Dict[str, Any]]]" = queue.Queue()
_writer: Optional[threading.Thread] = None
_writer_lock = threading.Lock()


def _made(agent: Agent) -> Dict[str, Any]:
    """What a session's `session_made` says of it: its harness, folder, permission mode, model and role (as AgentAPI
    says it), and `over` (none: the application's, kept apart since)."""
    return {"harness": agent.harness, "cwd": agent.cwd, "permission_mode": agent.permission_mode, "model": agent.model,
            "role": agent.role, "over": None}


def _state(agent: Agent) -> Dict[str, Any]:
    """What a session's `session_state` says of it: STATE_FIELDS, as its row has them."""
    return {"status": agent.status, "turns": agent.turns, "last_error": agent.last_error, "kept": agent.kept,
            "ended": agent.ended}


def made(group: GroupId, channel: str, agent: Agent, adopted: bool = False) -> None:
    _put(group, channel, SESSION_MADE, adopted=adopted, **_made(agent))


def state(group: GroupId, channel: str, agent: Agent) -> None:
    _put(group, channel, SESSION_STATE, **_state(agent))


def discarded(group: GroupId, channel: str, local: Any = None) -> None:
    """`local`: the copy's local records, asked while its row was still there (a discarded session has none to ask
    by)."""
    _put(group, channel, SESSION_DISCARDED, _local=local)


def _put(group: Optional[GroupId], channel: Optional[str], kind: str, _local: Any = None, **payload: Any) -> None:
    if not actions.ENABLED or not group or not channel:
        return
    event = actions.new_event(kind, seq=next(_order), **payload)
    local = _local if _local is not None else agent_log.local_records(channel)
    if local is not None:
        local.after(group, channel, [event])
        return
    _waiting.put((group, channel, event))
    _ensure_writer()


def _ensure_writer() -> None:
    global _writer
    with _writer_lock:
        if _writer is None or not _writer.is_alive():
            _writer = threading.Thread(target=_write_all, name="runtime-facts", daemon=True)
            _writer.start()


def _write_all() -> None:
    while True:
        group, channel, event = _waiting.get()
        try:
            actions.record(group, channel, [event], wait=True)
        finally:
            _waiting.task_done()


def keep_all_once(agents: Iterable[Agent]) -> int:
    """The agents `agents` (the store's) given their facts, once for a home: each one's `session_made` and
    `session_state` as its row now says, put in by ag in one call per group. -> how many sessions were given them (0
    once done before). A group ag will not take them for is said in the platform's log and left; the rest are kept."""
    conn = store.write(KEPT_ALL)
    try:
        if conn.execute(f"SELECT 1 FROM {KEPT_ALL}").fetchone():
            return 0
        conn.execute(f"INSERT INTO {KEPT_ALL} (at) VALUES (?)", (time.time(),))
    finally:
        conn.close()
    by_group: Dict[str, List[Dict[str, Any]]] = {}
    for a in agents:
        made = actions.new_event(SESSION_MADE, seq=next(_order), adopted=False, **_made(a))
        now = actions.new_event(SESSION_STATE, seq=next(_order), **_state(a))
        for event in (made, now):
            event["properties"] = {"channel": a.id}
        by_group.setdefault(a.group, []).extend((made, now))
    for group, events in by_group.items():
        try:
            actions.insert(group, events)
        except Exception as exc:  # noqa: BLE001 - never in the way: what `state` lacks, it logs as a disagreement
            print(f"platform: the runtime's facts of {group}'s sessions not kept: {exc}", file=sys.stderr, flush=True)
    return sum(len(events) // 2 for events in by_group.values())


def flushed(timeout: float = 10.0) -> bool:
    """Whether every fact put so far has been written (or given up on) within `timeout` seconds: for tests."""
    end = time.time() + timeout
    while _waiting.unfinished_tasks and time.time() < end:
        time.sleep(0.02)
    return not _waiting.unfinished_tasks
