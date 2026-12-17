"""Groups merged into another (groups.py's `merge`): each is gone from the platform -- its actors, folders and apps are
the other group's now -- while ag's own directory for it is kept (its config, the database it had before `ag home
merge`), as an actor of it may still run under it until it restarts. Kept in the agent layer's own database
(the store's db.py: agent.db), so every Lighthouse platform on this home leaves it out (groups.py's `group_names`). Table
`merged_groups`, one row per group merged:

    group_name  its name
    into_group  the group it was merged into
    at          when (ISO, UTC)"""

import sqlite3
from datetime import datetime, timezone
from typing import Dict

from lighthouse.agents import db as store
from lighthouse.agents.model.agent import GroupId

SCHEMA = """CREATE TABLE IF NOT EXISTS merged_groups (
    group_name TEXT PRIMARY KEY,
    into_group TEXT NOT NULL,
    at         TEXT NOT NULL
)"""
store.table("merged_groups", SCHEMA, merged=store.STAY)   # names a group merged away, kept so; a later merge leaves it


def stored() -> Dict[str, str]:
    """{group merged: the group it went into}, read-only: {} when none is."""
    with store.reading() as conn:
        if conn is None or not store.has(conn, "merged_groups"):
            return {}
        return {g: into for g, into in conn.execute("SELECT group_name, into_group FROM merged_groups")}


def add(conn: sqlite3.Connection, group: GroupId, into: str) -> None:
    """`group` kept as merged into `into`, on `conn` (the platform's database, in the caller's transaction, which
    made the table: store.transaction("merged_groups", ...))."""
    conn.execute("INSERT INTO merged_groups (group_name, into_group, at) VALUES (?, ?, ?) "
                 "ON CONFLICT (group_name) DO UPDATE SET into_group = excluded.into_group, at = excluded.at",
                 (group, into, datetime.now(timezone.utc).isoformat()))
