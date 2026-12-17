"""The errors a request is answered with (the package's doc, "Answers"): each a kind, a message and details, as the
header of its answer carries them -- `{"id", "error": kind, "message", "details"?}` -- and raised on the asking side
as the class of its kind. Standard library only.

    Error          any request's: `kind` names which (the class's own, or the one it was made with)
    Lost           the connection ended before the answer came (the other side went away; a pool's worker died)
    TimedOut       no answer in the time the caller gave (its request cancelled on the way)
    Mismatch       the two sides speak different protocols, or versions of the interface: they refuse each other
    Invalid        no such op, or its arguments are not what it takes (the interface's check)
    Refused        not done: not this caller's to make, no hello first, ...
    NotFound       what the request names is not there
    Unavailable    the server is stopping, or a pool has no worker to answer
    KINDS          {kind: class} of these; an interface's own kinds are classes of its generated client, given to the
                   client (`errors=`) to raise by
    failure(exc)   an exception as an answer's header says it: an Error its own; any other the kind "error", its type
                   named in `details.raised`
    raised(header, kinds)   the exception an error answer's header says
"""

from typing import Any, Dict, Mapping, Optional, Type, cast


class Error(Exception):
    """A request refused or failed: `kind`, `message`, `details` (a JSON object)."""

    kind = "error"

    def __init__(self, message: str = "", details: Optional[Dict[str, Any]] = None, kind: Optional[str] = None):
        super().__init__(message)
        self.message = message
        self.details: Dict[str, Any] = dict(details or {})
        if kind is not None:
            self.kind = kind

    def header(self) -> Dict[str, Any]:
        """What an answer's header says of it (its id added by whoever sends it)."""
        out: Dict[str, Any] = {"error": self.kind, "message": self.message}
        if self.details:
            out["details"] = self.details
        return out

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self.kind!r}, {self.message!r})"


class Lost(Error):
    kind = "lost"


class TimedOut(Lost):
    kind = "timeout"


class Mismatch(Error):
    kind = "mismatch"


class Invalid(Error):
    kind = "invalid"


class Refused(Error):
    kind = "refused"


class NotFound(Error):
    kind = "not_found"


class Unavailable(Error):
    kind = "unavailable"


KINDS: Dict[str, Type[Error]] = {c.kind: c for c in (Error, Lost, TimedOut, Mismatch, Invalid, Refused, NotFound,
                                                     Unavailable)}


def failure(exc: BaseException) -> Dict[str, Any]:
    """`exc` as an answer's header says it (module doc)."""
    if isinstance(exc, Error):
        return exc.header()
    return {"error": Error.kind, "message": str(exc) or type(exc).__name__, "details": {"raised": type(exc).__name__}}


def raised(header: Mapping[str, Any], kinds: Optional[Mapping[str, Type[Error]]] = None) -> Error:
    """The exception an error answer's header says: of its kind's class (`kinds`, else KINDS), else an Error of that
    kind."""
    kind = str(header.get("error") or Error.kind)
    details = header.get("details")
    cls = (kinds or KINDS).get(kind) or KINDS.get(kind)
    said = header.get("message")
    message = kind if said is None else str(said)                  # (an empty message kept empty)
    made = (cls or Error)(message, cast(Dict[str, Any], details) if isinstance(details, dict) else None)
    if cls is None:
        made.kind = kind
    return made
