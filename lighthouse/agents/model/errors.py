"""AgentAPI's errors. Each turns into JSON as {"error": its kind, "message": ..., "details": {...}} over the socket,
and back. `details` are what the caller may show besides the message (a refused message's `box`: what the agent's
message box holds that kept it from taking the message)."""

from typing import Any, Dict, Optional, Type


class AgentAPIError(Exception):
    """A call refused or failed. `kind` names which."""
    kind = "error"

    def __init__(self, message: str = "", details: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.details = dict(details or {})

    def to_dict(self) -> Dict[str, Any]:
        return {"error": self.kind, "message": str(self), "details": self.details}

    @staticmethod
    def from_dict(value: Dict[str, Any]) -> "AgentAPIError":
        kinds: Dict[str, Type[AgentAPIError]] = {c.kind: c for c in (NotFound, Refused, Gone, Invalid)}
        cls = kinds.get(str(value.get("error")), AgentAPIError)
        return cls(value.get("message", ""), value.get("details"))


class NotFound(AgentAPIError):
    """No such agent, group, folder, terminal, read or event."""
    kind = "not_found"


class Refused(AgentAPIError):
    """Not done, for the reason given: no dialog on the agent's screen, another process holds the session, ..."""
    kind = "refused"


class Gone(AgentAPIError):
    """The agent's process has ended."""
    kind = "gone"


class Invalid(AgentAPIError):
    """The call's arguments are not what it takes."""
    kind = "invalid"


class SessionError(ValueError):
    """What the agent layer refuses a request of, in words the page shows (step 22.5b: the runtime's errors.py's
    before, which organization's refusals are too): the agent service makes it AgentAPI's Refused
    (service/handlers/today.py)."""
