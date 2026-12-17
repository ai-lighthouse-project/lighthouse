"""A group's members: the ONE record of them is the log's, each channel's latest `group` event (DESIGN.md, "Step 19b":
Records) -- what context is built from (ag's policy reads the same records), and what the agent layer answers an
agent's group by (agents.py's Agent.group). A group's agents are no longer kept beside it: the agents table keeps the
group an agent was started in alone (`started_in`), its group until a record says otherwise.

Only in the home's one database (home.py's `merged`): with a database per group, an agent's group is its file, no
record is kept and nothing moves (`of` answers {}).

    of(conn)        {channel: its group}, as the database `conn` is on records them -- read again only once a `group`
                    record was added since (the last of their row ids, how many, and their sum). A log with no group
                    record at all, in a home of one group: every channel that group's (what its first record would say)
    now()           the home's one database's; {} before there is one
    now(records=True), of(conn, records=True)   (step 43, I6) the records alone, without that guess: what an agent's
                    row is read by (runtime's agents.py) -- its row names the group it was started in, which its first
                    record will name (a fresh home's first agent, started in a new group while `default` is the home's
                    one group, is that group's, never `default`'s)
    members(conn, group), alone(groups)    the channels of a group; the groups of one of the agents on their own
    group_names(every)   the home's groups, by name: each a directory of ag's holding a database or a config -- but
                    those merged into another (merged.py), unless `every`
    is_alone(group), runs_under(group), launch_group(channel, group)
                    whether a group is an agent's on its own (`self:<channel>`); the group ag runs a write of
                    `group`'s under, and a session's process starts under: its own -- or, an agent on its own's, the
                    group it left (its latest record's `was`, else `under`) -- ag keeps a config for the home's groups
    CHANGING, settled(seconds)   held while a change of groups is made (organization/groups.py's `_whole`); a read of
                    the home waits for one, so none lists a change half made

A database or table not there yet is nothing recorded; any other error (a database locked past its connection's
timeout) is raised."""

import contextlib
import json
import os
import sqlite3
import threading
from typing import Any, Dict, List, Mapping, Optional, Set, Tuple, cast

from lighthouse.agents.settings import context as group_settings
from lighthouse.agents.organization import merged as merges
from lighthouse.core import home as paths
from lighthouse.core.log import query  # the log's read schema: direct reads (step 19)
from lighthouse.core.log import writer

from lighthouse.core import home
from lighthouse.agents.model import event_types
from lighthouse.agents.model import group as model_group
from lighthouse.agents.model.group import ALONE  # noqa: F401 - an agent on its own's group of one
from lighthouse.agents.model.agent import GroupId

GROUP = event_types.GROUP                 # the record's event type

_kept: Dict[Tuple[Any, ...], Tuple[Tuple[Any, ...], Dict[str, Optional[str]]]] = {}   # (database file) -> (its records' mark, their groups)
_lock = threading.Lock()


def _missing(exc: sqlite3.OperationalError) -> bool:
    return str(exc).startswith(("no such table", "no such column"))


def payload(raw: Any) -> Optional[Dict[str, Any]]:
    """A `group` record's payload: {group, was, under, name, folder, ...}; None for one that is not an object."""
    try:
        got: Any = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        return None
    return cast(Dict[str, Any], got) if isinstance(got, dict) else None


#: The home's one database, read through one connection kept open (a new one parses the log's schema: half a
#: millisecond, on every agent's read): (its file's path, device and inode, the connection, its `data_version` when its
#: records were last read, what they said). `data_version` moves when another connection commits: unmoved, nothing new.
_home: Optional[Tuple[Tuple[str, int, int], sqlite3.Connection, Optional[int], Dict[bool, Dict[str, Optional[str]]]]] = None
_home_lock = threading.Lock()


def now(records: bool = False) -> Dict[str, Optional[str]]:
    """The home's one database's (module doc); {} before there is one. `records`: its records alone (module doc)."""
    global _home
    path = home.home_db()
    if not home.merged():
        return {}
    try:
        st = os.stat(path)
    except OSError:
        return {}
    key = (path, st.st_dev, st.st_ino)
    with _home_lock:
        if _home is None or _home[0] != key:
            if _home is not None:
                _home[1].close()
            _home = (key, sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=8, check_same_thread=False),
                     None, {})
        key, conn, version, read = _home
        moved: int = conn.execute("PRAGMA data_version").fetchone()[0]
        if moved != version:
            read = {}
        groups = read.get(records)
        if groups is None:
            groups = read[records] = of(conn, records)
        _home = (key, conn, moved, read)
        return groups


