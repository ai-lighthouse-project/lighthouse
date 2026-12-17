"""What ag's context made of a group's history (the view, DESIGN.md "Step 19b"): the tasks it segmented each agent's
history into, and each agent's latest build of its own history -- facts of the context's own tables (`tasks`,
`_builds`), read by the context side's own SQL (lighthouse/agents/context/history.py: what its `tasks` op answers, which
the view asks from step 22.4), the group's agents the view's to say.

    tasks(group, agent)   {tasks, builds}: every task of the group's agents (the agent's alone, with one) --
                          {channel, index, name, description, first_row, last_row, tokens}, by agent and index -- and
                          each agent's latest build of its own -- {build_id, status, reason, started, finished, error}
                          -- with how many user messages it has after the last row those went through (`since`). A
                          join is no build of its own: it ranks the other agents' tasks, and splits nothing of the
                          agent's own. A group with no database, or none stored yet: none of either.
"""

import sqlite3
from typing import Any, Dict, List, Optional

from lighthouse.agents.context import history
from lighthouse.agents import log as agent_log
from lighthouse.agents import db as store
from lighthouse.agents.model.agent import GroupId

from lighthouse.agents.knowledge.agents import placement


def _channels(conn: sqlite3.Connection, group: GroupId, agent: Optional[str]) -> Optional[List[str]]:
    """The group's agents, where no agent is named and the home keeps every group in one database; None: every
    channel."""
    if agent is not None:
        return None
    mine = placement.members(conn, group)
    return sorted(mine) if mine is not None else None


def of(conn: sqlite3.Connection, group: GroupId, agent: Optional[str]) -> List[Dict[str, Any]]:
    """The tasks (module doc), of a database open."""
    return history.tasks_of(conn, agent, _channels(conn, group, agent))


def builds(conn: sqlite3.Connection, group: GroupId, agent: Optional[str]) -> Dict[str, Dict[str, Any]]:
    """Each agent's latest build and its user messages since (module doc), of a database open."""
    return history.builds_of(conn, agent, _channels(conn, group, agent))


def tasks(group: GroupId, agent: Optional[str] = None) -> Dict[str, Any]:
    """{tasks, builds} (module doc)."""
    conn = store.group_db(group)
    if conn is None:
        return {"tasks": [], "builds": {}}
    try:
        if not agent_log.channels_kept(conn):
            return {"tasks": [], "builds": {}}
        channels = _channels(conn, group, agent)
        return {"tasks": history.tasks_of(conn, agent, channels), "builds": history.builds_of(conn, agent, channels)}
    finally:
        conn.close()
