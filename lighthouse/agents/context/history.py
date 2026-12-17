"""What the context side keeps of a group's history, read back (its `tasks`, `reads` and `read_items` ops,
lighthouse/agents/protocols/context.json): the tasks the policy segmented each agent's history into and its builds; each
agent's reads -- each one's sizes, its rebuilds, its preamble -- with its boundary checks and every token it was sent
by kind; what one read put in the context, item by item. The SQL of the context side's own tables (`tasks`, `_builds`,
`_boundaries`, `_reads`, `_stays`, `_made_items`, `_preambles`), moved here from the view
(lighthouse/agents/knowledge/history/tasks.py, reads.py), which reads it through these functions until it asks the service
(step 22.4). Nothing here writes anything.

    tasks(group, agent, channels)   {tasks, builds} (the `tasks` op)
    reads(group, channel)           {reads, tasks, builds, checks, usage} (the `reads` op)
    read_items(group, read_id)      {read_id, found, cut, at, basis, real_tokens, items, preamble} (the `read_items` op)
    tasks_of / builds_of / reads_of / items_of / preambles / sent_by_read   the same, of a connection open

A REBUILD is a read whose context comes from another build than the agent's read before it: the condensed history was
replaced. A database written before a column existed reads as None there.
"""

import json
import os
import sqlite3
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple, cast

from lighthouse.agents import log as agent_log

CHANNEL = agent_log.CHANNEL
TIMEOUT = 8.0

#: The agent's own events, verbatim: since the cut of the build the read was made from (all of them before any build),
#: and those kept from before it (its preamble, the pinned rows).
RECENT, KEPT = "Recent history", "Kept from before the cut"
#: What the harness sent besides its messages (its system prompt, its tools), as it stated them.
PREAMBLE = "Harness preamble"
#: The context manager's own items by name, as a read's breakdown groups them; any other name is a section of its own.
AG_KINDS = {"environment_update": "File-change notices", "parallel_request": "Other agents' requests",
            "context_stream": "Stream messages", "gatherer_guide": "Gatherer guide"}
AG_SECTIONS = "ag's sections"

_USAGE: Dict[Tuple[Any, ...], Tuple[Any, Dict[str, Any]]] = {}   # (database, channel) -> (its last read, its usage):
#                                                                   reads only add up


def connect(*, channel: Optional[str] = None, read_id: Optional[int] = None) -> Optional[sqlite3.Connection]:
    """The log, read only, the context side's database attached (core's query library's `connect`); None while there
    is none."""
    from lighthouse.core import home
    from lighthouse.core.log import query
    from .store import owner, paths
    if home.copied(paths.home()):
        pair = owner.seed(paths.home())
        if read_id is not None:
            from contextlib import closing
            with closing(owner.readonly(pair / "context.db")) as state:
                found = state.execute("SELECT 1 FROM _reads WHERE read_id=?", (read_id,)).fetchone()
            if not found:
                # A caller can still hold a server read handle from before the cutover.
                return query.connect(home.log_db(paths.home()), TIMEOUT)
        return query.connect(str(pair / "log.db"), TIMEOUT, context=str(pair / "context.db"))
    path = home.home_db()
    if not os.path.exists(path):
        return None
    return query.connect(path, TIMEOUT)


def _which(agent: Optional[str], channels: Optional[List[str]], column: str) -> Tuple[str, List[Any]]:
    """(" AND ...", its args): the named agent's rows alone; else those of `channels`; with neither, every channel's."""
    if agent is not None:
        return f" AND ifnull({column}, '') = ?", [agent]
    if channels is None:
        return "", []
    return f" AND ifnull({column}, '') IN ({', '.join('?' * len(channels))})", sorted(channels)


# -------------------------------------------------------------------------------------------- tasks and builds


