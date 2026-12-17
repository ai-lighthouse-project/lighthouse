"""Authoritative tree update for a copied client's deferred Launcher placement."""

import json
import sqlite3
from datetime import datetime, timezone
from typing import Any, Dict, List

from lighthouse.core.db import scope


def place(conn: sqlite3.Connection, roster: Dict[str, Any], copy: str, actor: str, created: str,
          group: str, folder: str) -> str:
    """Validate and place under the caller's DB transaction and registration lock."""
    registered = [entry for entry in roster["instances"].values() if entry.get("copy") == copy]
    listed = roster["copies"].get(copy)
    if not listed or len(registered) != 1:
        return "declined"
    allowed = scope.scope_of(listed)
    if allowed is not None and group not in allowed:
        return "declined"
    # The instance over the copy: the one registered at the home the server's list gives it. Its id need not be the
    # copy's (a full client runs over a replica made for another client, such as a standby's copy); none there, or
    # more than one, declined.
    home = registered[0].get("home")
    owners = conn.execute("SELECT id FROM agency.instances WHERE home=?", (home,)).fetchall() if home else []
    if len(owners) != 1:
        return "declined"
    instance = owners[0][0]

    row = conn.execute(
        "SELECT instance, created_at, machine, started_as, group_name, role FROM agency.sessions WHERE session_id=?",
        (actor,)).fetchone()
    if row is None:
        if conn.execute("SELECT 1 FROM agency.sqlite_master WHERE type='table' AND name='session_discards'").fetchone():
            if conn.execute("SELECT 1 FROM agency.session_discards WHERE session_id=? AND instance=?",
                            (actor, instance)).fetchone():
                return "declined"
        return "waiting"
    if row[:3] != (instance, created, None) or row[5]:
        return "declined"
    effective = row[4]
    for channel in (actor, row[3]):
        if not channel:
            continue
        event = conn.execute(
            "SELECT payload_json FROM history.events WHERE ifnull(p_channel, '')=? AND event_type_id="
            "(SELECT event_type_id FROM history.event_types WHERE name='group') ORDER BY row_id DESC LIMIT 1",
            (channel,)).fetchone()
        if event is not None:
            try:
                effective = json.loads(event[0]).get("group")
            except (TypeError, ValueError, AttributeError):
                return "declined"
            break
    if effective != group:
        return "declined"

    exists = conn.execute("SELECT 1 FROM main.sqlite_master WHERE type='table' AND name=?", ("actor_placements",))
    if conn.execute("SELECT 1 FROM main.items WHERE item IN (?, ?)", (actor, row[3])).fetchone() or (
            exists.fetchone() and conn.execute("SELECT 1 FROM main.actor_placements WHERE actor IN (?, ?)",
                                              (actor, row[3])).fetchone()):
        return "placed"
    if conn.execute("SELECT 1 FROM main.untie_pending").fetchone():
        return "waiting"
    if allowed is not None:
        scope.prepare(conn, scope.channels(conn, conn, allowed), allowed)
        visible = scope.keep("lighthouse.db")["nodes"]
        assert visible is not None
        if conn.execute(f"SELECT 1 FROM main.nodes WHERE id=? AND ({scope.condition(visible)})",
                        (folder,)).fetchone() is None:
            return "declined"

    chain: List[Any] = []
    at = folder
    while at is not None and at not in chain:
        parent = conn.execute("SELECT parent,grp FROM main.nodes WHERE id=? AND kind='folder'", (at,)).fetchone()
        if parent is None or (allowed is not None and parent[1] is not None and parent[1] not in allowed):
            return "declined"
        chain.append(at)
        at = parent[0]
    if at is not None:
        return "declined"

    now = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    conn.execute("CREATE TABLE IF NOT EXISTS main.actor_placements (actor TEXT PRIMARY KEY)")
    conn.execute("CREATE TABLE IF NOT EXISTS main.touched (group_name TEXT NOT NULL, item TEXT NOT NULL, "
                 "at TEXT NOT NULL, PRIMARY KEY (group_name,item))")
    conn.execute("INSERT INTO main.actor_placements (actor) VALUES (?)", (actor,))
    conn.execute("INSERT INTO main.items (item,node,at) VALUES (?,?,?)", (actor, folder, now))
    conn.executemany("UPDATE main.nodes SET closed=NULL WHERE id=? AND closed IS NOT NULL", [(key,) for key in chain])
    conn.executemany("INSERT OR IGNORE INTO main.touched (group_name,item,at) VALUES (?,?,?)",
                     [(group, actor, now), ("", folder, now)])
    return "filed"
