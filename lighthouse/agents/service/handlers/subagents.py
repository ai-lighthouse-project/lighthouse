"""Subagents are actors (DESIGN.md, "Step 26"): the agent layer's calls an agent's subagents are made of, beside those
of `lighthouse actors` (actors.py) -- answered by the agent layer's coordination (service/actors.py), each as its asker
(callers.py's `asker`) where an agent may make it.

    set_role(agent, role)       the platform's: a running agent made a coordinator agent (a lead, over its subagents'
                                folder) or an ordinary one again
    actors_wait(refs, seconds)  until each actor named is done, or `seconds` on: each one's status and whole final reply
                                (waits.py) -- on its request's own thread, ended early as its request is
    actors_close(ref)           an actor closed: the asker once its turn is over, or one it started or its scope covers
"""

import contextlib
from typing import Any, Callable, Generator, Optional, Sequence, cast

from lighthouse.agents.model.errors import Invalid, NotFound, Refused
from lighthouse.agents.model.agent import COORDINATOR
from lighthouse.agents.protocols.agent_api import ActorClosed, ActorsWaited, AgentId, Version
from lighthouse.agents.service import callers, waits
from lighthouse.agents.service.handlers.parts import AgentParts
from lighthouse.agents.service.handlers.today import today_errors
from lighthouse.utils import rpc


@contextlib.contextmanager
def _refused() -> Generator[None, None, None]:
    """today_errors, and coordination's other refusals with a reason to show (a ValueError: CoordinationError):
    Refused, the reason its text."""
    try:
        with today_errors():
            yield
    except ValueError as exc:
        raise Refused(str(exc)) from exc


class SubagentCalls:
    parts: AgentParts
    _version: Callable[[], Version]                         # LocalAgentAPI's

    def _coordination(self) -> Any:
        coordination = self.parts.coordination
        if coordination is None:
            raise Refused("this platform runs no coordination")
        return coordination

    def set_role(self, agent: AgentId, role: Optional[str]) -> Version:
        """The running agent made a coordinator agent (`role` "coordinator") or an ordinary one again (None), from now
        on (coordination's `set_role`: its row's role and its role record follow; ordinary again, its scope dropped;
        nothing at launch changes). Its group's pages told where it changed. Invalid for another role; NotFound for no
        agent of that id started here."""
        if role not in (None, str(COORDINATOR)):
            raise Invalid(f"a role is {str(COORDINATOR)!r} or none, not {role!r}")
        coordination = self._coordination()
        with _refused():
            try:
                changed = coordination.set_role(str(agent), role)
            except ValueError as exc:
                raise NotFound(str(exc)) from exc
        if changed and self.parts.hub is not None:
            self.parts.hub.ring(None, what="list")
        return self._version()


    def actors_wait(self, refs: Sequence[str], *, seconds: float = waits.SECONDS,
                    actor: Optional[str] = None) -> ActorsWaited:
        """Once every actor `refs` names is done, or `seconds` on (coordination's `wait`: waits.py): each one's id,
        name, status, whether it is done, and, done, its whole final reply. Ended early, each where it is, once its
        request is stopped (its client gone, or it cancelled: rpc's `current`), or the agent service stops (its
        `ending`: answered before it goes). Refused for an actor the asker does not reach, and for none named."""
        me = callers.asker(actor)
        request = rpc.current()                     # ended where it is once hung up on, or the agent service stops
        stopped: Callable[[], bool] = request.ending if request is not None else (lambda: False)   # (rpc's `ending`)
        with _refused():
            return cast(ActorsWaited, self._coordination().wait(me, [str(r) for r in refs or ()], float(seconds),
                                                                stopped))


    def actors_close(self, ref: Optional[str] = None, *, actor: Optional[str] = None) -> ActorClosed:
        """An actor closed (coordination's `close_actor`): no `ref`, the asker itself -- once its turn is over (its
        reply stored, its watchers told), at once where it is not at work; else the actor `ref` names, one the asker
        started or, a coordinator agent's, one its scope covers: now, as the platform's close (execution's `stop`).
        Refused for any other."""
        me = callers.asker(actor)
        with _refused():
            return cast(ActorClosed, self._coordination().close_actor(me, str(ref or "") or None))


__all__ = ["SubagentCalls"]