def tasks_of(conn: sqlite3.Connection, agent: Optional[str], channels: Optional[List[str]] = None
             ) -> List[Dict[str, Any]]:
    """The tasks of the agent (of `channels` with none; every channel's with neither), by channel and index."""
    if "tasks" not in agent_log.tables(conn):
        return []
    which, args = _which(agent, channels, "channel_key")
    where = f"WHERE 1{which}" if which else ""
    return [{"channel": r["channel_key"], "index": r["task_index"], "name": r["name"], "description": r["description"],
             "first_row": r["first_row"], "last_row": r["last_row"], "tokens": r["tokens"]}
            for r in conn.execute(f"SELECT channel_key, task_index, name, description, first_row, last_row, tokens "
                                  f"FROM tasks {where} ORDER BY channel_key, task_index", args)]


def builds_of(conn: sqlite3.Connection, agent: Optional[str], channels: Optional[List[str]] = None
              ) -> Dict[str, Dict[str, Any]]:
    """Each agent's latest build of its own and its user messages since (a join is no build of its own)."""
    tables = agent_log.tables(conn)
    which, args = _which(agent, channels, f"e.{CHANNEL}")
    where = f"WHERE e.{CHANNEL} IS NOT NULL{which}"
    cols: Set[str] = agent_log.columns(conn, "_builds") if "_builds" in tables else set()
    own = "WHERE coalesce(reason, '') != 'join'" if "reason" in cols else ""
    through = dict(conn.execute(f"SELECT channel_key, max(through_row) FROM _builds {own} GROUP BY channel_key")) \
        if "_builds" in tables else {}
    out: Dict[str, Dict[str, Any]] = {}
    for ch, row_id in conn.execute(
            f"SELECT e.{CHANNEL}, e.row_id FROM events e JOIN event_types t ON t.event_type_id = e.event_type_id "
            f"{where} AND t.name = 'user_message'", args):
        o = out.setdefault(ch, {"since": 0})
        o["since"] += row_id > (through.get(ch) or 0)
    if "_builds" in tables:
        for r in conn.execute(f"SELECT channel_key, build_id, status, started_at, finished_at, error"
                              f"{', reason' if 'reason' in cols else ''} FROM _builds WHERE build_id IN "
                              f"(SELECT max(build_id) FROM _builds {own} GROUP BY channel_key)"):
            if r["channel_key"] in out:
                out[r["channel_key"]].update(build_id=r["build_id"], status=r["status"],
                                             started=agent_log.seconds(r["started_at"]),
                                             finished=agent_log.seconds(r["finished_at"]), error=r["error"],
                                             reason=r["reason"] if "reason" in cols else None)
    return out


def tasks(group: str, agent: Optional[str] = None, channels: Optional[List[str]] = None) -> Dict[str, Any]:
    """{tasks, builds} (module doc); none of either for a group with nothing stored."""
    conn = connect()
    if conn is None:
        return {"tasks": [], "builds": {}}
    try:
        if not agent_log.channels_kept(conn):
            return {"tasks": [], "builds": {}}
        return {"tasks": tasks_of(conn, agent, channels), "builds": builds_of(conn, agent, channels)}
    finally:
        conn.close()


# -------------------------------------------------------------------------------------------- an agent's reads


def _channel_items(tables: Set[Any]) -> str:
    """SQL, a subquery over `:channel`, for the items every read of a channel returned: (read_id, position, row_id,
    made_id). The context side keeps them as stays (each item's run through its context's reads: those with the same
    properties), and the stays that span a read are its items; a file from before stays keeps one row per item
    (`_read_items` a table) until the context side next opens it (store/schema.py's `to_stays`)."""
    channel = f"ifnull(r.{CHANNEL}, '') = :channel"
    if "_read_items" in tables:                     # a table: not moved to stays yet
        return f"(SELECT i.read_id, i.position, i.row_id, i.made_id FROM _read_items i JOIN _reads r ON r.read_id = i.read_id AND {channel})"
    return ("(SELECT r.read_id, s.position, s.row_id, s.made_id FROM _reads r JOIN _stays s ON s.context_id = r.context_id "
            f"AND s.from_read <= r.read_id AND (s.to_read IS NULL OR s.to_read >= r.read_id) WHERE {channel})")


