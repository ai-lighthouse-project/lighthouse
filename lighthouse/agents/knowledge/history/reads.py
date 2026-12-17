"""An agent's model calls, as the read log keeps them (the view, DESIGN.md "Step 19b": events.py's "its model calls"):
each read's size -- ag's own count of what it sent (`sent_tokens`), the harness's preamble, ag's count at the call
(`recorded_tokens`), the policy's (`est_tokens`), the provider's (`real_tokens`) -- its rebuilds, the agent's tasks and
builds, the context model calls made for it, every token it was sent by kind; what one read put in its context; the
agent's own events from row to row, as items.

    agent(group, channel, llm)      one agent over time (AgentAPI's `detail`): its reads, what is pending, what the
                                    user wrote as it worked (`typed`, less what ag has stored since: `unstored`),
                                    what was stored after its latest read, its tasks, builds and new-task checks, the
                                    model calls for it (`llm`: `llm_calls()`), its usage
    read(group, read_id)            what a read put in the context, by kind (AgentAPI's `read_by_kind`)
    context(group, read_id)         every item of it, in order, with its text (AgentAPI's `read`)
    history(group, channel, a, b)   the agent's own events from row a to b, as items: a task's messages
    sent_by_read(conn, channel, tables)   {read: ag's count of all it returned}, by the sizes stored now
    llm_calls()                     the context model calls, as its call log keeps them

A REBUILD is a read whose context comes from another build than the agent's read before it: the condensed history was
replaced. A database written before a column existed reads as None there. Nothing here writes anything. What it reads
of the context side's own tables -- an agent's reads, tasks, builds, checks and usage, what a read held -- the context
side's own SQL reads (lighthouse/agents/context/history.py: what its `reads` and `read_items` ops answer, which the view
asks from step 22.4).
"""


import sqlite3
import json
import os
import threading
import time
from typing import Any, Dict, List, Optional, Set, Tuple

from lighthouse.agents.context import history as context_history
from lighthouse.agents.model.plain import NO_OBJECT, is_object
from lighthouse.agents.model.records import Typed
from lighthouse.agents.knowledge.agents import agent_records
from lighthouse.agents import db as store
from lighthouse.agents import log as agent_log
from lighthouse.core import home as paths
from lighthouse.agents.knowledge.history import parts as view_parts
from lighthouse.agents.model.agent import GroupId


#: The context side's own sums and lookups (lighthouse/agents/context/history.py), by their names of before.
sent_by_read = context_history.sent_by_read
_preamble_ids, _preambles = context_history.preamble_ids, context_history.preambles


# ---------------------------------------------------------------- one agent over time

