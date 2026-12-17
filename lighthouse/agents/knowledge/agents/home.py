"""The home's agents at once (the view, DESIGN.md "Step 19b"): every group and its agents, with their status, as one
read -- what the platform folds its own records into for the page (its folders, avatars, what the reader saw) -- and the
same written into a page with no server.

    agents(registry, known)                     every group and its agents (`home`), read with no change of groups
                                                half made (the store's groups.py `settled`)
    home(started, kept)                         the same, of the sessions `started`
    actors(group, channels, started), group_agents(group, started)
                                                some agents of a group, or all of them, as the home lists them: read
                                                for them alone
    agent_now(registry, group, agent), home_records(registry, group, agents)
                                                AgentAPI's: one agent's now, some agents' records
    entries(group, channels, started)           `actors`' read, as Entries (records.py: `now_of_entry` makes AgentNow)
    Kept                                        the home's agents kept between reads (home_index.py's index of each
                                                database, caught up from the rows written since)
    snapshot(started)                           the agents' part of a page with no server

An agent is a channel of a group: one harness session (codex's thread, Claude Code's session, ...), some of them
started from the page (the runtime's sessions); which harness, as its hook recorded it with each call. Its record --
each read's size, its name, what it was last asked, its recap, its latest activity (`last`: its newest call, or an
answer recorded as it came -- not the events a side call of the harness stores) -- is the store's home_reads.py
`agents_of` (the database read by its SQL) or home_index.py's (kept, read on), an AgentRead; filled by `with_started`
(its session) and status.py's `with_states` (its status) as the read's Entry (records.py), and made the wire's record
once, at the end (records.py's `wire`).

`known`: the agents kept between reads (Kept), the agent service's; None, read whole -- each database once, every group
taking its members of it.
"""

from dataclasses import dataclass
import sqlite3
import time
from typing import TYPE_CHECKING, Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

from lighthouse.agents.model.plain import NO_OBJECT
from lighthouse.agents.settings import context as group_settings
from lighthouse.agents.model import status as status_words
from lighthouse.agents.model.errors import NotFound, Refused
from lighthouse.agents.model.agent import COORDINATOR, Agent, Answered, GroupId, Listed
from lighthouse.agents.model.scope import COORDINATOR_NAME
from lighthouse.agents.model import ask as asks
from lighthouse.agents.protocols.agent_api import AgentId, AgentNow
from lighthouse.agents.knowledge.agents import agent_records
from lighthouse.agents import db as store
from lighthouse.agents.organization import members as store_groups
from lighthouse.agents.knowledge.agents import home_reads
from lighthouse.agents import log as agent_log
from lighthouse.agents.knowledge.agents.home_reads import AgentRead, NameRead
from lighthouse.core import home as paths
from lighthouse.agents.knowledge.agents import placement
from lighthouse.agents.knowledge import feed
from lighthouse.agents.knowledge.agents import agents as view_agents
from lighthouse.agents.knowledge.history import parts as view_parts, reads as view_reads
from lighthouse.agents.knowledge.state import status as view_status
from lighthouse.agents.knowledge.agents.records import Entry, now_of_entry, wire, wire_all
from lighthouse.agents.model.agent import DEFAULT_HARNESS

if TYPE_CHECKING:
    from lighthouse.agents.protocols.execution import Started

from lighthouse.agents.knowledge.agents import agents as who


def _no_names(rows: List[Agent], titles: Dict[str, str]) -> Dict[str, str]:
    return {}


