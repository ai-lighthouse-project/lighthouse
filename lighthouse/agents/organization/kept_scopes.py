"""The coordinator agents' scopes, their one owner: table `scopes` of the agent layer's database (db.py), one row per
coordinator agent whose scope the application set (AgentAPI's `set_scope`), typed in and out (the model's Scope):

    agent       the coordinator agent's id
    every       1: every agent of the home's groups, now and later (Scope's `all`)
    groups      the groups it covers whole, now and later: a JSON list of their names
    agents      the agents it covers besides: a JSON list of their ids
    label       the application's name for it, which agents are told
    at          when it was set (epoch seconds)

A coordinator agent with no row has none set: it covers nothing. Set again whole each time (`put`): a repeat changes
nothing but `at`. An agent forgotten (agents.py's `discard`) takes its row with it (`forget`); one made an ordinary
agent again (AgentAPI's `set_role`), too (`drop`). Nothing else reads or
writes this table: the agent layer asks these calls."""

import json
import sqlite3
import time
from typing import Any, Dict, List, Optional, cast

from lighthouse.agents.model.scope import Scope

from lighthouse.agents import db

TABLE = "scopes"
SCHEMA = """CREATE TABLE IF NOT EXISTS scopes (
    agent   TEXT PRIMARY KEY,
    every   INTEGER NOT NULL DEFAULT 0,
    groups  TEXT NOT NULL DEFAULT '[]',
    agents  TEXT NOT NULL DEFAULT '[]',
    label   TEXT NOT NULL DEFAULT '',
    at      REAL NOT NULL
)"""
db.table(TABLE, SCHEMA)


def _scope(every: Any, groups: Any, agents: Any, label: Any) -> Scope:
    def names(raw: Any) -> List[str]:
        try:
            got: Any = json.loads(raw or "[]")
        except ValueError:
            return []
        return [str(x) for x in cast(List[Any], got)] if isinstance(got, list) else []
    return Scope(all=bool(every), groups=names(groups), agents=names(agents), label=str(label or ""))


def put(agent: str, scope: Scope) -> bool:
    """The coordinator agent `agent`'s scope from now on: `scope`, whole -> whether it differs from the one it had."""
    row = (1 if scope.all else 0, json.dumps(list(dict.fromkeys(scope.groups))),
           json.dumps(list(dict.fromkeys(scope.agents))), scope.label or "")
    with db.transaction(TABLE) as conn:
        had = conn.execute("SELECT every, groups, agents, label FROM scopes WHERE agent = ?", (agent,)).fetchone()
        conn.execute("INSERT INTO scopes (agent, every, groups, agents, label, at) VALUES (?, ?, ?, ?, ?, ?) "
                     "ON CONFLICT (agent) DO UPDATE SET every = excluded.every, groups = excluded.groups, "
                     "agents = excluded.agents, label = excluded.label, at = excluded.at", (agent, *row, time.time()))
    return had is None or tuple(had) != row


def get(agent: str) -> Optional[Scope]:
    """The coordinator agent's scope; None: none set."""
    return every().get(agent)


def every() -> Dict[str, Scope]:
    """{coordinator agent: its scope}, of those set: {} while none is (no table)."""
    with db.reading() as conn:
        if conn is None or not db.has(conn, TABLE):
            return {}
        return {agent: _scope(*rest) for agent, *rest in
                conn.execute("SELECT agent, every, groups, agents, label FROM scopes")}


def drop(agent: str) -> bool:
    """The agent's scope gone (a coordinator agent no more) -> whether it had one."""
    with db.transaction(TABLE) as conn:
        return conn.execute("DELETE FROM scopes WHERE agent = ?", (agent,)).rowcount > 0


def forget(conn: sqlite3.Connection, agent: str) -> None:
    """In `conn`'s transaction: the agent's scope gone (it is)."""
    if db.has(conn, TABLE):
        conn.execute("DELETE FROM scopes WHERE agent = ?", (agent,))
