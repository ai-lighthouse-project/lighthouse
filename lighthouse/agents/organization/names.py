"""The reader's name for an actor: kept in its group, as an event of the platform's (organization's name record).

    record(group, channel, name)     a `name` event by "user" in the actor's channel, put in with ag's own code in
                                        this process (lighthouse/core/log/writer.py: what `ag home insert` did): what the
                                        list shows ahead of any name the harness gave (the view's agents.py); "" takes the reader's
                                        name back
    clean(name)                      a name as it is kept: one line, its spaces single, at most NAME_CHARS

Its harness is told it too, by execution (the agent service's rename: protocols/execution.py's Runtime `tell_name`, in
the harness's own store; Execution's `rename`, typed into the terminal it runs in once its turn is over).
"""

import uuid
from typing import Optional

from lighthouse.core.log import writer
from lighthouse.agents import log as agent_log
from lighthouse.agents.organization import members as store_groups
from lighthouse.agents.model.agent import GroupId
from lighthouse.core import home

NAME_CHARS = 120                # the longest name kept, as the home shows names
BY = "user"                     # who gave it, as the `name` event says


class NamingError(ValueError):
    pass


def clean(name: Optional[str]) -> str:
    """A name as it is kept: one line, its spaces single, at most NAME_CHARS."""
    return " ".join((name or "").split())[:NAME_CHARS].strip()


def record(group: GroupId, channel: str, name: str) -> None:
    """The reader's name for the actor (or "": none), a `name` event in its channel, put in with ag's code (the log's
    writer), waited for. NamingError, in ag's words, where it was not."""
    if not group or not channel:
        raise NamingError("which actor?")
    # (its id made once, here: stored once however often it is sent)
    event = {"type": "name", "id": f"name:{uuid.uuid4().hex}", "payload": {"text": clean(name), "by": BY}}
    local = agent_log.local_records(channel)
    if local is not None:              # a copy's own local session: the name is its record, kept on this machine
        try:
            local.before(group, channel, [event], followup=True)
        except agent_log.SavedAfterWait as exc:
            raise NamingError("Lighthouse saved the name here. The wait ended before it could rename the harness.") from exc
        except agent_log.NotSaved as exc:
            if exc.uncertain:              # (sent, its answer not had: it may be kept all the same)
                raise NamingError(f"the name may or may not have been kept: {exc}. Look at its name before naming "
                                  f"it again.") from None
            raise NamingError(str(exc)) from None
        return
    try:
        writer.insert(home.lighthouse(), store_groups.runs_under(group), [event], {"channel": channel})
    except (writer.NoLog, writer.NotWritten, ValueError) as exc:
        raise NamingError(str(exc)) from None
