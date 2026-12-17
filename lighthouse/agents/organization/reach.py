"""Who an agent reaches (DESIGN.md, "Step 19b": coordination): the asker found by its id, the agents it can name, and
the coordinator agents over and under it -- what every `lighthouse actors` answer starts from (coordination/README: actors.py's
actions, watches.py's watches, and the view's reads, service/listing.py, are given one Reacher).

    Reacher(started, application, records)
        asker(actor)             (its group, the asker as an agent, its group's agents)
        reach(actor)             what it reaches (Reach): an actor -- its group's actors, and the coordinator agents
                                 whose scopes cover it, nearest first; a coordinator agent -- the agents its scope
                                 covers (of its group, and of any group those it names: a folder's, since step 35's
                                 untie; on its own, of the groups it covers whole), and the coordinator
                                 agents whose scopes its own includes (under) or that include it (over)
        find(group, ref, agents), target(reach, ref), locate(reach, ref), nearest(reach, with_)
                                 the agent a reference names: an id or its start, a name, `coordinator`; in any group
                                 of the home; the coordinator agent of the smallest scope over the asker and others
        scopes(rows)             every coordinator agent's scope (scopes.py's Scopes), each agent's group as the log
                                 has it now

`started`: the agents started here, as execution lists them (protocols/execution.py's Started: the runtime's
registry); `application`: the application's side (what is saved, the apps);
`records`: what the reacher reads of agents, from the view, handed in where the agent layer is wired
(service/process.py): `group(group, rows)`, a group's agents as the home lists them; `of(group, channels, rows)`, some
of them; `latest(group, channel, cwd)`, an agent's latest turn (protocols/organization.py's Records:
service/listing.py's). Organization imports neither knowledge nor execution (tests/test_layers.py): it is given these.
How an agent is shown to another (`shown`) and a message as a list says it (`unwrapped`) are the agent service's
(service/listing.py, messages.py).
"""

import dataclasses
import json
import sqlite3
from typing import Any, Dict, List, Mapping, NamedTuple, Optional, Tuple

from lighthouse.agents.organization import scopes
from lighthouse.agents.organization.errors import CoordinationError  # noqa: F401 - named here for the rest
from lighthouse.agents.organization.scopes import Scopes, alone as _alone
from lighthouse.agents.model import status as status_words
from lighthouse.agents.model.agent import ACTOR_VAR, Agent, GroupId, Listed
from lighthouse.agents.model.agent import COORDINATOR as ROLE_COORDINATOR
from lighthouse.agents.model.home_agent import HomeAgent
from lighthouse.agents.model.scope import Scope
from lighthouse.agents.model.ports import Application
from lighthouse.agents.protocols.execution import Started
from lighthouse.agents.protocols.organization import Records as Records   # what it is handed of knowledge
from lighthouse.agents.model import agent as kept_agents
from lighthouse.agents.organization import members as store_groups, kept_scopes
from lighthouse.agents.model.group import ALONE  # noqa: F401 - an agent on its own's group of one
from lighthouse.core import home as lighthouse_home


COORDINATOR = str(ROLE_COORDINATOR)       # the role of a coordinator agent, as its session's row says it
ALIASES = ("gatherer", "gatherer-agent", "coordinator")   # what `send`, `show` and `when` take for a coordinator agent
ASKED_CHARS = 300               # the most of what an actor was asked, in a list
SAID_CHARS = 1500               # the most of what it said last, in `show` and a watch's message



class Reach(NamedTuple):
    """Who asks, and what it reaches (Coordination's `_reach`)."""
    g: str                          # the asker's group (a coordinator agent's over several groups: its own, `self:<id>`)
    me: HomeAgent                   # the asker, as an agent
    agents: List[HomeAgent]         # what it can name: it first, then the others (module doc), each with its `group`
    coordinator: Optional[str]      # the asker's id, a coordinator agent's; None for an actor
    scopes: Scopes                  # every coordinator agent's scope
    rows: List[Listed]              # the platform's sessions
    over: List[HomeAgent]           # the coordinator agents over it, the nearest first
    inside: List[HomeAgent]         # a coordinator agent's: those under it

    @property
    def label(self) -> Optional[str]:
        """A coordinator agent's scope's label; None for an actor."""
        return self.scopes.of(self.coordinator).label if self.coordinator else None


