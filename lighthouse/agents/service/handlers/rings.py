"""The agent layer's hub, each change it rings kept for the `rings` feed (DESIGN.md, "Transitional calls"): what the
application's own hub is rung with (the only one with streams: lighthouse/platform/src/overview/hub.ts), so that nothing
live crosses to the application. The agent layer's own waits (the state follower, the call log, the agents kept between
reads) keep using the hub inside.

    RingsHub         feed.py's Hub, its count of changes kept here, each change kept with it (KEPT at most)
    RingsHub.rings(since)
                     the changes rung after version `since`, then each as it comes, until the hub is closed; from now
                     when `since` is None; one change of everything first when `since` is older than what is kept
"""

import collections
import threading
from typing import Iterator, Optional

from lighthouse.agents.knowledge import feed

from lighthouse.agents.protocols.agent_api import Ring, Version
from lighthouse.agents.model.agent import GroupId

KEPT = 10_000               # the changes kept for a feed that falls behind; one further back is told everything changed
WAIT = 1.0                  # how long a feed's wait for the next change is, between looks at whether the hub closed


class RingsHub(feed.Hub):
    """feed.py's Hub, whose count of changes (`version`) is counted here, once each change has done all it does --
    the agents kept between reads told, the hub's listeners and watches woken -- so that one who reads at that version
    reads it; each change kept with its version for `rings`."""

    def __init__(self):
        self._more = threading.Condition()
        self._kept: "collections.deque[Ring]" = collections.deque(maxlen=KEPT)
        self._count = 0
        self.closed = False
        super().__init__()

    @property
    def version(self) -> Version:
        return self._count

    @version.setter
    def version(self, value: Version) -> None:
        """feed.Hub's own count (its `__init__` and each `ring`): this hub counts after the ring instead."""

    def ring(self, group: Optional[GroupId], channel: Optional[str] = None, what: str = "",
             row: Optional[int] = None) -> None:
        super().ring(group, channel, what, row)
        if what == "llm":                               # the call log: no change of the home, not counted
            return
        with self._more:
            self._count += 1
            self._kept.append(Ring(v=self._count, group=group, agent=channel, what=what))
            self._more.notify_all()

    def rings(self, since: Optional[Version] = None) -> Iterator[Ring]:
        """The changes after version `since` (module doc), each as it comes, until `close`."""
        with self._more:
            at = self._count if since is None else since
            oldest = self._kept[0].v if self._kept else self._count + 1      # the first change kept
            unknown = since is not None and (since > self._count or since < oldest - 1)
            if unknown:                                 # another hub's version, or changes since then not kept
                at = self._count
        if unknown:
            yield Ring(v=at)                            # everything changed, by then
        while True:
            with self._more:
                while not self.closed and self._count <= at:
                    self._more.wait(WAIT)
                if self.closed:
                    return
                new = [ring for ring in self._kept if ring.v > at]
            for ring in new:
                at = ring.v
                yield ring

    def close(self) -> None:
        """Every feed of it ended."""
        self.live_replies.close()
        with self._more:
            self.closed = True
            self._more.notify_all()