@dataclass(frozen=True)
class Given:
    """What a read of the home is given of the agent layer's other parts, where the service wired them: the state
    follower that keeps the agents' states (knowledge/state/follow.py's Follower; None: each read replays them from the
    log), and the user's titles of groups, {group: title} (the application's side's `group_titles`: a coordinator agent
    over a group named after its title), and each coordinator agent's name after its scope, {agent id: its name}, of the
    agents started here and those titles (organization's scopes.py `names`, handed in by the agent service: knowledge
    reads no scope). And (step 43, I3) where each agent another Lighthouse instance of the server runs is, and whether
    that instance is up (execution's instances.py `places`: {agent: {name, home, up}}; none in a whole home)."""
    follower: Any = None
    titles: Callable[[], Dict[str, str]] = dict
    coordinator_names: Callable[[List[Agent], Dict[str, str]], Dict[str, str]] = _no_names
    places: Callable[[], Dict[str, Dict[str, Any]]] = dict
    places_for: Optional[Callable[[Set[Any]], Dict[str, Dict[str, Any]]]] = None
    #: (11.13) why the server refused for good what this instance changed of each session (execution's session_sync.py
    #: `not_kept`: {agent: why}; none in a home whose data is no copy)
    not_kept: Callable[[], Dict[str, str]] = dict


NOTHING = Given()                       # a read given nothing: no follower, no titles, no scope's names (a test)


def _down(exc: BaseException) -> None:
    """The database service not answering (step 38: the client's DbDown, which says its kind for the rpc, `rpc_kind`):
    raised as it is, not made a refusal -- the agent service answers it "unavailable", and the platform says so."""
    if getattr(exc, "rpc_kind", None):
        raise exc


def agents(registry: Optional["Started"], known: Optional["Kept"], given: Given = NOTHING) -> Dict[str, Any]:
    """Refused: the platform's database stayed locked (sqlite's OperationalError), the home not read now. (Read with
    no change of groups half made: the agent service's to wait for, organization's `settled`.)"""
    try:
        return home(who.sessions(registry), known, given)
    except sqlite3.OperationalError as exc:
        _down(exc)
        raise Refused(str(exc)) from exc


def _made(group: GroupId) -> Optional[float]:
    """When the gatherer's config was written: when it was made, for one no session has run in yet."""
    return group_settings.group_made(paths.group_dir(group))


def _policy(group: GroupId) -> Optional[str]:
    """The policy the group's settings name, as the settings read them (context.py's `group_policy_named`)."""
    return group_settings.group_policy_named(paths.group_dir(group))


def _hook_servers() -> List[Dict[str, Any]]:
    try:
        return paths.hook_servers()
    except Exception:  # noqa: BLE001 - the platform shows what it can
        return []