#: Each read's sum from the stays without listing any read's items: a stay adds its item's size at the read it
#: came in at and takes it off after the last read it was in; each read's sum is what has been added up to it, in
#: its context.
SENT_BY_STAYS = f"""
WITH r AS (SELECT read_id, context_id, lead(read_id) OVER (PARTITION BY context_id ORDER BY read_id) AS nxt
           FROM _reads WHERE ifnull({CHANNEL}, '') = :channel),
s AS (SELECT s.from_read, s.to_read, coalesce(e.tokens, m.tokens, 0) AS tok FROM _stays s
      LEFT JOIN events e ON e.row_id = s.row_id LEFT JOIN _made_items m ON m.made_id = s.made_id
      WHERE s.context_id IN (SELECT context_id FROM r)),
d AS (SELECT from_read AS at, tok FROM s UNION ALL SELECT r.nxt, -s.tok FROM s JOIN r ON r.read_id = s.to_read
      WHERE r.nxt IS NOT NULL),
g AS (SELECT at, sum(tok) AS t FROM d GROUP BY at)
SELECT r.read_id, sum(coalesce(g.t, 0)) OVER (PARTITION BY r.context_id ORDER BY r.read_id) FROM r LEFT JOIN g ON g.at = r.read_id"""


def sent_by_read(conn: sqlite3.Connection, channel: str, tables: Set[Any]) -> Dict[int, int]:
    """{read_id: the context side's count of all it returned} for each read of the channel, by the sizes stored now."""
    if "_stays" in tables and "_read_items" not in tables:
        return dict(conn.execute(SENT_BY_STAYS, {"channel": channel}))
    return dict(conn.execute(
        f"SELECT i.read_id, coalesce(sum(e.tokens), 0) + coalesce(sum(m.tokens), 0) FROM {_channel_items(tables)} i "
        "LEFT JOIN events e ON e.row_id = i.row_id LEFT JOIN _made_items m ON m.made_id = i.made_id GROUP BY i.read_id",
        {"channel": channel}))


def preamble_ids(raw: Any) -> List[int]:
    try:
        ids: Any = json.loads(raw) if raw else []
    except ValueError:
        return []
    return [i for i in cast(List[Any], ids) if isinstance(i, int)] if isinstance(ids, list) else []


def preambles(conn: sqlite3.Connection, ids: Iterable[int]) -> Dict[int, Dict[str, Any]]:
    """The _preambles with these ids: {id: {name, text, tokens}}; {} in a file from before them."""
    ids = sorted(set(ids))
    if not ids or "_preambles" not in agent_log.tables(conn):
        return {}
    rows = conn.execute(f"SELECT preamble_id, name, text, tokens FROM _preambles WHERE preamble_id IN ({', '.join('?' * len(ids))})", ids)
    return {r[0]: {"name": r[1], "text": r[2], "tokens": r[3] or 0} for r in rows}