def agent(group: GroupId, channel: str, llm: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """One agent over time, as the module says. `llm` is the context model calls
    (`llm_calls()`), when the caller has them already."""
    conn = store.group_db(group)
    if conn is None:
        return {"error": f"no database for gatherer {group!r}"}
    try:
        if not agent_log.channels_kept(conn):
            return dict(agent_log.NOTHING_YET)
        return _agent(conn, group, channel, llm if llm is not None else llm_calls())
    finally:
        conn.close()


def _agent(conn: sqlite3.Connection, group: GroupId, channel: str, llm: List[Dict[str, Any]]) -> Dict[str, Any]:
    tables = agent_log.tables(conn)
    got = context_history.reads_of(conn, channel)
    reads: List[Dict[str, Any]] = got["reads"]
    tasks: List[Dict[str, Any]] = got["tasks"]
    builds: List[Dict[str, Any]] = got["builds"]
    checks: List[Dict[str, Any]] = got["checks"]
    mine = [c for c in llm if _belongs(c, group, channel, builds, checks)]
    usage: Dict[str, Any] = got["usage"]
    harness = agent_records.harness_in(conn, channel)
    return {"gatherer": group, "channel": channel, "harness": harness, "reads": reads,
            "pending": _pending(conn, channel, tables),
            "typed": [t.said() for t in unstored(conn, channel, agent_records.typed(conn, channel))],
            "after_read": _after_read(conn, channel, tables, reads[-1]["row_id"] if reads else None),
            "tasks": tasks, "builds": builds,
            "checks": checks, "rebuilds": sum(1 for r in reads if r["rebuild"]), "llm": _llm_summary(mine), "usage": usage,
            "llm_attributed_by_time": sum(1 for c in mine if not c.get("job"))}


def unstored(conn: sqlite3.Connection, channel: str, typed: List[Typed]) -> List[Typed]:
    """What the user wrote to the session as it worked (`typed`), less each message that opened a turn ag has stored since. ag
    stores a call's messages before the call goes on to the model, so every turn that ended before a message was sent
    was stored before it: a user message stored after it is its own, or a later one's -- and so is a call ag read after
    it: a message sent again, as it was taken back (Esc), is kept again where it was first stored, at its first time.
    (Matched by when, not by its words: ag may store them otherwise, an image's say.)"""
    opening = [q.sent for q in typed if q.sent is not None and not q.joins]
    if not opening:
        return typed
    got = conn.execute(f"SELECT e.inserted_at FROM events e JOIN event_types t ON t.event_type_id = e.event_type_id "
                       f"WHERE ifnull(e.{agent_log.CHANNEL}, '') = ? AND t.name = 'user_message' ORDER BY e.row_id DESC LIMIT 1",
                       (channel,)).fetchone()
    read = (agent_records.newest_reads(conn, channel, 1) or [None])[0]
    stored = max([t for t in (agent_log.seconds(got[0]) if got else None, agent_log.seconds(read.read_at) if read else None) if t],
                 default=None)
    return [q for q in typed if q.sent is None or q.joins or stored is None or stored < q.sent]


#: What the model answered that no call has carried back yet (the store's `_pending`): the latest context's tail.
PENDING = "Pending"
#: An event stored after the one the latest read responded to: in no read's context yet.
AFTER_READ = "Stored since the latest call"
_tokenizer: Any = None


def _count(text: str) -> int:
    """ag's own count of a pending event's text (pending rows keep none): tiktoken's o200k_base, as
    the store's default; characters / 4 without tiktoken."""
    global _tokenizer
    if not text:
        return 0
    if _tokenizer is None:
        try:
            import tiktoken
            _tokenizer = tiktoken.get_encoding("o200k_base")
        except Exception:  # noqa: BLE001 - no tiktoken, or no encoding file
            _tokenizer = False
    if _tokenizer:
        try:
            return len(_tokenizer.encode(text, disallowed_special=()))
        except Exception:  # noqa: BLE001
            pass
    return max(1, len(text) // 4)


def _pending(conn: sqlite3.Connection, channel: str, tables: Set[Any]) -> List[Dict[str, Any]]:
    """The channel's pending events, oldest first, as `context` lists items (group PENDING): each one's
    type, size by ag's own count, time and text (at most TEXT_CHARS; `clipped` says how much more).
    [] when the channel has none: its last call carried them all (`replies`)."""
    items: List[Dict[str, Any]] = []
    for r in agent_records.replies(conn, channel, tables):
        text = r.text if r.text else agent_log.readable(r.payload_json)
        items.append({"position": None, "group": PENDING, "name": r.type, "tokens": _count(r.text or ""),
                      "row_id": None, "made_id": None, "at": agent_log.seconds(r.received_at),
                      "clipped": max(0, len(text or "") - view_parts.TEXT_CHARS), "text": (text or "")[:view_parts.TEXT_CHARS]})
    return items


def _after_read(conn: sqlite3.Connection, channel: str, tables: Set[Any], row_id: Optional[int]) -> List[Dict[str, Any]]:
    """What the channel has that its latest read's context does not, oldest first: the events stored
    after the one that read responded to (`row_id`) -- by a call that logged no read, such as a
    harness's read-only side call, which stores the turn's final answer and clears it from pending --
    merged by time (`inserted_at`, `received_at`) with the pending events. Just the pending ones
    before any read (`row_id` None)."""
    items: List[Dict[str, Any]] = []
    if row_id is not None:
        for r in conn.execute(
                "SELECT e.row_id, t.name AS type, e.tokens, e.text, e.payload_json, e.inserted_at FROM events e "
                f"LEFT JOIN event_types t ON t.event_type_id = e.event_type_id WHERE ifnull(e.{agent_log.CHANNEL}, '') = ? AND e.row_id > ? "
                f"AND {agent_log.NOT_RECORD} ORDER BY e.row_id LIMIT ?", (channel, row_id, HISTORY_ITEMS)):
            text = r["text"] if r["text"] else agent_log.readable(r["payload_json"])
            items.append({"position": None, "group": AFTER_READ, "name": r["type"] or "?", "tokens": r["tokens"] or 0,
                          "row_id": r["row_id"], "made_id": None, "at": agent_log.seconds(r["inserted_at"]),
                          "clipped": max(0, len(text or "") - view_parts.TEXT_CHARS), "text": (text or "")[:view_parts.TEXT_CHARS]})
    stored = len(items)
    items += _pending(conn, channel, tables)
    order = sorted(range(len(items)), key=lambda i: (items[i]["at"] or 0, i >= stored, i))   # a tie: stored first
    return [items[i] for i in order]


# ---------------------------------------------------------------- what a read held

RECENT, KEPT, PREAMBLE, AG_KINDS = (context_history.RECENT, context_history.KEPT, context_history.PREAMBLE,
                                    context_history.AG_KINDS)
_items = context_history.items_of


def read(group: GroupId, read_id: int) -> Dict[str, Any]:
    """What read `read_id` put in the context: each item's kind and size (the manager's own
    count; all of them add up to its `sent_tokens`), grouped as the agent's own events,
    verbatim, by event type -- RECENT (since the cut of the read's build) and KEPT (before
    it) -- and ag's own messages, by name."""
    conn = store.group_db(group)
    if conn is None:
        return {"error": f"no database for gatherer {group!r}"}
    try:
        meta, cut, items = _items(conn, read_id)
        groups: Dict[str, Dict[str, Any]] = {}
        for it in items:
            g = groups.setdefault(it["group"], {"group": it["group"], "tokens": 0, "items": 0, "by_name": {}})
            g["tokens"] += it["tokens"]
            g["items"] += 1
            n = g["by_name"].setdefault(it["name"], {"name": it["name"], "tokens": 0, "items": 0})
            n["tokens"] += it["tokens"]
            n["items"] += 1
        return {"read_id": read_id, "cut": cut, "at": agent_log.seconds(meta["read_at"]) if meta else None,
                "real_tokens": meta["real_tokens"] if meta is not None and "real_tokens" in meta.keys() else None,
                "groups": [dict(g, by_name=sorted(g["by_name"].values(), key=lambda n: -n["tokens"]))
                           for g in sorted(groups.values(), key=lambda g: -g["tokens"])]}
    finally:
        conn.close()


HISTORY_ITEMS = 3000        # the most events `history` returns at once


def history(group: GroupId, channel: str, first_row: int, last_row: Optional[int] = None) -> Dict[str, Any]:
    """The channel's own events from row `first_row` to `last_row` (None: to its newest), in
    order, as `context` lists items: each one's type, size, time and text (at most
    TEXT_CHARS; `clipped` says how much more), at most HISTORY_ITEMS of them (`more` counts
    the rest) -- a task's messages, or those since the last task. To its newest, they end with
    the channel's pending events (`_pending`): what the model answered that no call has stored yet."""
    conn = store.group_db(group)
    if conn is None:
        return {"error": f"no database for gatherer {group!r}"}
    try:
        if not agent_log.channels_kept(conn):
            return dict(agent_log.NOTHING_YET)
        top = last_row if last_row is not None else 2 ** 62
        where = f"ifnull(e.{agent_log.CHANNEL}, '') = ? AND e.row_id >= ? AND e.row_id <= ? AND {agent_log.NOT_RECORD}"
        n = conn.execute(f"SELECT count(*) FROM events e WHERE {where}", (channel, first_row, top)).fetchone()[0]
        items: List[Dict[str, Any]] = []
        for r in conn.execute(
                "SELECT e.row_id, t.name AS type, e.tokens, e.text, e.payload_json, e.inserted_at FROM events e "
                f"LEFT JOIN event_types t ON t.event_type_id = e.event_type_id WHERE {where} ORDER BY e.row_id LIMIT ?",
                (channel, first_row, top, HISTORY_ITEMS)):
            text = r["text"] if r["text"] else agent_log.readable(r["payload_json"])
            items.append({"row_id": r["row_id"], "name": r["type"] or "?", "tokens": r["tokens"] or 0,
                          "at": agent_log.seconds(r["inserted_at"]), "clipped": max(0, len(text or "") - view_parts.TEXT_CHARS),
                          "text": (text or "")[:view_parts.TEXT_CHARS]})
        if last_row is None:               # to its newest: what the model answered since, no call has carried yet
            items += _pending(conn, channel, agent_log.tables(conn))
        return {"first_row": first_row, "last_row": last_row, "items": items, "more": max(0, n - len(items))}
    finally:
        conn.close()


def context(group: GroupId, read_id: int) -> Dict[str, Any]:
    """Every item read `read_id` put in the context, in the order the model got them: its
    group, name, size and text (at most TEXT_CHARS of it; `clipped` says how much more)."""
    conn = store.group_db(group)
    if conn is None:
        return {"error": f"no database for gatherer {group!r}"}
    try:
        meta, cut, items = _items(conn, read_id)
        preamble: List[Dict[str, Any]] = context_history.preamble_of(conn, meta)
        for it in preamble + items:
            it["clipped"] = max(0, len(it["text"]) - view_parts.TEXT_CHARS)
            it["text"] = it["text"][:view_parts.TEXT_CHARS]
        real = meta["real_tokens"] if meta is not None and "real_tokens" in meta.keys() else None
        counted = sum(it["tokens"] for it in preamble + items)
        return {"read_id": read_id, "cut": cut, "at": agent_log.seconds(meta["read_at"]) if meta else None,
                "basis": meta["basis"] if meta is not None else None, "real_tokens": real,
                "tokens": sum(it["tokens"] for it in items), "preamble": preamble,
                "not_counted": max(0, real - counted) if real else None, "items": items}
    finally:
        conn.close()


# ---------------------------------------------------------------- the context model's own model calls

LLM_SECONDS = 10.0          # how long the context model's call log is reused before it is read again (`CallLog`)


class CallLog:
    """The context model's call log (`llm_calls`), read at most every LLM_SECONDS: polling reads it often. `changed`: a call
    was logged (ag's notification), read again next time. One kept by the agent side (service/process.py's `build`).
    Each file's call kept between reads (`kept`), so a read parses only the files new or changed since: a call log of
    thousands of files took over a second to read again whole."""

    def __init__(self):
        self.lock, self.at, self.calls = threading.Lock(), 0.0, []
        self.kept: Dict[str, Tuple[Any, Optional[Dict[str, Any]]]] = {}

    def get(self):
        with self.lock:
            if time.time() - self.at > LLM_SECONDS:
                self.calls, self.at = llm_calls(self.kept), time.time()
            return self.calls

    def changed(self) -> None:
        with self.lock:
            self.at = 0.0


def llm_calls(kept: Optional[Dict[str, Tuple[Any, Optional[Dict[str, Any]]]]] = None) -> List[Dict[str, Any]]:
    """The context model calls, as its call log keeps them (<home>/logs/llm): each one's
    purpose, model, start, seconds, tokens in and out, error, and the job it ran for when
    the worker named it (`job`: group, job, id, properties). `kept` (name -> ((its time, its size), its call, or None:
    not readable then)): what an earlier read made of each file, used where the file is as it was then -- each new or
    changed one read, one gone let go of -- and brought up to date here."""
    if kept is None:
        kept = {}
    out: List[Dict[str, Any]] = []
    folder = paths.llm_log_dir()
    try:
        names = sorted(e.name for e in os.scandir(folder) if e.name.endswith(".json"))
    except OSError:
        names = []
    for gone in set(kept) - set(names):
        del kept[gone]
    for name in names:
        path = os.path.join(folder, name)
        try:
            st = os.stat(path)
        except OSError:
            kept.pop(name, None)
            continue
        key = (st.st_mtime_ns, st.st_size)
        was = kept.get(name)
        if was is not None and was[0] == key:
            call = was[1]
        else:
            call = _call_of(path)
            kept[name] = (key, call)                 # (one not readable now: read again once it changes, written)
        if call is not None:
            out.append(call)
    return out


def _call_of(path: str) -> Optional[Dict[str, Any]]:
    """One call's record, as `llm_calls` gives it; None for a file that cannot be read (as JSON)."""
    try:
        with open(path, encoding="utf-8") as fh:
            rec: Dict[str, Any] = json.load(fh)
    except (OSError, ValueError):
        return None
    if not is_object(rec):
        return None
    usage: Dict[str, Any] = rec.get("usage") or {}
    tin = usage.get("prompt_tokens", usage.get("input_tokens"))
    tout = usage.get("completion_tokens", usage.get("output_tokens"))
    return {"purpose": rec.get("purpose"), "model": rec.get("model"), "started": agent_log.seconds(rec.get("started")),
            "seconds": rec.get("seconds"), "tokens_in": tin if isinstance(tin, int) else 0,
            "tokens_out": tout if isinstance(tout, int) else 0, "error": rec.get("error"),
            "job": rec.get("job") if is_object(rec.get("job")) else None}


def _belongs(call: Dict[str, Any], group: GroupId, channel: str, builds: List[Dict[str, Any]], checks: List[Dict[str, Any]]) -> bool:
    """Whether a model call was made for this agent: as its job says, else (a log from before
    jobs were named) by time -- within one of its builds, or one of its new-task checks."""
    job = call.get("job")
    if job:
        return job.get("gatherer") == group and (job.get("properties") or NO_OBJECT).get("channel") in (channel, None)
    t = call.get("started")
    if t is None:
        return False
    if call.get("purpose") == "boundary":
        return any(c["asked"] and c["asked"] - 1 <= t <= (c["decided"] or c["asked"]) + 1 for c in checks)
    return any(b["started"] and b["started"] - 1 <= t <= (b["finished"] or time.time()) + 1 for b in builds)


def _cost(model: Optional[str], tin: int, tout: int) -> Optional[float]:
    """The call's cost in USD by LiteLLM's price table, None when it has no price for the model."""
    if not model or "/" not in model or model.split("/", 1)[0] in ("codex", "claude-code"):
        return None
    os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")    # the price table it ships: no fetch
    os.environ.setdefault("LITELLM_LOG", "ERROR")
    try:
        import litellm
        a, b = litellm.cost_per_token(model=model, prompt_tokens=tin, completion_tokens=tout)
        return float(a) + float(b)
    except Exception:  # noqa: BLE001 - an unpriced model costs "unknown", not an error
        return None


def _llm_summary(calls: List[Dict[str, Any]]) -> Dict[str, Any]:
    by: Dict[str, Dict[str, Any]] = {}
    for c in calls:
        p = by.setdefault(c["purpose"] or "?", {"purpose": c["purpose"] or "?", "calls": 0, "tokens_in": 0,
                                                "tokens_out": 0, "seconds": 0.0, "errors": 0, "cost": 0.0,
                                                "unpriced": 0, "models": set()})
        p["calls"] += 1
        p["tokens_in"] += c["tokens_in"]
        p["tokens_out"] += c["tokens_out"]
        p["seconds"] += c["seconds"] or 0
        p["errors"] += 1 if c["error"] else 0
        p["models"].add(c["model"] or "?")
        cost = _cost(c["model"], c["tokens_in"], c["tokens_out"])
        if cost is None:
            p["unpriced"] += 1
        else:
            p["cost"] += cost
    rows: List[Dict[str, Any]] = [dict(p, models=sorted(p["models"]), seconds=round(p["seconds"], 1)) for p in by.values()]
    rows.sort(key=lambda p: -p["calls"])
    total = {k: sum(p[k] for p in rows) for k in ("calls", "tokens_in", "tokens_out", "errors", "cost", "unpriced")}
    return {"by_purpose": rows, "total": total,
            "calls": [{k: c[k] for k in ("purpose", "started", "seconds", "tokens_in", "tokens_out")} for c in calls]}