def home(started: List[Listed], kept: Optional["Kept"] = None, given: Given = NOTHING) -> Dict[str, Any]:
    """Every group and its agents, each newest created first (`created`: its first event), and
    the hook servers ag started, and what each harness is (`harness_info`). What is the reader's own -- the gatherers
    they hid and named, the actors they saved, put in tasks and last looked at, the folders they keep them in, its
    apps, where each sits and their notifications, the avatars -- is the application's, which folds it in
    (application_layer/server/views/home.py).
    `started` is the sessions started from the page (the runtime's registry's `list`; its table's `stored`):
    each one's agent carries it as `session`, and one with no events yet -- its group perhaps
    not made yet -- is listed all the same. `kept`: the agents as read before, read again only as far as
    they changed (`Kept`); else every agent is read."""
    now = time.time()
    groups: List[Dict[str, Any]] = []
    named: Dict[str, Dict[str, NameRead]] = {}   # the names of sessions started here with no message yet, which `_agents` lists not
    starters: Dict[str, Dict[str, Dict[str, Any]]] = {}   # and who started them, where an agent did (`started_by`)
    theirs: Dict[str, Set[Any]] = {}          # each group's sessions started here
    stored: Dict[str, Dict[str, Answered]] = {}   # and its stored answers (`answers_given`)
    for s in started:
        theirs.setdefault(s.agent.group, set()).add(s.agent.id)
    read = _Reading()
    try:
        place = read.placement()
        lone = place.alone()             # each actor on its own: a group of one, listed as one (`alone`)
        names = store_groups.group_names() + lone
        for name in names:
            try:
                conn = read.conn(name)
            except sqlite3.Error as exc:
                groups.append({"name": name, "policy": _policy(name), "error": str(exc), "agents": [], "last": None})
                continue
            if conn is None:             # made (`ag new`), no session has run in it yet
                groups.append({"name": name, "policy": _policy(name), "agents": [], "last": None})
                continue
            try:
                agents = kept.agents(conn, name, now) if kept is not None else read.agents(conn, name, now)
                if theirs.get(name, set()) - {a.channel for a in agents}:
                    named[name] = read.names(conn)
                    starters[name] = read.starters(conn)
                if name in theirs:
                    stored[name] = read.answers(conn)
            except sqlite3.Error as exc:
                groups.append({"name": name, "policy": _policy(name), "error": str(exc), "agents": [], "last": None})
                continue
            groups.append({"name": name, "policy": _policy(name), "agents": [Entry(read=a) for a in agents],
                           "last": max((a.last or 0 for a in agents), default=0) or None,
                           **({"alone": True} if name in lone else {})})
    finally:
        read.close()
    with_started(groups, started, now, named, newest=kept is not None, stored=stored, reading=given, starters=starters)
    changes = dict(place.changed)        # when what each holds last changed: an actor or a folder moved in or out, ...
    for g in groups:
        if g["name"] in changes:
            g["changed"] = changes[g["name"]]
    # an actor on its own with nothing to list: one started on its own, its record in, then forgotten before its first
    # message (sessions.py's `discard`) -- its group of one stays named in the database, but holds no one
    groups = [g for g in groups if not (g.get("alone") and not g["agents"])]
    wakes: Dict[Tuple[str, str], float] = {}     # the actors whose status changes at a time of their own, with nothing written
    running: Dict[Tuple[str, str], Tuple[Any, ...]] = {}     # and the processes seen running: watched, rung once one ends (`Kept`)
    for g in groups:
        for a in g["agents"]:
            if a.wake:
                wakes[(g["name"], a.channel)] = a.wake
            if a.read.watch:
                running[(g["name"], a.channel)] = a.read.watch
    feed.wake_at(wakes)
    if kept is not None:
        feed.watch_processes(running)
    for g in groups:                  # when it was made: its first event, else its config's time
        g["created"] = min((a.read.created for a in g["agents"] if a.read.created), default=None) or _made(g["name"])
    groups.sort(key=lambda g: g.get("created") or 0, reverse=True)
    wire_all(groups)                     # the wire's records of them, made once
    return {"home": paths.LIGHTHOUSE, "merged": paths.merged(), "now": now,
            "running_seconds": status_words.RUNNING_SECONDS, "gatherers": groups,
            "hook_servers": _hook_servers(), "harness_info": view_agents.harness_info(), "harness_default": DEFAULT_HARNESS}


