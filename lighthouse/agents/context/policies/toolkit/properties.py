"""The standard properties, read off what a policy is given: a channel's and a working directory's.

CHANNEL: one line of work in a group -- a harness's thread, session or conversation. The store keeps it and filters by
it, but what it means is a policy's: a channel's events are its own; an event with no channel (what a context source
brings in, a history loaded without one) belongs to every channel; another channel's events are parallel work, shown
only as text. CWD: the working directory an event belongs to -- the agent's, on what the harness sends (and so on a
read); the folder a context source watched, on what it found. A notice about a file is for a read in the same
directory: a relative path means another file elsewhere. Both are declared by the standard types, optional
(lighthouse.agents.context.interface.event_types: CHANNEL_PROPERTY, CWD_PROPERTY).

    channel_of(x)              the channel of a read, a row or properties; None: none
    channel_filter(channel_id) the properties of a channel's events and reads: a `match=`/`differ=` filter
    cwd_of(x)                  the working directory of a read, a row or properties; None: none
    same_place(a, b)           whether two events or reads are in one directory (either without one: yes)
"""

import os
from typing import Any, Dict, Optional

from lighthouse.agents.context.interface.event_types import CHANNEL, CWD


def _properties(x) -> Dict[str, Any]:
    properties = x if x is None or isinstance(x, dict) else x.properties
    return properties or {}


def channel_of(x) -> Optional[str]:
    """The channel of a Read, a Row, or properties (a dict, or None); None:
    none."""
    return _properties(x).get(CHANNEL)


def channel_filter(channel_id: Optional[str]) -> Dict[str, Any]:
    """{CHANNEL: channel_id}: what a channel's reads see (`match=`), what the
    others' events differ by (`differ=`), what its made items and jobs carry."""
    return {CHANNEL: channel_id}


def cwd_of(x) -> Any:
    """The working directory of a Read, a Row, or properties; None: none."""
    return _properties(x).get(CWD)


def same_place(a, b) -> bool:
    """Whether `a` and `b` (Reads, Rows, or properties) are in the same
    directory; True when either has none."""
    x, y = cwd_of(a), cwd_of(b)
    if not x or not y:
        return True
    return os.path.normpath(str(x)) == os.path.normpath(str(y))