def usage_of(conn: sqlite3.Connection, channel: str, tables: Set[Any]) -> Dict[str, Any]:
    """Every item every read of the channel sent, added up by kind and name -- each message counted once per call it
    went in -- with the harness's preamble of each call (PREAMBLE): {tokens, entries: [{group, name, items, tokens}],
    not_counted}, the groups as `items_of` names them (an event before its read's cut is KEPT, after it RECENT);
    `not_counted` is what the provider counted beyond them, over the calls it counted. Kept until the channel's next
    read: a long agent's sum is a scan of every read."""
    path = next((r[2] for r in conn.execute("PRAGMA database_list") if r[1] == "main"), "")
    last = conn.execute(f"SELECT max(read_id) FROM _reads WHERE ifnull({CHANNEL}, '') = ?", (channel,)).fetchone()[0]
    kept = _USAGE.get((path, channel))
    if kept and kept[0] == last:
        return dict(kept[1])
    cut = ("LEFT JOIN _builds b ON b.build_id = CAST(r.basis AS INTEGER) " if "_builds" in tables else "")
    since = "b.open_from_row IS NULL OR i.row_id >= b.open_from_row" if cut else "1"
    rows = conn.execute(
        f"SELECT CASE WHEN i.row_id IS NULL THEN 'made' WHEN {since} THEN 'recent' ELSE 'kept' END AS kind, "
        "coalesce(t.name, m.name, '?') AS item, count(*) AS n, sum(coalesce(e.tokens, m.tokens, 0)) AS tok "
        f"FROM {_channel_items(tables)} i JOIN _reads r ON r.read_id = i.read_id {cut}"
        "LEFT JOIN events e ON e.row_id = i.row_id LEFT JOIN event_types t ON t.event_type_id = e.event_type_id "
        "LEFT JOIN _made_items m ON m.made_id = i.made_id GROUP BY 1, 2", {"channel": channel}).fetchall()
    entries: List[Dict[str, Any]] = [{"group": RECENT if r["kind"] == "recent" else KEPT if r["kind"] == "kept"
                                      else AG_KINDS.get(r["item"], AG_SECTIONS), "name": r["item"], "items": r["n"],
                                      "tokens": r["tok"] or 0}
                                     for r in rows]
    cols = agent_log.columns(conn, "_reads")
    pre = "preamble_json" if "preamble_json" in cols else "NULL"
    real = "real_tokens" if "real_tokens" in cols else "NULL"
    per_read = conn.execute(f"SELECT read_id, {pre}, {real} FROM _reads WHERE ifnull({CHANNEL}, '') = ?", (channel,)).fetchall()
    ids = {r[0]: preamble_ids(r[1]) for r in per_read}
    known = preambles(conn, [i for v in ids.values() for i in v])
    by_name: Dict[str, Dict[str, Any]] = {}
    for v in ids.values():
        for i in v:
            if i in known:
                e = by_name.setdefault(known[i]["name"], {"group": PREAMBLE, "name": known[i]["name"], "items": 0, "tokens": 0})
                e["items"] += 1
                e["tokens"] += known[i]["tokens"]
    entries += list(by_name.values())
    sent = sent_by_read(conn, channel, tables)
    not_counted = sum(max(0, r[2] - sent.get(r[0], 0) - sum(known[i]["tokens"] for i in ids[r[0]] if i in known))
                      for r in per_read if r[2])
    usage: Dict[str, Any] = {"tokens": sum(e["tokens"] for e in entries), "entries": entries, "not_counted": not_counted}
    _USAGE[(path, channel)] = (last, usage)
    return dict(usage)