class _Reading:
    """What one read of the home opens and works out once, not once a group: each database it reads, opened once (in
    the home's one database every group's is the one file), its placement (placement.py's: each group's members, the
    groups of one), its agents where nothing is kept between reads (`agents`), each channel's name and who started it
    (`names`, `starters`: for the sessions with no message yet) and its sessions' stored answers (`answers_given`), read once and handed each group
    its own. In no transaction of its own: the index begins each read's under its lock (home_index.py's `agents`) -- one
    begun before it may be older than what another read caught the index up to, which the index's check takes for a
    database made again, and reads from its start."""

    def __init__(self):
        self.opened: Dict[str, Optional[sqlite3.Connection]] = {}
        self.failed: Dict[str, sqlite3.Error] = {}
        self.named: Dict[str, Dict[str, NameRead]] = {}
        self.started_by: Dict[str, Dict[str, Dict[str, Any]]] = {}
        self.stored: Dict[str, Dict[str, Answered]] = {}
        self.every: Dict[str, List[AgentRead]] = {}      # each database's agents, read once (`agents`)

    def conn(self, group: GroupId) -> Optional[sqlite3.Connection]:
        """The group's database, read-only; None while it has none. sqlite3.Error: it could not be opened (tried
        once: each group of it told the same)."""
        path = paths.db_path(group)
        if path in self.failed:
            raise self.failed[path]
        if path not in self.opened:
            try:
                conn = store.group_db(group)
            except sqlite3.Error as exc:
                self.failed[path] = exc
                raise
            self.opened[path] = conn
        return self.opened[path]

    def agents(self, conn: sqlite3.Connection, group: GroupId, now: float) -> List[AgentRead]:
        """The group's agents as the store's home_reads.py `agents_of` reads them, with nothing kept between reads: in the
        home's one database, the database read once for every group of it and each group given its members -- not
        read again for each group (its whole-database queries, a home's every group's names, recaps and user
        messages, once a group: seconds a read on a home of many groups); a group's own database, read for it."""
        only = placement.members(conn, group)
        if only is None:
            return home_reads.agents_of(conn, now, None)
        key = agent_log.file_of(conn)
        if key not in self.every:
            self.every[key] = home_reads.agents_of(conn, now, None)
        return [a for a in self.every[key] if a.channel in only]

    def placement(self) -> "placement.Placement":
        """The home's one database's placement (placement.py's `now`, on the read's connection); NONE before."""
        if not paths.merged():
            return placement.NONE
        try:
            conn = self.conn("")
        except sqlite3.Error:
            return placement.now()             # (raises as `now` does)
        return placement.of(conn) if conn is not None else placement.NONE

    def names(self, conn: sqlite3.Connection) -> Dict[str, NameRead]:
        key = agent_log.file_of(conn)
        if key not in self.named:
            self.named[key] = home_reads.names_of(conn)
        return self.named[key]

    def starters(self, conn: sqlite3.Connection) -> Dict[str, Dict[str, Any]]:
        key = agent_log.file_of(conn)
        if key not in self.started_by:
            self.started_by[key] = home_reads.starts_of(conn)
        return self.started_by[key]

    def answers(self, conn: sqlite3.Connection) -> Dict[str, Answered]:
        key = agent_log.file_of(conn)
        if key not in self.stored:
            self.stored[key] = agent_records.answers_given(conn)
        return self.stored[key]

    def close(self) -> None:
        for conn in self.opened.values():
            if conn is not None:
                conn.close()
        self.opened.clear()


def actors(group: GroupId, channels: Set[Any], started: List[Listed], given: Given = NOTHING) -> List[Dict[str, Any]]:
    """The agents `channels` of `gatherer`, each as home() has it, with `started`'s sessions of them (sessions.py's
    `list`) -- read for them alone, so at a small part of its cost; nothing is watched from it from now on (home()'s
    wakes stay as they were). sqlite3.Error: the group's database could not be read."""
    return [wire(a) for a in entries(group, channels, started, given)]


def entries(group: GroupId, channels: Set[Any], started: List[Listed], given: Given = NOTHING) -> List[Entry]:
    """`actors`' agents as the read's Entries (records.py), before they are made the wire's records."""
    now = time.time()
    conn = store.group_db(group)
    mine = [s for s in started if s.agent.group == group and s.agent.id in channels]
    starters: Dict[str, Dict[str, Dict[str, Any]]] = {}
    try:
        # A pane must not catch up or persist the workspace-wide index while reading one agent.
        listed = channels
        if conn is not None and paths.merged():
            groups = store_groups.of(conn)
            listed = {channel for channel in channels if groups.get(channel) == group}
        agents = home_reads.agents_of(conn, now, listed) if conn is not None and listed else []
        if conn is not None and {s.agent.id for s in mine} - {a.channel for a in agents}:
            starters[group] = home_reads.starts_of(conn, channels)
    finally:
        if conn is not None:
            conn.close()
    g: List[Dict[str, Any]] = [{"name": group, "agents": [Entry(read=a) for a in agents], "last": None}]
    with_started(g, mine, now, reading=given, starters=starters, channels=channels)
    return g[0]["agents"]                            # (what home() would watch: not from here)


def agent_record(group: GroupId, channel: str, started: List[Listed], given: Given = NOTHING) -> Optional[Dict[str, Any]]:
    """The agent's record as home() lists it -- `actors`' read of it alone, with `started`'s sessions of it -- or None:
    the group lists no such agent. What AgentAPI's agent_now makes its AgentNow of. sqlite3.Error: the group's
    database could not be read."""
    return next(iter(actors(group, {channel}, started, given)), None)


