"""Organization: which agents share context (groups) and whom a coordinator agent coordinates (scopes) -- DESIGN.md,
"Groups and scopes" -- done with today's code: groups made, moved, merged and split (groups.py, and sessions.py's
`new_group`), and the coordinator agents' scopes (the store's scopes.py, coordination's). The list's folders are the
application's (application_layer/server/folders/): it names the agents a change takes, and files them after.

Each change rings every open page's list once it is made. A command whose answer the page reads answers today's:
`make_group` the group made, a change of groups what it moved. Today's refusals -- a GroupError, a SessionError, a
CoordinationError: ValueErrors -- are Refused, their text the reason. A change of groups reads the application's
records and tells it what it did through the application's side the parts hold (application.py: groups.py's
`Groups`).

Transitional calls (DESIGN.md's table), what today's routes answer until the stage that removes them:

    move_plan(...), merge_plan(...)       what a move or a merge would do, for the page to ask first (stage 6)
"""

import contextlib
from typing import Any, Callable, Dict, List, Optional, Sequence


from lighthouse.agents.model.errors import Invalid, NotFound, Refused
from lighthouse.agents.protocols.agent_api import AgentId, Covering, Scope, Version
from lighthouse.agents.protocols.organization import GroupChanges
from lighthouse.agents.model import scope as domain_scope
from lighthouse.agents.model.plain import plain
from lighthouse.agents.model.agent import GroupId
from lighthouse.agents.service.handlers.parts import AgentParts
from lighthouse.agents.service.handlers.today import today_errors


@contextlib.contextmanager
def _refused():
    """today_errors, and today's other refusals (a ValueError: a group's): Refused, the reason its text."""
    try:
        with today_errors():
            yield
    except ValueError as exc:
        raise Refused(str(exc)) from exc


def _ring(parts: AgentParts) -> None:
    """Every open page's list read again: what it shows of the groups changed."""
    if parts.hub is not None:
        parts.hub.ring(None, what="list")


class OrganizationCalls:
    parts: AgentParts
    _version: Callable[[], Version]                         # LocalAgentAPI's

    def _groups(self) -> GroupChanges:
        """The changes of groups, with the application's side the parts hold and execution's facts."""
        return self.parts.organization.group_changes(self.parts.application, self.parts.runtime)

    # -- groups --------------------------------------------------------------------------------------------------------

    def make_group(self, name: str, *, as_title: bool = False) -> Dict[str, Any]:
        """A new group, made by `ag new` -> {group: its name, title}: named `name`, its title that name (sessions.py's
        `new_group`), Refused for a name ag does not take, or one a group has. `as_title`: `name` is what the reader
        calls it -- the group named after it as ag takes a name, one no group has, `name` kept as its title where that
        differs -- and the list rung (groups.py's `make`)."""
        if not as_title:
            with _refused():
                made = self.parts.runtime.new_group(name)
            return {"group": made["name"], "title": made["name"]}
        with _refused():
            made = self._groups().make(name)
        _ring(self.parts)
        return made

    def move(self, agents: Sequence[AgentId], group: GroupId, *, source: Optional[str] = None) -> Dict[str, Any]:
        """groups.py's `move`: the agents of `source` moved to `group` -- the rest of each one's task, and the apps that
        go with them, too -> {actors, apps, joined, from, to}."""
        if source is None:
            raise Invalid("whose agents? `source`: the group they are in")
        with _refused():
            moved = self._groups().move(source, group, list(agents))
        _ring(self.parts)
        return moved

    def merge_groups(self, source: str, into: str) -> Dict[str, Any]:
        """groups.py's `merge`: every agent of the group `source` moved into `into`, its log joined to the other's,
        everything of it going too -> {group, actors, apps, joined, from}."""
        with _refused():
            merged = self._groups().merge(source, into)
        _ring(self.parts)
        return merged

    def split_group(self, group: GroupId, agents: Sequence[AgentId], into: Optional[str], *,
                    settings: bool = False) -> Dict[str, Any]:
        """The agents of `group` made a group of their own, named after `into` (what the reader calls it, as
        `make_group`'s `as_title`), the rest of their tasks with them (groups.py's `split`) -- `settings`: given
        `group`'s settings -- or, `into` None, one agent on its own (`alone`) -> {group, actors, apps, from, ...}."""
        with _refused():
            if into is not None:
                made = self._groups().split(group, list(agents), into, settings)
            elif len(agents) == 1:
                made = self._groups().alone(group, agents[0])
            else:
                raise Invalid("which agent? One agent at a time goes on its own; several are split `into` a group")
        _ring(self.parts)
        return made

    # -- scopes --------------------------------------------------------------------------------------------------------

    def _coordination(self):
        coordination = self.parts.coordination
        if coordination is None:
            raise Refused("this platform runs no coordinator agents")
        return coordination

    def set_scope(self, coordinator: AgentId, scope: Scope) -> Version:
        """Whom the coordinator agent coordinates from now on: `scope`, whole (a repeat changes nothing): its reach and
        that of every agent it covers, its role record (the groups it reads, on its own) put in again where that
        changed (coordination's actors.py `set_scope`). The list rung where it changed (its name follows its label). NotFound
        for no coordinator agent of that id."""
        with today_errors():
            try:
                changed = self._coordination().set_scope(coordinator, domain_scope.Scope.from_dict(plain(scope)))
            except ValueError as exc:
                raise NotFound(str(exc)) from exc
        if changed:
            _ring(self.parts)
        return self._version()

    def scopes(self) -> Dict[str, Scope]:
        """{coordinator agent: its scope}, of every coordinator agent: an empty one where none is set."""
        sc = self._coordination().scopes()
        return {c: Scope.from_dict(sc.of(c).to_dict()) for c in sc.coordinators}

    def covering(self, agent: AgentId) -> List[Covering]:
        """The coordinator agents whose scopes cover the agent, the nearest first (the smallest scope; of two equal ones,
        the older coordinator agent's) -- a coordinator agent's, those whose scopes include its own."""
        coordination = self._coordination()
        rows = self.parts.execution.list()
        sc = coordination.scopes(rows)
        if agent in sc.rows:
            over = sc.above(agent)
        else:
            row = next((r.agent for r in rows if agent in (r.agent.id, r.agent.started_as)), None)
            group = sc.group_of(agent) or (row.group if row is not None else None)
            over = sc.over(row.id if row else agent, group, row.started_as if row is not None else None)
        return [Covering(coordinator=c, scope=Scope.from_dict(sc.of(c).to_dict())) for c in over]

    # -- transitional (module doc) --------------------------------------------------------------------------------------

    def move_plan(self, agents: Sequence[AgentId], group: GroupId, *, source: Optional[str] = None) -> Dict[str, Any]:
        """What `move` would do, nothing done, for the page to ask first (groups.py's `plan`): {actors, from, to,
        before, after, apps}."""
        if source is None:
            raise Invalid("whose agents? `source`: the group they are in")
        with _refused():
            return self._groups().plan(source, group, list(agents))

    def merge_plan(self, source: str, into: str) -> Dict[str, Any]:
        """What `merge_groups` would do, nothing done, for the page to ask first (groups.py's `merge_plan`): {from, to,
        actors, before, apps}."""
        with _refused():
            return self._groups().merge_plan(source, into)
