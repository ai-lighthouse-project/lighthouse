"""What a copy of the server's databases holds (DESIGN.md, step 45, R2): its scope, the server's copies.json's word for
it -- "whole", or {"groups": [...]}, by group (the default: an instance on another machine holds its groups' data
alone; copying every group to a machine is the user's call, 2026-12-10). Standard library and galaxia.core alone.

BY GROUP. The copy's channels: each channel whose latest `group` record in the log names one of its groups -- or,
with none yet, whose agents.db row was started in one (the agent layer's rule, organization/members.py and runtime's
agents.py). Each table of each database has a rule (RULES): a condition on its rows, written with {channels} and
{groups} (the temp tables the service fills: `prepare`); None, every row (structure, bookkeeping, no one's words);
NOTHING, no row; a table with no rule is not copied (made, empty: said once by the service). An event is kept where its
channel is the copy's, or, with none, where it is of the list's structure of the copy's groups (SHARED_EVENTS): an app
instance's opening, closing and move, where the instance was opened in one of its groups or moved into one; a folder's,
where the folder is one of its groups' -- an app's call, a message sent, an environment's update, with no channel, are
not. Nothing of another group's goes to the machine (the user's VM, 2026-12-10: a copy of one group carried every
group's app titles, folder names, grants and settings files before): of galaxia.db's tree, the copy's groups' nodes and
the plain folders on the way to its own things, the items of its channels or in its groups' nodes; its agents' grants,
coordinators' and leads' rows and apps' own agents; of agents.db's shared settings, config.toml's shared keys and its
groups' files. A row kept because another refers to it: a preamble, by a read kept; the folders an item kept is in
(`DEPENDS`, `referred`). A channel that joins the copy's groups: its rows sent
whole with the next answer (`joined`), its earlier events with them while they are few (JOIN_EVENTS), else the copy
starts again; one that leaves them, or the scope itself changed: the copy starts again (a fresh snapshot), so nothing
out of its scope stays on the machine.

    scope_of(listed)          a copies.json entry's scope: None (whole) or the set of its groups
    fingerprint(groups)       what a copy holds of its scope, to tell it changed
    channels(log, agents, groups)   the copy's channels now, read on the service's connections
    prepare(conn, channels, groups, joined)   the temp tables the conditions read, filled
    keep(db)                  {table: its condition (None: every row)} of a database by its file's name; a table
                              absent: not copied
"""

import hashlib
import json
import os
import sqlite3
from typing import Any, Dict, Iterable, List, Optional, Set, cast

from galaxia.core import home as homes

SHARED_EVENTS = ("app_opened", "app_closed", "app_regrouped", "folder")
JOIN_EVENTS = 20000                      # a joining channel's earlier events sent with the answer, at most (all of them)
CHANNELS, GROUPS, JOINED = "temp._scope_channels", "temp._scope_groups", "temp._scope_joined"
NOTHING = "0"                            # a rule keeping no row (a table whose every row names others' things)

_IN_C = "IN (SELECT c FROM {channels})"
_IN_G = "IN (SELECT g FROM {groups})"


def _type(name: str) -> str:
    return f"(SELECT event_type_id FROM main.event_types WHERE name = '{name}')"


#: the app instances of the copy's groups: opened in one, or moved into one (the list events with no channel)
_LIST = "ifnull(p_channel, '') = ''"
_APPS_OF_G = (f"(SELECT p_instance FROM main.events WHERE {_LIST} AND event_type_id = {_type('app_opened')} AND "
              f"json_extract(payload_json, '$.instance.gatherer') {_IN_G} UNION SELECT p_instance FROM main.events "
              f"WHERE {_LIST} AND event_type_id = {_type('app_regrouped')} AND json_extract(payload_json, '$.group') "
              f"{_IN_G})")
_FOLDERS_OF_G = (f"(SELECT json_extract(payload_json, '$.id') FROM main.events WHERE {_LIST} AND event_type_id = "
                 f"{_type('folder')} AND json_extract(payload_json, '$.group') {_IN_G})")
_SHARED = (f"((event_type_id IN ({_type('app_opened')}, {_type('app_closed')}, {_type('app_regrouped')}) AND "
           f"p_instance IN {_APPS_OF_G}) OR (event_type_id = {_type('folder')} AND "
           f"(json_extract(payload_json, '$.group') {_IN_G} OR json_extract(payload_json, '$.id') IN {_FOLDERS_OF_G})))")
#: galaxia.db's tree: the nodes the copy's things are in -- its groups' nodes, and the nodes holding its channels' items --
#: and every folder above them (by `parent`)
_UP = (f"(WITH RECURSIVE up(id) AS (SELECT id FROM (SELECT node AS id FROM main.items WHERE item {_IN_C} UNION "
       f"SELECT id FROM main.nodes WHERE grp {_IN_G}) UNION SELECT n.parent FROM main.nodes n JOIN up ON n.id = up.id "
       f"WHERE n.parent IS NOT NULL) SELECT id FROM up)")