def _selected(registry: Optional["Started"], channels: Sequence[AgentId]) -> List[Listed]:
    if not registry:
        return []
    selected: List[Listed] = []
    for channel in channels:
        try:
            selected.append(who.session(registry, channel))
        except NotFound:
            pass  # Externally started agents have history without a runtime session.
    return selected


def agent_now(registry: Optional["Started"], group: GroupId, agent: AgentId, given: Given = NOTHING) -> AgentNow:
    """`agent_record`'s read, with the platform's sessions (none, where it runs none), as AgentAPI's AgentNow (records.py's
    `now_of_entry`: its state's version, context and recap with it): NotFound where the home lists no such agent of
    the group; Refused where its database could not be read."""
    try:
        found = entries(group, {agent}, _selected(registry, [agent]), given)
    except sqlite3.Error as exc:
        _down(exc)
        raise Refused(f"{group}'s records were not read: {exc}") from exc
    if not found:
        raise NotFound(f"no agent {agent} in {group}")
    return now_of_entry(group, found[0])


def home_records(registry: Optional["Started"], group: GroupId, agents: Sequence[AgentId],
                 given: Given = NOTHING) -> List[Dict[str, Any]]:
    """The records of those agents of the group, each with its session, as the home lists them
    (`actors`): read for them alone."""
    try:
        return actors(group, set(agents), _selected(registry, agents), given)
    except sqlite3.Error as exc:
        _down(exc)
        raise Refused(f"{group}'s records were not read: {exc}") from exc


def group_agents(group: GroupId, started: List[Listed], given: Given = NOTHING) -> List[Dict[str, Any]]:
    """Every agent of `gatherer`, each as home() has it, with `started`'s sessions of it (sessions.py's `list`) -- the
    group read alone; nothing is watched from it from now on (home()'s wakes stay as they were). [] for a group
    with no database yet but for its sessions started here. sqlite3.Error: its database could not be read."""
    now = time.time()
    conn = store.group_db(group)
    named: Dict[str, Dict[str, NameRead]] = {}
    starters: Dict[str, Dict[str, Dict[str, Any]]] = {}
    try:
        agents = indexed(conn, now, placement.members(conn, group)) if conn is not None else []
        mine = [s for s in started if s.agent.group == group]
        if conn is not None and {s.agent.id for s in mine} - {a.channel for a in agents}:
            named[group] = home_reads.names_of(conn)
            starters[group] = home_reads.starts_of(conn)
    finally:
        if conn is not None:
            conn.close()
    g: List[Dict[str, Any]] = [{"name": group, "agents": [Entry(read=a) for a in agents], "last": None}]
    with_started(g, mine, now, named, reading=given, starters=starters)
    return [wire(a) for a in g[0]["agents"]]       # (what home() would watch: not from here)


def indexed(conn: sqlite3.Connection, now: float, only: Optional[Set[Any]]) -> List[AgentRead]:
    """The agents `only` of `conn`'s database (None: every one), as `_agents` reads them: from its index (home_index.py),
    caught up first -- what the database's size no longer costs."""
    from lighthouse.agents.knowledge.agents import home_index
    return home_index.of(conn).agents(conn, only, now)


