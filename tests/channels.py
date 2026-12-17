"""The policies' channel property, as the tests give it: `on(event, c)` is the
event in channel `c`; `ch(c)` the properties of a read, a lookup or a load
in it (None: no channel)."""

from dataclasses import replace

from lighthouse.agents.context.interface.event_types import CHANNEL  # noqa: F401
from lighthouse.agents.context.policies.toolkit.properties import channel_filter as ch  # noqa: F401


def on(event, channel):
    return replace(event, properties=ch(channel))