def reads_of(conn: sqlite3.Connection, channel: str) -> Dict[str, Any]:
    """{reads, tasks, builds, checks, usage} of one agent (module doc), of a database open."""
    tables, read_cols = agent_log.tables(conn), agent_log.columns(conn, "_reads")
    sizes = [c for c in ("est_tokens", "real_tokens", "limit_tokens") if c in read_cols]
    recorded = "sent_tokens" if "sent_tokens" in read_cols else "NULL"
    reads: List[Dict[str, Any]] = []
    for r in conn.execute(f"SELECT read_id, read_at, row_id, basis{''.join(', ' + c for c in sizes)}, "
                          f"{recorded} AS recorded FROM _reads WHERE ifnull({CHANNEL}, '') = ? ORDER BY read_id",
                          (channel,)):
        reads.append({"read_id": r["read_id"], "at": agent_log.seconds(r["read_at"]), "row_id": r["row_id"],
                      "basis": r["basis"], "recorded_tokens": r["recorded"],
                      **{k: (r[k] if k in sizes else None) for k in ("est_tokens", "real_tokens", "limit_tokens")}})
    found_tasks: List[Dict[str, Any]] = []
    if "tasks" in tables:
        times = dict(conn.execute(f"SELECT row_id, inserted_at FROM events WHERE ifnull({CHANNEL}, '') = ?", (channel,)))
        for r in conn.execute("SELECT task_index, name, description, first_row, last_row, tokens FROM tasks "
                              "WHERE channel_key = ? ORDER BY task_index", (channel,)):
            found_tasks.append({"index": r["task_index"], "name": r["name"], "description": r["description"],
                                "first_row": r["first_row"], "last_row": r["last_row"], "tokens": r["tokens"],
                                "started": agent_log.seconds(times.get(r["first_row"])),
                                "ended": agent_log.seconds(times.get(r["last_row"]))})
    sent = sent_by_read(conn, channel, tables)     # the count of all it sent: what each read returned, added up
    pre = dict(conn.execute(f"SELECT read_id, preamble_json FROM _reads WHERE ifnull({CHANNEL}, '') = ?", (channel,))) \
        if "preamble_json" in read_cols else {}
    known = preambles(conn, [i for raw in pre.values() for i in preamble_ids(raw)])
    for r in reads:
        r["sent_tokens"] = sent.get(r["read_id"])
        ids = preamble_ids(pre.get(r["read_id"]))
        # the harness's preamble the call stated (None: none recorded -- a call from before it was kept)
        r["preamble_tokens"] = sum(known[i]["tokens"] for i in ids if i in known) if ids else None
    starts = sorted(t["started"] for t in found_tasks if t["started"] is not None)
    for i, r in enumerate(reads):          # the tasks begun by then (a read may answer an older event)
        r["tasks"] = sum(1 for s in starts if r["at"] is not None and s <= r["at"])
        r["rebuild"] = i > 0 and r["basis"] != reads[i - 1]["basis"]
    builds: List[Dict[str, Any]] = []
    if "_builds" in tables:
        cols = agent_log.columns(conn, "_builds")
        for r in conn.execute(f"SELECT build_id, status, started_at, finished_at, through_row, error"
                              f"{', reason' if 'reason' in cols else ''} FROM _builds WHERE channel_key = ? "
                              f"ORDER BY build_id", (channel,)):
            builds.append({"build_id": r["build_id"], "status": r["status"],
                           "started": agent_log.seconds(r["started_at"]),
                           "finished": agent_log.seconds(r["finished_at"]), "through_row": r["through_row"],
                           "error": r["error"], "reason": r["reason"] if "reason" in cols else None})
    checks: List[Dict[str, Any]] = []
    if "_boundaries" in tables:
        for r in conn.execute("SELECT row_id, asked_at, decided_at, new_task, why FROM _boundaries "
                              "WHERE channel_key = ? ORDER BY row_id", (channel,)):
            checks.append({"row_id": r["row_id"], "asked": agent_log.seconds(r["asked_at"]),
                           "decided": agent_log.seconds(r["decided_at"]),
                           "new_task": bool(r["new_task"]) if r["new_task"] is not None else None, "why": r["why"]})
    usage = usage_of(conn, channel, tables)
    usage.update(calls=len(reads), real_tokens=sum(r["real_tokens"] or 0 for r in reads),
                 real_calls=sum(1 for r in reads if r["real_tokens"]))
    return {"reads": reads, "tasks": found_tasks, "builds": builds, "checks": checks, "usage": usage}


def reads(group: str, channel: str) -> Dict[str, Any]:
    """{reads, tasks, builds, checks, usage} (module doc); an error for a home with nothing stored."""
    conn = connect(channel=channel)
    if conn is None:
        return {"error": f"no database for gatherer {group!r}", "reads": [], "tasks": [], "builds": [], "checks": [],
                "usage": {}}
    try:
        if not agent_log.channels_kept(conn):
            return {**agent_log.NOTHING_YET, "reads": [], "tasks": [], "builds": [], "checks": [], "usage": {}}
        return reads_of(conn, channel)
    finally:
        conn.close()


# -------------------------------------------------------------------------------------------- what a read held


