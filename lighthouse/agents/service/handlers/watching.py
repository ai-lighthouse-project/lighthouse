"""(37.3a, DESIGN.md "Step 37") What the lighthouse app asks of the agent layer for the watches and subagents it keeps,
through the platform (its `coordinate` calls; the platform's alone): the agent service's own look at each and its
telling, nothing kept here -- so what a watcher is told, and when, is what the agent service's own watches did -- and
the handover of the watches kept in its table before step 37.3b.

    watch_look(watches, now)          what a look at each finds (service/watches.py's `looks`)
    watch_tell(watch, tell, moved, told_in)   its telling done; `busy` where the watcher's box cannot take it now
    subagents_look(subagents, now)    whether each has answered its starter (service/actors.py's `subagent_looks`)
    watches_handover() / watches_handed(ids)   the table's waiting watches, word for word, and the number after the
                                      highest -- each marked handing (37.3b); those the app keeps no longer handed out,
                                      the table dropped once nothing waits in it (37.3c; these go in 12.0)
    subagents_handover()              (10.35) the subagents open now not started to stay and not touched: the app's to
                                      close once each has answered (37.3b: the agent service closes none of them)
"""

import sys
from typing import Any, Dict, List, Optional, cast

from lighthouse.agents.execution.runtime.errors import NotAtBox
from lighthouse.agents.model.errors import Refused
from lighthouse.agents.protocols.agent_api import (SubagentsHandedOver, SubagentsLooked, WatchesHanded,
                                                WatchesHandedOver, WatchesLooked, WatchTold)
from lighthouse.agents.service import watches as watching
from lighthouse.agents.service.handlers.parts import AgentParts


class WatchingCalls:
    parts: AgentParts

    def _coordination(self) -> Any:
        coordination = self.parts.coordination
        if coordination is None:
            raise Refused("this platform runs no coordination")
        return coordination

    def watch_look(self, watches: List[Any], *, now: Optional[float] = None) -> WatchesLooked:
        got = self._coordination().watching.looks([watching.watch_of(w) for w in watches or []],
                                                  watching.time.time() if now is None else float(now))
        return cast(WatchesLooked, {"looked": [look.to_dict() for look in got]})

    def watch_tell(self, watch: Any, *, tell: Optional[str] = None, moved: Optional[str] = None,
                   told_in: Optional[str] = None) -> WatchTold:
        if tell is None and moved is None:
            raise Refused("tell what? Its target's status (`tell`) or how the watch ended (`moved`)")
        try:
            self._coordination().watching.tell_look(watching.watch_of(watch), tell, moved, told_in)
        except NotAtBox as exc:          # nothing typed: told at a later look, as the agent service's own
            return cast(WatchTold, {"told": False, "busy": str(exc)})
        except Exception as exc:  # noqa: BLE001 - not told, as the agent service's own: not tried again
            return cast(WatchTold, {"told": False, "failed": str(exc)})
        return cast(WatchTold, {"told": True})

    def subagents_look(self, subagents: Dict[str, str], *, now: Optional[float] = None) -> SubagentsLooked:
        got = self._coordination().subagent_looks({str(k): str(v) for k, v in (subagents or {}).items()}, now)
        return cast(SubagentsLooked, {"looked": got})

    def watches_handover(self) -> WatchesHandedOver:
        """(37.3b) The waiting watches handed out (watches.py's `hand_out`: each marked handing, this table's look
        leaving it to the app, until it says it keeps it or HANDING_BOUND passes)."""
        return cast(WatchesHandedOver, {"watches": [watching.watch_dict(w) for w in watching.hand_out()],
                                        "next": watching.next_watch_number()})

    def watches_handed(self, ids: List[int]) -> WatchesHanded:
        handed = watching.hand_watches([int(n) for n in ids or []])
        if watching.drop_if_done():                   # (37.3c: the table gone once nothing waits in it)
            print("agent service: the watches table dropped: its last waiting watch kept by the lighthouse app",
                  file=sys.stderr, flush=True)
        return cast(WatchesHanded, {"handed": handed})

    def subagents_handover(self) -> SubagentsHandedOver:
        """(10.35, 37.3b) The subagents open now not started to stay, and not touched by the user, for the lighthouse app
        to close once each has answered (coordination's `subagents_open`): {id, by, group} each."""
        return cast(SubagentsHandedOver, {"subagents": self._coordination().subagents_open()})
