"""What a call fails with, by kind: the same on both sides of the connection (protocol.py), so a refusal the platform
makes is raised in the app as `Refused`, and one an app's handler raises reaches the platform as "refused".

    LighthouseError   any of them: `kind` (a word) and its message
    Refused        not allowed: a capability the app did not ask for, an agent that is not its to message
    Busy           a Refused that may pass if tried again later: an agent's terminal busy, or a dialog open in it (1.2)
    NotFound       no such thing: an instance, a tool, a call the other side doesn't know
    Gone           the other side went away, or what was asked of ended (an agent's process, the connection)
    Invalid        what was asked is malformed: a missing argument, a value of the wrong type

`error(kind, message)` makes the one of that kind; another kind (a newer side's) is a LighthouseError carrying it."""

from typing import Dict, Type


class LighthouseError(Exception):
    """A call's failure: `kind`, a word both sides know ("refused", "busy", "not_found", "gone", "invalid", or another's
    own), and what happened, in words the user can read (`str(error)`)."""
    kind = "error"

    def __init__(self, message: str = "", kind: str = ""):
        super().__init__(message)
        if kind:
            self.kind = kind

    @property
    def message(self) -> str:
        return str(self)


class Refused(LighthouseError):
    kind = "refused"


class Busy(Refused):
    """Not now: what was asked can't be done while something else is (a message to an agent whose terminal is busy, or
    has a dialog open) -- try again later. A Refused, so `except Refused` still takes it (an app written before 1.2).
    Protocol 1.2."""
    kind = "busy"


class NotFound(LighthouseError):
    kind = "not_found"


class Gone(LighthouseError):
    kind = "gone"


class Invalid(LighthouseError):
    kind = "invalid"


KINDS: Dict[str, Type[LighthouseError]] = {c.kind: c for c in (Refused, Busy, NotFound, Gone, Invalid)}


def error(kind: str, message: str) -> LighthouseError:
    """The error of `kind`: one of KINDS's classes, else the base error carrying the kind."""
    cls = KINDS.get(kind or "")
    return cls(message) if cls is not None else LighthouseError(message, kind or "error")


__all__ = ["LighthouseError", "Refused", "Busy", "NotFound", "Gone", "Invalid", "KINDS", "error"]
