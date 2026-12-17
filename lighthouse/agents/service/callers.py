"""Who calls the agent service, and as whom a call is answered (DESIGN.md, "One API, two kinds of caller"; "As built
(22.4b)"; "Step 32", 32.2b; "Step 37", 37.3c): the one place a call's caller is read. Since AgentAPI 11.0 one caller
-- the platform, which may make every call; an agent's `lighthouse actors` asks the lighthouse app's tools through it (the
app makes the agent's calls as that agent, `actor`: coordinate's actors.call_as), so no agent connects here itself.

    caller(hello, link)   the agent service's rpc `caller=`: a connection's hello read -- "platform"; none, for a hello
                          that names none (it may only ask whether the service answers: every call names its callers);
                          Refused for any other -- an agent's (`agent:<id>`, a `lighthouse actors` of before 11.0) told
                          to update its Lighthouse
    run_of(actor, token)  AgentAPI's `run_of`, for the platform's routes: as whom a call made as `actor` with `token`
                          is answered (RunOf), or Refused (execution/runtime/run_tokens.py reads the rule)
    answering(request)    (a context manager) the call `request` asks answered as its caller: process.py's `_call`
    asker(actor)          the agent a call asks as: the one `actor` names (the platform's, or a call in this process,
                          with no caller: a test's, the in-process platform's)
"""

import contextlib
import contextvars
from typing import Any, Dict, Generator, Optional, Tuple

from lighthouse.agents.execution.runtime import run_tokens
from lighthouse.agents import db
from lighthouse.agents.model.errors import Invalid, Refused
from lighthouse.core import home
from lighthouse.core.db import changes
from lighthouse.core.db.client import DbDown
from lighthouse.agents.protocols.agent_api import RunOf
from lighthouse.utils import rpc

PLATFORM, AGENT = "platform", "agent"
AGENT_PREFIX = AGENT + ":"
TOKEN = "token"                               # an agent's hello's run token, before 11.0: read and dropped
#: Of the call being answered (`answering`): its caller's kind
_CALLER: "contextvars.ContextVar[Optional[str]]" = contextvars.ContextVar("agent_service_caller", default=None)
#: What an agent's hello of before 11.0 is told (a `lighthouse actors` of an older Lighthouse: a client machine's, over its
#: link, or one run from an older checkout)
AGENT_REFUSED = ("this agent service is AgentAPI 11.0, which agents' `lighthouse agents` reach through the platform "
                 "(the lighthouse app's tools), not here: update Lighthouse where this command runs, then run it again")


def caller(hello: Dict[str, Any], link: Any) -> Optional[str]:
    """A connection's caller, from its hello (module doc): PLATFORM; None for a hello that names none -- one that asks
    whether the service answers (core/services' `ensure`, `lighthouse status`: rpc's `ping`), which may make no call, every
    one naming its callers. Refused, the connection closed, for a hello that names another."""
    said = hello.get("caller")
    hello.pop(TOKEN, None)                          # (an older agent's: read once, never kept)
    if said is None:
        return None
    if said == PLATFORM:
        return PLATFORM
    if isinstance(said, str) and said.startswith(AGENT_PREFIX):
        raise rpc.Refused(AGENT_REFUSED)
    raise rpc.Refused(f"the agent service answers the platform, not {said}")


def run_of(actor: str, token: Optional[str] = None) -> RunOf:
    """As whom a call the platform carries for `actor` with `token` (none: no token) is answered (module doc): RunOf
    -- `agent`, the actor; `proven`, whether a token showed it its run's (False: taken as said, a run from before
    32.2b). Refused: a token that is not `actor`'s run's, or none where its run was given one; Invalid: no actor."""
    actor = (actor or "").strip()
    if not actor:
        raise Invalid("which agent? `actor`: its id")
    if token and token.startswith(run_tokens.LOCAL_ONLY):
        raise Refused(run_tokens.STALE)
    if home.copied(home.HOME):
        try:
            # A write-capable database connection on a copy is forwarded to
            # authority. This check only reads. The replica cannot answer it.
            with db.transaction() as authority:
                matched = run_tokens.check(actor, token or None, conn=authority)
            with db.reading() as replica:
                pos = changes.held(replica) if replica is not None else None
            if not pos or not pos.get("scope") or (
                pos["scope"] != "whole" and (matched or actor) not in (pos.get("channels") or ())
            ):
                raise Refused("This copy has no confirmed scope for that agent.")
            proven = matched is not None
        except DbDown as exc:
            raise Refused("The data server is unavailable. Shared tools require current run authorization.") from exc
    else:
        proven = run_tokens.check(actor, token or None) is not None
    return RunOf(agent=actor, proven=proven)


@contextlib.contextmanager
def answering(request: Optional[Any]) -> Generator[None, None, None]:
    """The call `request` (utils/rpc's Request; None: one made in this process) answered as its caller."""
    if request is None:
        yield
        return
    token = _CALLER.set(request.caller)
    try:
        yield
    finally:
        _CALLER.reset(token)


def calling() -> Tuple[str, Optional[str]]:
    """(the kind of caller of the call being answered, None): the platform's, for a call made in this process too."""
    return (_CALLER.get() or PLATFORM, None)


def asker(actor: Optional[str]) -> str:
    """The agent a call asks as (module doc). Invalid: none named."""
    if not actor:
        raise Invalid("which agent asks? `actor`: its id")
    return actor


__all__ = ["AGENT", "AGENT_REFUSED", "PLATFORM", "answering", "asker", "caller", "calling", "run_of"]
