"""A coordinator agent's role record (DESIGN.md, "Step 22": organization's roles): a `role` record in its channel --
{role: "coordinator", reads, names, lead} -- which the policy reads to show it the groups it reads (proactive_context_manager's
`unseen`). A coordinator agent's channel is its group's like any actor's (DESIGN.md, "Step 26"): no longer `private`,
which the policy still honours in a record of before, until the agent service puts in the record of now.
The agent service puts it in (service/actors.py's Coordination: as one starts, and again whenever what it should say
changed); this module says what it should say, and what the channel holds (`_role_payload` and `_role_in` of the
coordination's actors.py until step 22.4a).

    ROLE                                 the record's type
    payload(row, scopes, titles)         what it should say now: its role; on its own (over several groups), the groups
                                         its scope covers whole, which it reads (`reads`), and their names where the
                                         user gave them others (`names`) -- `scopes()` every coordinator agent's
                                         scope, `titles()` the user's titles of groups, asked only for one on its own
    ordinary(row)                        what it says once the agent is a coordinator agent no more (AgentAPI's
                                         `set_role`): {role: null}, and, on its own, that it reads no group
    recorded(group, channel)             the latest the channel holds, as the log keeps it; None for none (or not read)
    led(group, channel)                  whether that one says `lead`: a coordinator agent made so while it ran

A coordinator agent made so while it ran (`set_role`, DESIGN.md "Step 26": a lead, over its subagents' folder) says
`lead`: true -- what the agent service adds to `payload`'s, and what tells its launches to tell it nothing of its role
(service/guide.py's `instructions`), as nothing at launch changes for it.
"""

import sqlite3
from typing import Any, Callable, Dict, Optional

from lighthouse.agents import db as store
from lighthouse.agents import log as agent_log
from lighthouse.agents.model import event_types
from lighthouse.agents.model.agent import Agent, GroupId
from lighthouse.agents.organization import members
from lighthouse.agents.organization.reach import COORDINATOR
from lighthouse.agents.organization.scopes import Scopes, alone

ROLE = event_types.ROLE                     # the record that says a channel is a coordinator agent's
LEAD = "lead"                               # its key that says it was made one while it ran (module doc)


def payload(row: Agent, scopes: Callable[[], Scopes], titles: Callable[[], Dict[str, str]]) -> Dict[str, Any]:
    """The role record a coordinator agent's channel should hold now (module doc)."""
    said: Dict[str, Any] = {"role": COORDINATOR}
    if alone(row.group):
        reads = scopes().groups_read(row.id, members.group_names())
        said["reads"] = reads
        named = titles()
        names = {g: named[g] for g in reads if named.get(g) and named[g] != g}
        if names:
            said["names"] = names
    return said


def ordinary(row: Agent) -> Dict[str, Any]:
    """The role record of an agent that is a coordinator agent no more (module doc): no role; on its own, no group read
    (so a policy that showed it the groups it read sees the change)."""
    said: Dict[str, Any] = {"role": None}
    if alone(row.group):
        said["reads"] = []
    return said


def led(group: GroupId, channel: str) -> bool:
    """Whether the channel's latest role record says it is a coordinator agent made so while it ran (LEAD)."""
    got = recorded(group, channel)
    return bool(got and got.get("role") == COORDINATOR and got.get(LEAD))


def recorded(group: GroupId, channel: str) -> Optional[Dict[str, Any]]:
    """The latest `role` record's payload in the channel, as the log keeps it; None for none (or not read)."""
    conn = store.group_db(members.runs_under(group))
    if conn is None:
        return None
    try:
        row = conn.execute(f"SELECT e.payload_json FROM events e JOIN event_types t ON t.event_type_id = e.event_type_id "
                           f"WHERE t.name = ? AND ifnull(e.{agent_log.CHANNEL}, '') = ? ORDER BY e.row_id DESC LIMIT 1",
                           (ROLE, channel)).fetchone()
    except sqlite3.Error:
        return None
    finally:
        conn.close()
    got = agent_log.parsed(row[0]) if row else None
    return got if isinstance(got, dict) else None