def _said(label: str) -> str:
    return label if label == "everything" else json.dumps(label)


def none_over(sc: Reach, named: List[str], alone: bool = False) -> str:
    """Why no coordinator agent got a message (Coordination's `send`), and what to do then."""
    tell = "Tell the user about it here." if sc.coordinator else (
        "Stop changing what the conflict touches, and end your turn telling the user about it -- what it touches, the "
        "other agent's id, and how you found it: they can settle it, or start a coordinator agent over a folder that "
        "holds you both.")
    you = f"your scope {_said(sc.label or '')}" if sc.coordinator else "you"
    if not named:
        return f"No coordinator agent is over {you}: nothing was sent. " + (tell if sc.coordinator else (
            "If your work conflicts with another agent's, give its id (`--with <id>`) all the same, then: " + tell[0].lower() + tell[1:]))
    who = ("agent " + named[0]) if len(named) == 1 else "agents " + scopes._and(named)  # pyright: ignore[reportPrivateUsage]
    where = "one of you works on its own" if alone else "no coordinator agent's scope holds you all"
    return f"No coordinator agent is over {you} and {who}: {where}. Nothing was sent. {tell}"


def kept_as(a: HomeAgent, keys: Mapping[str, Any]) -> Optional[str]:
    """The channel the actor `a` is kept as, of {channel: ...} (saved, or filed): its own, else the one it was started
    under (a codex session's from before `ag --channel`, renamed to its thread since), as the page's `savedAs` finds it;
    None: not kept there."""
    started = a.started_as
    return a.id if a.id in keys else started if started and started in keys else None


def name_of(a: Optional[HomeAgent]) -> Optional[str]:
    return a.name if a is not None else None


def clip(text: Optional[str], chars: int) -> Optional[str]:
    if not text:
        return None
    text = str(text).strip()
    return text if len(text) <= chars else text[:chars].rstrip() + "…"