def of(conn: sqlite3.Connection, records: bool = False) -> Dict[str, Optional[str]]:
    """{channel: its group} as `conn`'s database records them (module doc); `records`: those alone, without the guess
    for a log with none. The caller's not to change."""
    path = conn.execute("PRAGMA database_list").fetchone()[2]
    try:
        mark = tuple(conn.execute("SELECT max(e.row_id), count(*), total(e.row_id) FROM events e JOIN event_types t "
                                  "ON t.event_type_id = e.event_type_id WHERE t.name = ?", (GROUP,)).fetchone())
        if not mark[1]:                            # no group record yet: its channels so far (`_read`)
            mark = (conn.execute("SELECT max(row_id) FROM events").fetchone()[0], 0, 0.0)
    except sqlite3.OperationalError as exc:
        if _missing(exc):
            return {}
        raise
    try:
        st = os.stat(path)
        key = (path, st.st_dev, st.st_ino)
    except OSError:                                # an in-memory or a temporary database: not kept
        key = None
    kept_as = (*key, records) if key else None
    with _lock:
        got = _kept.get(kept_as) if kept_as else None
    if got and got[0] == mark:
        return got[1]
    groups = _read(conn, records)
    if kept_as:
        with _lock:
            _kept[kept_as] = (mark, groups)
    return groups


def _read(conn: sqlite3.Connection, records: bool = False) -> Dict[str, Optional[str]]:
    if "p_channel" not in query.columns(conn):     # no channel's column yet: nothing recorded
        return {}
    groups: Dict[str, Optional[str]] = {}
    for ch, raw in conn.execute("SELECT e.p_channel, e.payload_json FROM events e JOIN event_types t "
                                "ON t.event_type_id = e.event_type_id WHERE t.name = ? AND e.p_channel IS NOT NULL "
                                "ORDER BY e.row_id", (GROUP,)):
        p = payload(raw)
        if p is not None:
            groups[ch] = p.get("group")
    if not groups and not records:                 # a log with no group record yet, in a home of one group: every
        names = group_names(every=True)            # channel is that group's (what its first record would say)
        if len(names) == 1:
            groups = {ch: names[0] for (ch,) in conn.execute("SELECT DISTINCT p_channel FROM events "
                                                             "WHERE p_channel IS NOT NULL AND p_channel != ''")}
    return groups


def members(groups: Mapping[str, Optional[str]], group: GroupId) -> Set[str]:
    """The channels whose latest record names `group`."""
    return {ch for ch, g in groups.items() if g == group}


def members_in(conn: sqlite3.Connection, group: GroupId) -> Optional[Set[str]]:
    """The channels of `group` in `conn`'s database: None -- every one -- while each group has a database of its own;
    in the home's one database, those whose latest `group` record names it."""
    if not paths.merged():
        return None
    return members(of(conn), group)


def alone(groups: Mapping[str, Optional[str]]) -> List[str]:
    """The groups of one of the agents on their own (`self:<channel>`), by name."""
    return sorted({g for g in groups.values() if isinstance(g, str) and g.startswith(ALONE)})


def group_of(groups: Mapping[str, Optional[str]], *channels: Optional[str]) -> Optional[str]:
    """The group the first of `channels` that has a record is in; None: none has one."""
    for ch in channels:
        if ch and groups.get(ch):
            return groups[ch]
    return None


def recorded_for(*channels: Optional[str]) -> Dict[str, Optional[str]]:
    """Only the requested channels' latest valid membership records, using the log's channel index."""
    if not home.merged() or not os.path.exists(home.home_db()):
        return {}
    found: Dict[str, Optional[str]] = {}
    with query.reading(home.home_db()) as conn:
        if conn is None:
            return {}
        try:
            for channel in filter(None, channels):
                rows = conn.execute("SELECT payload_json FROM events WHERE ifnull(p_channel, '')=? AND "
                                    "event_type_id=(SELECT event_type_id FROM event_types WHERE name=?) "
                                    "ORDER BY row_id DESC", (channel, GROUP))
                for raw, in rows:
                    p = payload(raw)
                    if p is not None:
                        found[channel] = p.get("group")
                        break
        except sqlite3.OperationalError as exc:
            if not _missing(exc):
                raise
    return found


def start_record(group: str, event: Dict[str, Any]) -> None:
    """Commit a new private session's membership locally before its first turn."""
    if not home.copied(home.HOME):
        insert(group, [event])
        return
    from lighthouse.agents.log import insert_local
    insert_local(group, [event], event["properties"])


def group_names(every: bool = False) -> List[str]:
    """The home's groups, by name: each a settings file of groups/ -- but those merged into another (merges.py), unless
    `every`."""
    root = paths.groups_dir()
    if not os.path.isdir(root):
        return []
    gone: Set[str] = set() if every else set(merges.stored())
    return sorted(n[:-len(".toml")] for n in os.listdir(root)
                  if n.endswith(".toml") and n[:-len(".toml")] not in gone
                  and group_settings.group_exists(os.path.join(root, n[:-len(".toml")])))