def items_of(conn: sqlite3.Connection, read_id: int) -> Tuple[Any, Any, List[Dict[str, Any]]]:
    """(the read's row, the cut of its build or None, its items in order): each item's place, group (RECENT / KEPT for
    the agent's own events, AG_KINDS or AG_SECTIONS for the context manager's), name (the event type, or the made
    item's name), size (the manager's own count), the event row or made item it is, and its whole text (an event's
    readable text, else its payload; a made item's text)."""
    meta = conn.execute("SELECT * FROM _reads WHERE read_id = ?", (read_id,)).fetchone()
    cut = None                           # where the build the read was made from cut the history
    if meta is not None and meta["basis"] and str(meta["basis"]).isdigit() and "_builds" in agent_log.tables(conn):
        found = conn.execute("SELECT open_from_row FROM _builds WHERE build_id = ?", (int(meta["basis"]),)).fetchone()
        cut = found[0] if found else None
    rows = conn.execute(
        "SELECT i.position, i.row_id, i.made_id, t.name AS type, e.tokens AS etok, e.text AS etext, "
        "e.payload_json AS payload, e.inserted_at AS at, m.name AS made, m.tokens AS mtok, m.item_json AS item "
        "FROM _read_items i LEFT JOIN events e ON e.row_id = i.row_id "
        "LEFT JOIN event_types t ON t.event_type_id = e.event_type_id "
        "LEFT JOIN _made_items m ON m.made_id = i.made_id WHERE i.read_id = ? ORDER BY i.position",
        (read_id,)).fetchall()
    items: List[Dict[str, Any]] = []
    for r in rows:
        if r["row_id"] is not None:              # the agent's own, verbatim
            group = RECENT if cut is None or r["row_id"] >= cut else KEPT
            name, tokens = r["type"] or "?", r["etok"] or 0
            text = r["etext"] if r["etext"] else agent_log.readable(r["payload"])
        else:
            name, tokens = r["made"] or "?", r["mtok"] or 0
            group = AG_KINDS.get(name, AG_SECTIONS)
            try:
                made: Any = json.loads(r["item"]) if r["item"] else {}
            except ValueError:
                made = {}
            said = cast(Dict[str, Any], made).get("text") if isinstance(made, dict) else None
            text = said if isinstance(said, str) else r["item"]
        items.append({"position": r["position"], "group": group, "name": name, "tokens": tokens,
                      "row_id": r["row_id"], "made_id": r["made_id"], "at": agent_log.seconds(r["at"]),
                      "text": text or ""})
    return meta, cut, items


def preamble_of(conn: sqlite3.Connection, meta: Any) -> List[Dict[str, Any]]:
    """The harness's preamble read `meta` stated, as items (group PREAMBLE), in order."""
    ids = preamble_ids(meta["preamble_json"]) if meta is not None and "preamble_json" in meta.keys() else []
    known = preambles(conn, ids)
    return [{"position": None, "group": PREAMBLE, "name": known[i]["name"], "tokens": known[i]["tokens"],
             "row_id": None, "made_id": None, "at": None, "text": known[i]["text"]} for i in ids if i in known]


def read_items(group: str, read_id: int) -> Dict[str, Any]:
    """What read `read_id` put in the context (module doc); its whole text."""
    conn = connect(read_id=read_id)
    if conn is None:
        return {"error": f"no database for gatherer {group!r}", "read_id": read_id, "found": False, "cut": None,
                "at": None, "basis": None, "real_tokens": None, "items": [], "preamble": []}
    try:
        meta, cut, items = items_of(conn, read_id)
        real = meta["real_tokens"] if meta is not None and "real_tokens" in meta.keys() else None
        return {"read_id": read_id, "found": meta is not None, "cut": cut,
                "at": agent_log.seconds(meta["read_at"]) if meta is not None else None,
                "basis": meta["basis"] if meta is not None else None, "real_tokens": real, "items": items,
                "preamble": preamble_of(conn, meta)}
    finally:
        conn.close()