class Kept:
    """The home's agents, kept between its reads (home()'s `kept`): each database's index (home_index.py), brought up to
    date at every read from the rows written since -- by row id, so a notification lost delays a change and never loses
    it -- and told by ag's notifications only of what changes in place with no new row: a read's sizes counted after its
    call (ag's "counts", which names the read, not its channel). Nothing is read whole again for what time alone
    changes: each recorded process's liveness is asked at every read, and the processes seen running are watched
    (feed.py's `watch_processes`), which rings once one ends; a turn gone stale is the reducer's, rung at its time
    (`wake_at`). Only what ag records of each agent is kept: nothing of the reader's own (what they hid, named, saved or
    looked at: the application's, read with every home) nor the apps' records, read with every home too."""

    def changed(self, group: Optional[GroupId], channel: Optional[str], what: str = "", row: Optional[int] = None) -> None:
        """Something of `gatherer` (its directory's name; None: any) changed, for `channel` (None: not named) -- `what`
        ag wrote, `row` its row (lighthouse/agents/context/notify.py's)."""
        if what == "counts":
            from lighthouse.agents.knowledge.agents import home_index
            try:
                file = store.history_files(group)[0] if group else None
            except FileNotFoundError:
                return
            home_index.counted(file, channel, row)

    def agents(self, conn: sqlite3.Connection, group: GroupId, now: float) -> List[AgentRead]:
        """The group's agents as `_agents` reads them, newest created first: the caller's to change. sqlite3.Error:
        its database could not be read."""
        from lighthouse.agents.knowledge.agents import home_index
        return home_index.of(conn).agents(conn, placement.members(conn, group), now)


def with_started(groups: List[Dict[str, Any]], started: List[Listed], now: Optional[float] = None,
                 named: Optional[Dict[str, Dict[str, NameRead]]] = None, newest: bool = False,
                 stored: Optional[Dict[str, Dict[str, Answered]]] = None, reading: Given = NOTHING,
                 starters: Optional[Dict[str, Dict[str, Dict[str, Any]]]] = None, channels: Optional[Set[Any]] = None) -> None:
    """Each session started here on its agent's record (each group's `agents` the read's Entries: its `session`); one
    with no message yet listed all the same, with the name the reader gave it (`named`: {gatherer: names}), if any, and
    the agent that started it (`starters`: {gatherer: {channel: its `started_by` record}}), if one did. Then
    every agent's status (status.py's `with_states`). `newest`: the home's index was caught up by this read (home()'s,
    with a `Kept`), so what an answer became is looked for again only in an agent written to since it was last looked
    for (`answer_result`'s `newest`). `stored`: each group's stored answers, read for all its sessions at once
    ({group: answers_given}); else each session's read for it (`_answer_given`)."""
    now = time.time() if now is None else now
    by_name = {g["name"]: g for g in groups}
    # each coordinator agent named after its scope: "Figures coordinator"; over a group, its title
    named_agents = [s.agent for s in started if s.agent.role == COORDINATOR]
    coordinators = reading.coordinator_names(named_agents, reading.titles() or {}) if named_agents else {}
    listed_in: Dict[str, Dict[str, Entry]] = {}     # each group's agents by id, as a session asks for its own
    # (step 43) the agents other instances run: their sessions' terminals read from their rows (`session_of`), and their
    # processes not asked after on this machine (`with_states`)
    places = reading.places_for(channels) if channels is not None and reading.places_for else reading.places()
    not_kept = reading.not_kept()
    for listed in started:
        s, now_held = listed.agent, listed.now
        g = by_name.get(s.group)
        if g is None:                    # a new group: ag makes it on the session's first call -- or an actor's
            #                              group of one, started on its own before its record is in (groups.py's)
            g = by_name[s.group] = {"name": s.group, "policy": None, "agents": [], "last": None,
                                    **({"alone": True} if str(s.group).startswith(placement.ALONE) else {})}
            groups.append(g)
        mine = listed_in.get(s.group)
        if mine is None:
            mine = listed_in[s.group] = {x.read.channel: x for x in reversed(g["agents"])}   # (the first of a channel)
        a = mine.get(s.id)
        if a is None:
            by, subagent = home_reads.started(((starters or NO_OBJECT).get(s.group) or NO_OBJECT).get(s.id))
            a = mine[s.id] = Entry(read=AgentRead(channel=s.id, cwd=s.cwd, harness=s.harness,
                                                  name=((named or NO_OBJECT).get(s.group) or NO_OBJECT).get(s.id),
                                                  last=agent_log.seconds(s.created_at), started=True,
                                                  started_by=by, subagent=subagent))
            g["agents"].append(a)
        session = a.session = view_agents.session_of(listed, places.get(s.id), not_kept.get(s.id))
        role = session["role"]                   # (as AgentAPI says it: an attachment's, its JSON)
        if role:                                 # a coordinator agent: named after its scope unless the reader named it
            a.role = role
            if role == COORDINATOR and (a.read.name.by if a.read.name is not None else None) != "user":
                a.read.name = NameRead(text=coordinators.get(s.id, COORDINATOR_NAME), by="platform")
        given = (now_held.answer if now_held is not None else None) or \
            (stored[s.group].get(a.channel) if stored and s.group in stored
             else agent_records.answer_given(s.group, a.channel))   # kept, should it restart
        if given:                                # the last answer typed from the page: what the harness made of it
            row = view_status.newest_row(s.group, a.channel) if newest else None
            result = view_status.answer_result(s.group, a.channel, given.call, newest=row)
            a.answer = {**given.said(), "result": view_parts.clip(result, view_status.ASK_CHARS) if result else None,
                        "recorded": asks.recorded(result, given.expect or [])}
        if a.read.holder is not None and paths.runs_under(a.read.holder.pid,
                                                          now_held.pid if now_held is not None else None):
            a.read.holder.platform = True          # the platform's own agent or terminal (or a process under it)
        a.read.created = min((x for x in (a.read.created, agent_log.seconds(s.created_at)) if x), default=None)
    # The workspace follower catches up every agent and can be saving its snapshot upstream.
    # A pane takes its ready states or replays just those channels on the local log.
    view_status.with_states(groups, now, reading.follower, {listed.agent.id: listed for listed in started},
                            selected=channels is not None, elsewhere=set(places))   # (their processes not this machine's)
    with_instances(groups, places)
    for g in groups:                  # newest created first, as `_agents` has them
        for a in g["agents"]:
            a.chattable = view_status.chattable(a)
            g["last"] = max(g["last"] or 0, a.read.last or 0) or None
        listed_agents: List[Entry] = g["agents"]
        listed_agents.sort(key=lambda a: a.read.created or 0, reverse=True)


