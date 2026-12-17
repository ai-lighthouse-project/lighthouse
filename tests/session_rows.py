"""Sessions as the runtime's registry lists them (the model's Listed), made of rows as the wire says them (AgentAPI's
`session`: knowledge/agents/agents.py's `session_of`) -- for the tests' stand-ins of the registry (`Sessions.list`), of
what its commands answer, and of the sessions a home is read with."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lighthouse.agents.model.agent import Agent, Answered, Listed, Running, SentMessage  # noqa: E402
from lighthouse.agents.execution.runtime.agents import harness_of  # noqa: E402

#: What the runtime holds of a session beside its row (the model's Running), as the wire names it.
RUNNING = ("queued", "terminal", "answer", "typed", "stopped_at", "shown", "box", "fullscreen", "pid", "since", "sent")


def listed(row: dict) -> Listed:
    """The session `row` says (its fields as AgentAPI's `session` names them; a row with none of the runtime's -- the
    store's alone -- has no Running). A row naming no harness, as the store gives it: the default (its `harness_of`)."""
    agent = Agent.from_session({"session_id": "", **row, "harness": harness_of(row.get("harness"))})
    if not any(k in row for k in RUNNING):
        return Listed(agent)
    answer = row.get("answer")
    return Listed(agent, Running(
        queued=list(row.get("queued") or []), terminal=bool(row.get("terminal")),
        answer=Answered(call=answer.get("call"), summary=answer.get("summary"), expect=answer.get("expect") or [],
                        at=answer.get("at"), closed=answer.get("closed")) if isinstance(answer, dict) else None, typed=row.get("typed"),
        stopped_at=row.get("stopped_at"), shown=row.get("shown"), box=row.get("box"),
        fullscreen=bool(row.get("fullscreen")), pid=row.get("pid"), since=row.get("since"),
        sent=[SentMessage(**m) for m in row.get("sent") or []]))


def listed_all(rows) -> list:
    return [listed(r) for r in rows]
