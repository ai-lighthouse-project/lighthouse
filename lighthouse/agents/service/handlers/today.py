"""What execution and organization refuse made AgentAPI's Refused, for the calls the handlers make of them (DESIGN.md,
stage 2): SessionError, the model's since step 22.5b (both raise it), and the runtime's NotAtBox.

    with today_errors():
        parts.execution.send(...)       # a SessionError raises Refused; NotAtBox's `box` in its details
"""

import contextlib

from lighthouse.agents.execution.runtime.errors import NotAtBox

from lighthouse.agents.model.errors import Refused, SessionError


@contextlib.contextmanager
def today_errors():
    try:
        yield
    except NotAtBox as exc:
        raise Refused(str(exc), {"box": exc.box}) from exc
    except SessionError as exc:
        raise Refused(str(exc)) from exc
