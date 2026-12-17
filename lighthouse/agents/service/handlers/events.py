"""An agent's events and what is its own beside them (DESIGN.md, "Step 11b: the plan"): `events`, `event_body` (the
History group) and `agent_now` (the Agents group) -- the queries an app makes its own view of an agent from, as Chat's
backend does, where the agent layer makes no conversation of them.

    events(agent, group=, ...)     a page of its events from a cursor (the view's events.events)
    event_body(agent, row, path)   one body of an event, whole: what a page's preview cut (events.event_body)
    turn_files(agent, start, ...)  a turn's files, without their lines, and its commands, or a part of them (turn_files.turn_files)
    turn_file(agent, start, ..., path)   one file of them, its sources with their lines (turn_files.turn_file)
    turn_counts(agent, starts, ...)  what each of a run of turns did: {counts} (turn_files.turn_counts)
    agent_now(agent, group=)       its record as the home lists it, read for it alone, as an AgentNow: the status the
                                   Sidebar shows, the runtime's queue and terminal (the view's status.agent_now)
"""

from typing import Any, Callable, Dict, Optional, Sequence

from lighthouse.agents.protocols.agent_api import AgentId, AgentNow, EventPage
from lighthouse.agents.knowledge.history import events as view_events
from lighthouse.agents.model.agent import GroupId
from lighthouse.agents.model.errors import NotFound

from lighthouse.agents.service.handlers.parts import AgentParts


class EventsCalls:
    _given: Callable[[], Any]                               # LocalAgentAPI's
    parts: AgentParts

    def events(self, agent: AgentId, *, group: GroupId, after: int = 0, before: Optional[int] = None,
               types: Optional[Sequence[str]] = None, skip: Optional[Sequence[str]] = None,
               limit: int = view_events.LIMIT, preview: Optional[int] = view_events.PREVIEW, stored: bool = False,
               reads_after: Optional[int] = None, newest: Optional[Dict[str, int]] = None, spans: bool = False,
               uncut: Optional[Sequence[str]] = None, tail: Optional[int] = None, openings: bool = False,
               digests: bool = False, scoped: bool = False) -> EventPage:
        """An agent's events, a page from a cursor (the view's events.events)."""
        fresh = scoped and after == 0 and self._starting_here(agent, group)
        page = self.parts.knowledge.events(group, agent, after=after, before=before, types=types, skip=skip,
                                           limit=limit, preview=preview, stored=stored, reads_after=reads_after,
                                           newest=newest, spans=spans, uncut=uncut, tail=tail, openings=openings,
                                           digests=digests, scoped=scoped, fresh=fresh)
        if scoped and page.source is not None:
            self.parts.forget_creation(agent)
        return page

    def _starting_here(self, agent: AgentId, group: GroupId) -> bool:
        if not self.parts.created_here(agent, group):
            return False
        try:
            session = self.parts.knowledge.session(self.parts.sessions, agent).agent
        except NotFound:
            self.parts.forget_creation(agent)
            return False
        if session.group == group and session.ended == 0 and session.turns == 0 and session.harness_id is None:
            return True
        self.parts.forget_creation(agent)
        return False

    def event_body(self, agent: AgentId, row: int, path: Sequence[Any], *, group: GroupId) -> Any:
        """One value of an event, whole (the view's events.event_body)."""
        return self.parts.knowledge.event_body(group, agent, row, path)

    def turn_files(self, agent: AgentId, *, group: GroupId, start: int, next: Optional[int] = None, floor: int = 0,
                   late: Optional[int] = None, cwd: str = "", left_out: Optional[Sequence[int]] = None, part: str = "all",
                   first: int = 0, last: Optional[int] = None, index: Optional[int] = None) -> Any:
        """A turn's files, without their lines, and its commands -- or the part of them `part` says (the view's
        turn_files.turn_files)."""
        return self.parts.knowledge.turn_files(group, agent, start, next, floor, late, cwd, left_out, part, first, last,
                                               index)

    def turn_file(self, agent: AgentId, *, group: GroupId, start: int, next: Optional[int] = None, floor: int = 0,
                  late: Optional[int] = None, cwd: str = "", left_out: Optional[Sequence[int]] = None,
                  path: str) -> Any:
        """One file of a turn's files, its sources each with its lines (the view's turn_files.turn_file)."""
        return self.parts.knowledge.turn_file(group, agent, start, next, floor, late, cwd, left_out, path)

    def turn_counts(self, agent: AgentId, *, group: GroupId, starts: Sequence[int], end: Optional[int] = None,
                    left_out: Optional[Sequence[int]] = None) -> Any:
        """What each of a run of turns did (the view's turn_files.turn_counts): {counts: [{row, calls, replied}]}."""
        return self.parts.knowledge.turn_counts(group, agent, starts, end, left_out)

    def agent_now(self, agent: AgentId, *, group: GroupId) -> AgentNow:
        """What is the agent's own now beside its events (the view's status.agent_now)."""
        return self.parts.knowledge.agent_now(self.parts.sessions, group, agent, self._given())