def with_instances(groups: List[Dict[str, Any]], places: Dict[str, Dict[str, Any]]) -> None:
    """(step 43, I3) Each agent another Lighthouse instance of the server runs, said so (Entry's `instance`: its name, its
    folder, whether it is up). One whose instance is down -- the router says so, past its grace -- is no longer running,
    whatever its last state said: nothing of it runs while its instance is stopped (its status the idle one's, nothing
    asked, nothing in the background) -- one closed staying closed (step 45: a removed instance's agent, closed from
    here, is down for good). A whole home's agents are its own: nothing changes."""
    if not places:
        return
    for g in groups:
        for e in g["agents"]:
            place = places.get(e.read.channel)
            if place is None:
                continue
            e.instance = place
            if place["up"] is False and e.stated and e.status != status_words.CLOSED:
                e.status, e.running, e.asking, e.background, e.turn_over = "idle", False, None, [], True


def snapshot(started: List[Listed], given: Given = NOTHING) -> Dict[str, Any]:
    """The agents' part of a page that stands alone (`lighthouse --out`): the home (`home`, of the sessions `started`),
    every agent over time, and the last read's contents of each (by kind, and item by item). The application folds in
    its own (application_layer/server/views/home.py's `snapshot`: the reader's records, its apps, the avatars)."""
    h = home(started, given=given)
    llm = view_reads.llm_calls()
    agents, reads, contexts = {}, {}, {}
    for g in h["gatherers"]:
        for a in g["agents"]:
            detail = view_reads.agent(g["name"], a["channel"], llm)
            agents[f"{g['name']}\u0000{a['channel']}"] = detail
            if detail.get("reads"):
                rid = detail["reads"][-1]["read_id"]
                reads[f"{g['name']}\u0000{rid}"] = view_reads.read(g["name"], rid)
                contexts[f"{g['name']}\u0000{rid}"] = view_reads.context(g["name"], rid)
    return {"home": h, "agents": agents, "reads": reads, "contexts": contexts}