#: (a channel's agent: its session's id; galaxia.db's group-named tables by their group)
RULES: Dict[str, Dict[str, Optional[str]]] = {
    homes.LOG_DB: {
        "events": f"(p_channel {_IN_C} OR (p_channel IS NULL AND {_SHARED}))",
        "_withdrawn": f"row_id IN (SELECT row_id FROM main.events WHERE p_channel {_IN_C})",
        "event_types": None, "event_type_properties": None,
    },
    homes.CONTEXT_DB: {
        "_boundaries": f"channel_key {_IN_C}", "_builds": f"channel_key {_IN_C}", "tasks": f"channel_key {_IN_C}",
        "_made_items": f"p_channel {_IN_C}", "_reads": f"p_channel {_IN_C}",
        "_contexts": f"json_extract(key, '$.channel') {_IN_C}",
        "_stays": f"context_id IN (SELECT context_id FROM main._contexts WHERE json_extract(key, '$.channel') {_IN_C})",
        "cleaned_messages": f"build_id IN (SELECT build_id FROM main._builds WHERE channel_key {_IN_C})",
        "_preambles": f"preamble_id IN (SELECT j.value FROM main._reads r, json_each(r.preamble_json) j WHERE "
                      f"r.p_channel {_IN_C})",
        # (a source's mark, "source:<app> <its conversation's properties>", by its channel; one with none -- the pollers'
        # of before sources, "file_changes:<a folder on the server's machine>", written by nothing since -- not copied)
        "_polls": "(instr(name, ' {{') > 0 AND json_extract(substr(name, instr(name, ' {{') + 1), '$.channel') "
                  + _IN_C + ")",                       # ({{: a brace, once the rule is formatted)
        "_group_policies": f"group_name {_IN_G}",
        "_open": None, "_migrated": None, "_made_folded": None,
        "_context_owner_receipts": NOTHING, "_context_owner_builds": NOTHING,
    },
}
# An upload receipt is visible wherever the event it names is visible.
RULES[homes.LOG_DB]["_event_sync"] = (
    f"event_row IN (SELECT row_id FROM main.events WHERE {RULES[homes.LOG_DB]['events']})"
)
#: (a context.db made by the context side's schema where no log is beside it carries the events side too: the log's)
RULES[homes.CONTEXT_DB].update(RULES[homes.LOG_DB])
RULES.update({
    "agents.db": {
        "sessions": f"session_id {_IN_C}", "agent_states": f"agent {_IN_C}", "run_tokens": f"agent {_IN_C}",
        "claims": f"session {_IN_C}", "git_found": f"session {_IN_C}", "home_index_channels": f"channel {_IN_C}",
        "scopes": f"agent {_IN_C}", "old_rule": f"agent {_IN_C}",
        "session_discards": f"(group_name {_IN_G} AND session_id {_IN_C})",
        "git_read": NOTHING,                            # (what git did, as knowledge found it until step 39: read by
        #                                                  nothing since -- its rows name logs and agents of every group)
        "home_index": None, "agent_state_rows": None, "old_rule_taken": None,
        "old_rule_stored_taken": None, "runtime_facts_kept": None, "instances": None, "watches": None,
        # (runtime/shared_settings.py's rows: "config", config.toml's shared keys -- never a secret: [harnesses.*] stays
        # each instance's file --, and "group/<its file's name>", each group's file: the copy's groups' alone)
        "shared_settings": f"(name = 'config' OR name IN (SELECT 'group/' || g FROM {{groups}}) OR name IN (SELECT "
                           f"'group/' || replace(g, ':', '_') FROM {{groups}}))",
    },
    "galaxia.db": {
        **{t: f"group_name {_IN_G}" for t in ("avatars", "filed", "folders", "folders_changed", "hiding", "saved",
                                               "seen", "tasked", "tasks", "tasks_grouped", "titles", "touched",
                                               "placed", "gatherers_filed", "tasks_left", "tasks_own_only", "app_agents_filed")},
        "nodes": f"(grp {_IN_G} OR (grp IS NULL AND id IN {_UP}))", "groups": f"name {_IN_G}",
        # (an item: an agent, by its channel; an app instance, "<app>:<id>", by the node of its group's it is in)
        "items": f"(item {_IN_C} OR (instr(item, ':') > 0 AND node IN (SELECT id FROM main.nodes WHERE grp {_IN_G})))",
        "grants": f"(asker {_IN_C} AND target {_IN_C})", "coordinator_over": f"agent {_IN_C}",
        "lead_folders": f"lead {_IN_C}", "lead_subagents": f"(agent {_IN_C} AND lead {_IN_C})",
        "own_agents": f"agent {_IN_C}",
        # The singleton is the server's filing target. The copied tree already keeps the folder where a selected
        # item needs it. The singleton can otherwise outlive that node in the copy when the selected items move.
        "app_agents_folder": NOTHING,
        "gatherer_folders": NOTHING,                    # (step 35's groups' folders, before the tree: names, migrated)
        **{t: None for t in ("home_instances", "node_numbers", "untie_pending")},
    },
})

#: {(database, table): the table its kept rows refer to} -- the keys referred to: `referred`
DEPENDS = {(homes.CONTEXT_DB, "_reads"): "_preambles", ("galaxia.db", "items"): "nodes"}