#: Held while a change of groups is made (organization/groups.py's `_whole`): ag's records, the apps moved, the
#platform's own rows -- half a second, : as an app's host moves it. A home read waits for it (`settled`: AgentAPI's
#`home_agents`), so none lists a change half : made: an actor in its new group by ag's record, and in its old one too by
#its session's row (home.py's : `_with_started`), still to move.
CHANGING = threading.RLock()
SETTLE_SECONDS = 10.0           # the most a home read waits for a change: one stuck, read all the same
@contextlib.contextmanager
def settled(seconds: Optional[float] = None):
    """No change of groups made while in it: one being made waited for first, up to `seconds` (SETTLE_SECONDS) -- then
    read all the same, as the list showing it half made beats one not answering."""
    got = CHANGING.acquire(timeout=SETTLE_SECONDS if seconds is None else seconds)
    try:
        yield
    finally:
        if got:
            CHANGING.release()


def is_alone(group: GroupId) -> bool:
    """Whether `group` is an actor's on its own (`alone`): a group of one, no group of the home's."""
    return model_group.alone(group)


def runs_under(group: GroupId) -> str:
    """The group ag runs a write of `group`'s under (the log's writer, module doc): `group` -- or, for an actor on its
    own, the group it left (`launch_group`)."""
    return launch_group(group[len(ALONE):], group) if is_alone(group) else group


def launch_group(channel: str, group: GroupId) -> str:
    """The group a session's process starts under (`ag --gatherer`, sessions.py): its own -- or, for an actor on its
    own, the group it left, as its latest `group` record says (`was`; one started on its own: the one it was started
    under, `under`): ag runs a session in a group of the home, and what the actor shares is its record's, no one's.
    Else the home's first group."""
    if not is_alone(group):
        return group
    path = paths.home_db()
    candidates = [path]
    if home.copied(home.HOME):
        from lighthouse.agents import db
        try:
            candidates.append(db.history_files(group)[0])
        except FileNotFoundError:
            pass
    for path in candidates:
        if not os.path.exists(path):
            continue
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=8)
        try:
            row = conn.execute("SELECT e.payload_json FROM events e JOIN event_types t ON t.event_type_id = e.event_type_id "
                               "WHERE t.name = ? AND ifnull(e.p_channel, '') = ? ORDER BY e.row_id DESC LIMIT 1",
                               (GROUP, channel)).fetchone()
        except sqlite3.Error:
            row = None
        finally:
            conn.close()
        p = (payload(row[0]) or {}) if row else {}
        was = p.get("was") or p.get("under")
        if was and not is_alone(str(was)):
            gone = merges.stored()
            seen: Set[Any] = set()
            while was in gone and was not in seen:     # merged into another since: that one
                seen.add(was)
                was = gone[was]
            return str(was)
    names = group_names()
    return names[0] if names else group


def recorded_here(channel: str) -> bool:
    """Whether a `group` record of `channel` can be read on this machine now: in the home's log or, on a copy, in this
    copy's own history (what `launch_group` reads). What the runtime asks before it keeps an actor on its own's
    records on this machine first (agents.py's `local_own`): until its membership is here, a record of it committed
    here would be given a group by default -- and which group an actor is in is never a default's to say."""
    candidates = [paths.home_db()]
    if home.copied(home.HOME):
        from lighthouse.agents import db
        try:
            candidates.append(db.history_files(channel)[0])
        except FileNotFoundError:
            pass
    for path in candidates:
        with query.reading(path) as conn:
            if conn is None:
                continue
            try:
                if conn.execute("SELECT 1 FROM events e JOIN event_types t ON t.event_type_id = e.event_type_id "
                                "WHERE t.name = ? AND ifnull(e.p_channel, '') = ? LIMIT 1",
                                (GROUP, channel)).fetchone():
                    return True
            except sqlite3.Error:
                pass
    return False


def insert(group: GroupId, events: List[Dict[str, Any]]) -> List[Optional[int]]:
    """`events` put in in one insert, waited for -- each in the channel its own `properties` name -- under the group a
    write of `group`'s runs under -> each one's row (None: stored already). RuntimeError if the log's writer did not
    take them, in its words (the runtime's actions.py `insert` did it for organization until step 22.4a)."""
    try:
        return writer.insert(home.lighthouse(), runs_under(group), events)
    except (writer.NoLog, writer.NotWritten, ValueError) as exc:
        raise RuntimeError(str(exc)) from None