class Reacher:
    """Who reaches whom (module doc)."""

    def __init__(self, started: Started, application: Application, records: Records):
        self.started, self.application, self.records = started, application, records

    def saved(self, group: GroupId) -> Dict[str, Any]:
        """{channel: when saved} of `gatherer`'s actors: the application's."""
        return self.application.saved(group)

    def scopes(self, rows: Optional[List[Listed]] = None) -> Scopes:
        """Every coordinator agent's scope, as the store keeps them, and an agent's group as the log has it now (the
        home's one database's records), else as its session's row does."""
        kept = [r.agent for r in (self.started.list() if rows is None else rows)]
        now_in, by_row = store_groups.now(), {a.id: a.group for a in kept}
        started = kept_agents.aliases(kept)

        def group_of(agent: str) -> Optional[str]:
            agent = started.get(agent, agent)
            return now_in.get(agent) or by_row.get(agent)
        return Scopes(kept, kept_scopes.every(), group_of)

    def asker(self, actor: str) -> Tuple[str, HomeAgent, List[HomeAgent]]:
        """(its group, the asker as an agent, the group's agents) for the actor whose id is `actor`: a whole id (or the
        one it was started under) among the sessions, then a whole id among the groups' agents (one not run here: in
        its group), and only then an id's start (`lighthouse actors --as <start>`) -- as `find` and `locate` take them."""
        actor = (actor or "").strip()
        if not actor:
            raise CoordinationError("which agent asks? Run `lighthouse agents` from an agent's shell: its harness says which "
                                    f"session it is (or set {ACTOR_VAR})")
        rows = self.started.list()
        now_in = store_groups.now()              # an agent's whole id first (one not run here: in its group), then
        row, _ = kept_agents.named([r.agent for r in rows], actor, now_in)   # its id's start, where it names one alone
        channel = row.id if row else actor
        asked: List[Any] = [row.group] if row else [now_in[actor]] if actor in now_in else store_groups.group_names()
        for g in asked:                          # (a record's group: a name, as the log's records say)
            try:
                agents = self.records.group(g, rows)
            except sqlite3.Error:
                continue
            mine = [a for a in agents if a.id == channel] or [a for a in agents if a.id.startswith(channel)]
            if len(mine) == 1:
                return g, mine[0], agents
        raise CoordinationError(f"no agent {actor} in this platform's home ({lighthouse_home.LIGHTHOUSE})")

    @staticmethod
    def is_coordinator(a: Optional[HomeAgent]) -> bool:
        return a is not None and a.coordinator

    def find(self, group: GroupId, ref: str, agents: List[HomeAgent]) -> Optional[HomeAgent]:
        """The agent `ref` names among `agents`: an alias of a coordinator agent (the first among them; None for none),
        an id or its start, the id it was started under, or a name."""
        ref = (ref or "").strip()
        if not ref:
            raise CoordinationError("which agent? Give its id (`lighthouse agents` lists them), or `coordinator` for the "
                                    "coordinator agent over you")
        if ref.lower() in ALIASES:
            return next((a for a in agents if a.coordinator), None)
        exact = [a for a in agents if ref in a.ids()]
        if exact:
            return exact[0]
        starts = [a for a in agents if any(x.startswith(ref) for x in a.ids())]
        if len(starts) == 1:
            return starts[0]
        if len(starts) > 1:
            raise CoordinationError(f"{ref} starts {len(starts)} agents' ids: give more of it")
        named = [a for a in agents if a.name and a.name.lower() == ref.lower()]
        if len(named) == 1:
            return named[0]
        raise CoordinationError(f"no agent {ref} " + ("in your scope" if any(a.coordinator and a.you
                                                                              for a in agents) else "in the group")
                                + (f" ({len(named)} have that name)" if named else ""))

    def reach(self, actor: str) -> Reach:
        """Who asks (`_asker`), and what it reaches (module doc): its group's actors, and the coordinator agents whose
        scopes cover it; a coordinator agent's, the actors its scope covers -- of its group, or, on its own, of the
        groups it covers whole -- and the coordinator agents whose scopes its own includes, or that include it. Each
        agent with its `group`, and a coordinator agent's with its scope's label (`over`)."""
        g, me, agents = self.asker(actor)
        rows = self.started.list()
        sc = self.scopes(rows)
        for a in agents:
            if a.group is None:
                a.group = g
        if me.coordinator:
            mine = sc.of(me.id)
            reach: List[HomeAgent] = []
            if _alone(g):                        # on its own: the agents of the groups its scope covers whole
                for x in sc.groups_read(me.id, store_groups.group_names()):
                    try:
                        reach += [dataclasses.replace(a, group=x) for a in self.records.group(x, rows)]
                    except sqlite3.Error:
                        continue
            else:
                reach = [a for a in agents if sc.covers(mine, a.id, g, a.started_as)]
            reach += self._named_elsewhere(mine, reach, rows, g)  # actors the folder names, whatever their group
            under, over = sc.under(me.id), sc.above(me.id)
            reach = [a for a in reach if not a.coordinator or a.id in set(under)]
        else:
            over = sc.over(me.id, g, me.started_as)
            reach = [a for a in agents if not a.coordinator]
            under = []
        mine_ids = {a.id for a in reach}
        by_id = {r.agent.id: r.agent for r in rows}
        extra = [self.agent_of(by_id[c], rows, agents) for c in over + under if c not in mine_ids and c in by_id]
        reach = [a for a in reach if a.id != me.id] + extra
        for a in reach + [me]:
            if a.coordinator:
                a.over = sc.of(a.id).label
        me.you = True
        found = {a.id: a for a in reach}
        return Reach(g, me, [me] + reach, me.id if me.coordinator else None, sc, rows,
                     [found[c] for c in over if c in found], [found[c] for c in under if c in found])

    def _named_elsewhere(self, mine: Scope, have: List[HomeAgent], rows: List[Listed],
                         g: GroupId) -> List[HomeAgent]:
        """(Step 35's untie) The agents of groups other than `g` that a scope names by their ids (`agents`: a folder's
        coordinator agent's, the actors filed under the folder, whatever their group -- the application's), each read
        from its own group, its group with it."""
        named = set(mine.agents)
        if not named:
            return []
        seen = {a.id for a in have}
        out: List[HomeAgent] = []
        for r in rows:
            x = r.agent
            if x.id in seen or x.group == g or not (x.id in named or (x.started_as and x.started_as in named)):
                continue
            seen.add(x.id)
            out.append(self.agent_of(x, rows))
        return out

    def agent_of(self, row: Agent, rows: List[Listed], among: Optional[List[HomeAgent]] = None) -> HomeAgent:
        """The agent `row` (the store's) as the home lists it, with its group: one of `among`, else read from its
        group (`rows`: the platform's sessions, as the home is read with them)."""
        found = next((a for a in among or [] if a.id == row.id), None)
        if found is not None:
            return found
        try:
            got = next((a for a in self.records.group(row.group, rows) if a.id == row.id), None)
        except sqlite3.Error:
            got = None
        got = got or HomeAgent(id=row.id, agent=row, harness=row.harness, cwd=row.cwd, status=status_words.IDLE,
                               role=row.role)
        return dataclasses.replace(got, group=row.group)

    def target(self, sc: Reach, ref: str) -> HomeAgent:
        """The agent `ref` names in the reach: a coordinator agent's alias, the nearest over the asker."""
        if (ref or "").strip().lower() in ALIASES:
            if not sc.over:
                raise CoordinationError(none_over(sc, []))
            return sc.over[0]
        got = self.find(sc.g, ref, sc.agents)
        if got is None:                          # (`find` names one, or raises: but for a coordinator agent's alias)
            raise CoordinationError(none_over(sc, []))
        return got

    def sender(self, sc: Reach) -> Dict[str, Any]:
        if sc.me.coordinator:
            return {"kind": "coordinator", "id": sc.me.id, "over": sc.scopes.of(sc.me.id).label}
        return {"kind": "actor", "id": sc.me.id, "name": sc.me.name}

    def nearest(self, sc: Reach, with_: List[str]) -> HomeAgent:
        """The coordinator agent of the smallest scope over the asker and the actors `with_` names (module doc): one
        whose scope covers each of them -- a coordinator agent asking, includes its own scope -- the asker not."""
        named: List[str] = []
        others: List[Tuple[str, Optional[str], Optional[str]]] = []
        for ref in with_:
            ch, g, started_as = self.locate(sc, ref)
            if ch == sc.me.id:
                raise CoordinationError("--with names you: give the other agent's id")
            named.append(ch)
            others.append((ch, g, started_as))
        me = sc.me.id
        mine = sc.scopes.of(me) if sc.coordinator else None

        def holds(c: str) -> bool:
            scope = sc.scopes.of(c)
            if mine is not None:
                if not sc.scopes.includes(scope, mine):
                    return False
            elif not sc.scopes.covers(scope, me, sc.g, sc.me.started_as):
                return False
            return all(g is not None and sc.scopes.covers(scope, ch, g, started_as) for ch, g, started_as in others)
        c = sc.scopes.smallest(x for x in sc.scopes.coordinators if x != me and holds(x))
        if c is None:
            raise CoordinationError(none_over(sc, named, alone=any(g is None for _, g, _ in others)
                                               or (mine is None and _alone(sc.g))))
        found = next((a for a in sc.over if a.id == c), None)
        if found is None:
            found = self.agent_of(sc.scopes.rows[c], sc.rows)
            found.over = sc.scopes.of(c).label
        return found

    def locate(self, sc: Reach, ref: str) -> Tuple[str, Optional[str], Optional[str]]:
        """(its channel, its group, the id it was started under) of the actor `ref` names, in any group of the home:
        one the asker reaches, else by its id or its start (the store's groups.py `now`, the sessions started here)."""
        try:
            a = self.find(sc.g, ref, sc.agents)
        except CoordinationError:
            a = None
        if a is not None and not a.coordinator:
            return a.id, a.group or sc.g, a.started_as
        where = dict(store_groups.now())
        started = {r.agent.id: r.agent for r in sc.rows}
        for r in sc.rows:
            where.setdefault(r.agent.id, r.agent.group)
        as_of = kept_agents.aliases(started.values())
        ch = as_of.get(ref) or (ref if ref in where else None)
        if ch is None:
            some = sorted({c for c in where if c.startswith(ref)} | {as_of[k] for k in as_of if k.startswith(ref)})
            if len(some) > 1:
                raise CoordinationError(f"{ref} starts {len(some)} agents' ids: give more of it")
            ch = some[0] if some else None
        if ch is None:
            raise CoordinationError(f"no agent {ref} in this home: give the other agent's id, as a file-change notice "
                                    "or `lighthouse agents who <file>` names it")
        group = where.get(ch)
        return ch, None if str(group or "").startswith(ALONE) else group, started[ch].started_as if ch in started else None
