"""What organization refuses (DESIGN.md, "Step 19b": coordination): an agent's `lighthouse actors` asked what cannot be
done, its command printing the text. Every module of organization raises it; reach.py names it for the rest. It is a
SessionError -- the model's (model/errors.py: what the runtime refuses too), which the agent service makes AgentAPI's
Refused (service/handlers/today.py) -- and so is what a new group's context refuses (`SessionError`, named here for
groups.py)."""

from lighthouse.agents.model.errors import SessionError as SessionError


class CoordinationError(SessionError):
    """What an actor asked that cannot be done: its command prints the text."""
