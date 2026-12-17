"""History: events, event, transcript, read, group_events, tasks, find, picked_events, image, build, complete,
save_for_harness (DESIGN.md, "AgentAPI"): the reads of a group's log, each the view's (lighthouse/agents/knowledge/); ag
asked to build an agent's history (runtime/builds.py); the group's model asked of a prompt as a job (runtime/jobs.py);
and what it made saved where a harness reads it (runtime/saves.py). How the History view lays a group's history out, and
what it gives the model, are Chat's (apps/chat/backend/src/history/).

A read answers what the view's function does, its `{"error": ...}` for a group with no log yet included. Where a reader
reads a shape of the page's that is not a call's, a transitional call answers it (DESIGN.md, "Transitional calls"):
`read_by_kind`, `agent_history`, `event_parts`, `stored_events`, and `job` and `stop_job` until `changes` carries jobs."""

import contextlib
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lighthouse.agents.knowledge.history import group as group_view
from lighthouse.agents.execution.runtime.builds import BuildError
from lighthouse.agents.execution.runtime.saves import SaveRefused

from lighthouse.agents.model.agent import DEFAULT_HARNESS, GroupId, HarnessName
from lighthouse.agents.model.errors import NotFound, Refused
from lighthouse.agents.service.handlers.parts import AgentParts
from lighthouse.agents.service.handlers.today import today_errors


@contextlib.contextmanager
def _build_errors():
    """A build not asked (no agent named, ag not reached) as Refused, with its reason; a SessionError as
    `today_errors` makes it."""
    with today_errors():
        try:
            yield
        except BuildError as exc:
            raise Refused(str(exc)) from exc


class HistoryCalls:
    parts: AgentParts

    def detail(self, agent: str, *, group: GroupId) -> Dict[str, Any]:
        """Its calls and reads, its tasks, builds and checks, the group's model calls for it (the view's
        events.detail; the Server's call log, when it keeps one)."""
        calls = self.parts.calls.get() if self.parts.calls is not None else None
        return self.parts.knowledge.detail(group, agent, calls)

    def read(self, read_id: int, *, group: GroupId) -> Dict[str, Any]:
        """Every item the read put in the context, in order (the view's events.read)."""
        return self.parts.knowledge.read(group, read_id)

    def transcript(self, agent: str, *, group: GroupId, after: Optional[int] = None,
                   before: Optional[int] = None) -> Dict[str, Any]:
        """Its conversation, after row `after` or before row `before` (the view's events.transcript)."""
        return self.parts.knowledge.transcript(group, agent, after, before)

    def group_events(self, group: GroupId, *, agent: Optional[str] = None, after: int = 0, limit: int = group_view.LIMIT,
                     preview: int = group_view.PREVIEW) -> Dict[str, Any]:
        """The group's events after row `after` (the agent's alone, with one), light (the view's group.events)."""
        return self.parts.knowledge.group_events(group, agent, after, limit, preview)

    def tasks(self, group: GroupId, *, agent: Optional[str] = None) -> Dict[str, Any]:
        """Each agent's tasks and latest build (the view's tasks.tasks)."""
        return self.parts.knowledge.tasks(group, agent)

    def find(self, group: GroupId, query: str, *, agent: Optional[str] = None, around: int = group_view.AROUND,
             limit: int = group_view.FIND_LIMIT) -> Dict[str, Any]:
        """The events (the agent's alone, with one) whose words hold the query (the view's group.find)."""
        return self.parts.knowledge.find(group, query, agent, around, limit)

    def picked_events(self, group: GroupId, rows: Sequence[Any]) -> Dict[str, Any]:
        """The events picked, whole, in parts, with their agents' working directories and user messages (the view's
        group.picked)."""
        return self.parts.knowledge.picked(group, list(rows))

    def image(self, row: int, call_id: str, *, group: GroupId) -> Tuple[str, bytes]:
        """files.image: the image the call's result holds, as stored in event `row`."""
        got = self.parts.knowledge.image(group, row, call_id)
        if got is None:
            raise NotFound(f"no image of call {call_id} in event {row}")
        return got

    def build(self, agent: str, *, group: GroupId) -> Dict[str, Any]:
        """builds.build: ag asked to build the agent's history, once it has enough new; what ag says came of it."""
        with _build_errors():
            return self.parts.runtime.build(group, agent)

    def complete(self, group: GroupId, prompt: str, instruction: str, *, purpose: str = "complete",
                 agent: Optional[str] = None) -> str:
        """jobs.complete: the group's model asked, in the background, for what `instruction` says of `prompt`: the
        job's id (`job` answers what it is given, and once it is over, its answer)."""
        return self.parts.runtime.complete(group, prompt, instruction, purpose, agent).id

    def save_for_harness(self, kind: str, made: Dict[str, Any], target: str, *, directory: str = "",
                         harness: str = DEFAULT_HARNESS, version: str = "") -> Dict[str, Any]:
        """runtime/saves.py's `save`: planned, or written once the plan is the one seen; its refusals Refused. `harness`
        the wire's (AgentAPI's default where the caller names none)."""
        try:
            return self.parts.runtime.save(kind, made, target, directory, HarnessName(harness), version)
        except SaveRefused as exc:
            raise Refused(str(exc)) from exc

    # -- transitional: today's shapes, as the page reads them (DESIGN.md, "Transitional calls") --------------------------

    def read_by_kind(self, read_id: int, *, group: GroupId) -> Dict[str, Any]:
        """What the read put in the context, by kind (the view's events.read_by_kind)."""
        return self.parts.knowledge.read_by_kind(group, read_id)

    def agent_history(self, agent: str, first_row: int, last_row: Optional[int] = None, *,
                      group: GroupId) -> Dict[str, Any]:
        """The agent's own events from row `first_row` (to `last_row`) (the view's events.agent_history)."""
        return self.parts.knowledge.agent_history(group, agent, first_row, last_row)

    def event_parts(self, row: int, *, group: GroupId) -> Dict[str, Any]:
        """One event as the transcript shows it, in parts (the view's parts.event_parts)."""
        return self.parts.knowledge.event_parts(group, row)

    def stored_events(self, group: GroupId, rows: Sequence[Any]) -> List[Dict[str, Any]]:
        """The events `rows` as stored, each payload parsed (the view's events.stored_events)."""
        return self.parts.knowledge.stored_events(group, rows)

    def job(self, job_id: str, *, wait: float = 0) -> Dict[str, Any]:
        """A `complete` job as it is once it is over, or `wait` seconds have passed (0: now): {id, group, purpose,
        agent, prompt_tokens, running, model, output, error, finished}. NotFound: no such job, or one over long ago."""
        got = self.parts.runtime.job(job_id, wait)
        if got is None:
            raise NotFound(f"no job {job_id}")
        return got.to_dict()

    def stop_job(self, job_id: str) -> None:
        """A `complete` job's process stopped, if it runs: its answer says so ("stopped")."""
        self.parts.runtime.stop_job(job_id)