def scope_of(listed: Dict[str, Any]) -> Optional[Set[str]]:
    """A copies.json entry's scope: None for "whole"; its groups (a set, perhaps empty) for {"groups": [...]} -- and
    for an entry that says neither: by group, no group (nothing of anyone's), never the whole by default."""
    scope: Any = listed.get("scope")
    if scope == "whole":
        return None
    groups: Any = cast(Dict[str, Any], scope).get("groups") if isinstance(scope, dict) else None
    return {str(g) for g in cast(List[Any], groups)} if isinstance(groups, list) else set()


def fingerprint(groups: Optional[Iterable[str]]) -> str:
    if groups is None:
        return "whole"
    return "groups:" + hashlib.sha256(json.dumps(sorted(groups)).encode()).hexdigest()[:16]


def keep(db: str) -> Dict[str, Optional[str]]:
    """{table: its condition} for the database named `db` (a path or a file name)."""
    return RULES.get(os.path.basename(db), {})


def channels(log: Optional[sqlite3.Connection], agents: Optional[sqlite3.Connection], groups: Set[str]) -> Set[str]:
    """The channels of `groups` now (module doc): the log's latest `group` record of each, else its agents.db row's --
    read on the service's connections to the log and agents.db (None: not there)."""
    out: Set[str] = set()
    recorded: Set[str] = set()
    if log is not None:
        try:
            latest: Dict[str, Optional[str]] = {}
            for ch, payload in log.execute(
                    "SELECT p_channel, payload_json FROM events WHERE event_type_id = (SELECT event_type_id FROM "
                    "event_types WHERE name = 'group') AND p_channel IS NOT NULL ORDER BY row_id"):
                try:
                    g = json.loads(payload).get("group")
                except (ValueError, AttributeError):
                    g = None
                latest[ch] = g if isinstance(g, str) else None
            recorded = set(latest)
            out |= {ch for ch, g in latest.items() if g in groups}
        except sqlite3.OperationalError as exc:
            if "no such" not in str(exc):
                raise
    if agents is not None:
        try:
            for sid, g in agents.execute("SELECT session_id, group_name FROM sessions"):
                if sid not in recorded and g in groups:
                    out.add(sid)
        except sqlite3.OperationalError as exc:
            if "no such" not in str(exc):
                raise
    return out


def prepare(conn: sqlite3.Connection, chans: Iterable[str], groups: Iterable[str],
            joined: Iterable[str] = ()) -> None:
    """The temp tables the conditions read (CHANNELS, GROUPS, JOINED) made in `conn` and filled."""
    for table, col, values in ((CHANNELS, "c", chans), (GROUPS, "g", groups), (JOINED, "c", joined)):
        conn.execute(f"CREATE TEMP TABLE IF NOT EXISTS {table.split('.')[1]} ({col} TEXT PRIMARY KEY)")
        conn.execute(f"DELETE FROM {table}")
        conn.executemany(f"INSERT OR IGNORE INTO {table} VALUES (?)", [(v,) for v in values])


def condition(template: Optional[str], joined: bool = False) -> Optional[str]:
    """A rule's condition, its channels the copy's (or, `joined`, those joining it alone)."""
    if template is None:
        return None
    return template.format(channels=JOINED if joined else CHANNELS, groups=GROUPS)


def referred(conn: sqlite3.Connection, src: str, columns: List[str], rows: List[List[Any]]) -> List[Any]:
    """The keys of DEPENDS' table that `src`'s kept `rows` refer to: a read's preambles; an item's node and every folder
    above it (the nodes' rowids) -- sent as they are, where their own rule keeps them (a plain folder an agent of the
    copy's was just put in comes with it)."""
    if src == "items":
        at = columns.index("node") if "node" in columns else -1
        if at < 0:
            return []
        off = 1 if rows and len(rows[0]) == len(columns) + 1 else 0
        nodes = sorted({r[at + off] for r in rows if r[at + off] is not None})
        if not nodes:
            return []
        marks = ",".join("?" * len(nodes))
        return [r[0] for r in conn.execute(
            f"WITH RECURSIVE up(id) AS (SELECT id FROM main.nodes WHERE id IN ({marks}) UNION SELECT n.parent FROM "
            "main.nodes n JOIN up ON n.id = up.id WHERE n.parent IS NOT NULL) SELECT rowid FROM main.nodes WHERE id IN "
            "(SELECT id FROM up)", nodes)]
    return preambles(columns, rows)


def preambles(columns: List[str], rows: Iterable[List[Any]]) -> List[int]:
    """The preambles kept reads refer to (`DEPENDS`)."""
    at = columns.index("preamble_json") if "preamble_json" in columns else -1
    out: List[int] = []
    if at < 0:
        return out
    for r in rows:
        v = r[at + 1] if len(r) == len(columns) + 1 else r[at]          # (a rowid table's rows lead with the rowid)
        try:
            ids: Any = json.loads(v) if isinstance(v, str) else []
        except ValueError:
            ids = []
        out += [i for i in cast(List[Any], ids) if isinstance(i, int)] if isinstance(ids, list) else []
    return out
