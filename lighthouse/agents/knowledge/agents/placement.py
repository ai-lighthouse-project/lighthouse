"""Where each agent of the home is now, in its one database (ag's `paths.merged`): read from ag's records once per change
of them, and kept, so every part of the agent layer that asks reads the same answer.

    groups    {channel: its group}, as its latest `group` record names it: the store's record of a group's members
              (lighthouse/agents/organization/members.py), read with the rest
    changed   {group: when what it holds last changed}: the latest `group` record naming it, as where something went
              or where it left (`was`) -- the application adds when what its list keeps of it changed (its folders)

Which group each app instance sits in is the platform's (since step 22.4c): its app host's records (`app_opened`,
`app_regrouped`), which it reads itself (application_layer/server/app_notices.py's Kept, app_host.py's `_load`).

Before the home's one database (a database per group), nothing: each group's is its own, and holds all of it.

`now()` reads the home's; `of(conn)` reads the database `conn` is on; `members(conn, group)` a group's channels there
(None -- every one -- with a database per group), `groups_now()`, `alone_names()` and `changed()` the home's. Each is read again only once a record of these
types has been added since (the last of their row ids, how many, and their sum). A database or table not there yet is nothing
read; any other error (a database locked past its connection's timeout) is raised."""
import json
import os
import sqlite3
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set, Tuple

from lighthouse.agents.organization import members as group_records
from lighthouse.core import home
from lighthouse.core.log import query  # the log's read schema: direct reads (step 19)
from lighthouse.agents.model import event_types
from lighthouse.agents.model.group import ALONE as ALONE  # an actor on its own: its group of one (groups.py's `alone`)
from lighthouse.agents.model.agent import GroupId
from lighthouse.agents.model.plain import as_object, new_dict

GROUP = event_types.GROUP
TYPES = (GROUP,)


@dataclass
class Placement:
    groups: Dict[str, Optional[str]] = field(default_factory=new_dict)
    changed: Dict[str, float] = field(default_factory=new_dict)
    # each group's channels, worked out once from `groups` (a home's read asks each group's)
    _members: Optional[Dict[Optional[str], Set[str]]] = field(default=None, repr=False, compare=False)

    def members(self, group: GroupId) -> Set[str]:
        """The channels whose latest `group` record names `group` (the caller's to change)."""
        if self._members is None:
            by: Dict[Optional[str], Set[str]] = {}
            for ch, g in self.groups.items():
                by.setdefault(g, set()).add(ch)
            self._members = by
        return set(self._members.get(group, ()))

    def alone(self) -> List[str]:
        """The groups of one of the actors on their own (`self:<channel>`), by name."""
        return sorted({g for g in self.groups.values() if isinstance(g, str) and g.startswith(ALONE)})


NONE = Placement()
_kept: Dict[Tuple[Any, ...], Tuple[Tuple[Any, ...], Placement]] = {}    # (database file) -> (what its records were then, what they said)
_lock = threading.Lock()


def _payload(raw: Any) -> Optional[Dict[str, Any]]:
    try:
        got: Any = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        return None
    return as_object(got)


def _seconds(value: Any) -> Optional[float]:
    if value is None:
        return None
    try:
        stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return (stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)).timestamp()


def _missing(exc: sqlite3.OperationalError) -> bool:
    """An error that says what is read is not there yet (no table, no column): nothing kept, not a failure."""
    return str(exc).startswith(("no such table", "no such column"))


def now() -> Placement:
    """The home's one database's (module doc); NONE before there is one."""
    if not home.merged() or not os.path.exists(home.home_db()):
        return NONE
    conn = sqlite3.connect(f"file:{home.home_db()}?mode=ro", uri=True, timeout=8)
    try:
        return of(conn)
    finally:
        conn.close()


def of(conn: sqlite3.Connection) -> Placement:
    """The placement `conn`'s database's records say (module doc), read again only if they changed since."""
    path = conn.execute("PRAGMA database_list").fetchone()[2]
    marks = ", ".join("?" * len(TYPES))
    try:
        mark = tuple(conn.execute(f"SELECT max(e.row_id), count(*), total(e.row_id) FROM events e JOIN event_types t "
                                  f"ON t.event_type_id = e.event_type_id WHERE t.name IN ({marks})", TYPES).fetchone())
    except sqlite3.OperationalError as exc:
        if _missing(exc):
            return NONE
        raise
    try:
        st = os.stat(path)
        key = (path, st.st_dev, st.st_ino)
    except OSError:                                # an in-memory or a temporary database: not kept
        key = None
    with _lock:
        got = _kept.get(key) if key else None
    if got and got[0] == mark:
        return got[1]
    placement = _read(conn)
    if key:
        with _lock:
            _kept[key] = (mark, placement)
    return placement


def _read(conn: sqlite3.Connection) -> Placement:
    if "p_channel" not in query.columns(conn):     # no channel's column yet: nothing placed
        return NONE
    p = Placement()
    marks = ", ".join("?" * len(TYPES))
    for raw, at in conn.execute(
            f"SELECT e.payload_json, e.inserted_at FROM events e JOIN event_types t "
            f"ON t.event_type_id = e.event_type_id WHERE t.name IN ({marks}) ORDER BY e.row_id", TYPES):
        payload = _payload(raw)
        if payload is None:
            continue
        when = _seconds(at)
        for name in (payload.get("group"), payload.get("was")):
            if isinstance(name, str) and name and when:
                p.changed[name] = max(p.changed.get(name, 0.0), when)
    p.groups = dict(group_records.of(conn))
    return p


def recorded_group(conn: sqlite3.Connection, channel: str) -> Tuple[bool, Optional[str]]:
    """The channel's explicit placement in this snapshot. A recorded removal has a group of None."""
    groups = group_records.of(conn, records=True)
    return channel in groups, groups.get(channel)


def group_of(conn: sqlite3.Connection, channel: str) -> Optional[str]:
    """The agent's recorded group in the caller's log snapshot."""
    return group_records.of(conn).get(channel)


def members(conn: sqlite3.Connection, group: GroupId) -> Optional[Set[Any]]:
    """The channels of `gatherer` in its database: None -- every one -- while each group has a database of its own;
    in the home's one database (ag's `paths.merged`), those whose latest `group` record names it (placement.py)."""
    if not home.merged():
        return None
    return of(conn).members(group)



def groups_now() -> Dict[str, Any]:
    """In the home's one database: {channel: its group now} (coordination's watches); {} before."""
    return dict(now().groups)


def alone_names() -> List[str]:
    """In the home's one database, the groups of one of the actors on their own (`self:<channel>`); [] before."""
    return now().alone()


def changed() -> Dict[str, float]:
    """In the home's one database: {group: when what it holds last changed} (placement.py's `changed`). The list hides
    a group with nothing for a week only once this is a week old too, so one just changed -- its actors all long idle --
    stays in view. {} before."""
    return dict(now().changed)
