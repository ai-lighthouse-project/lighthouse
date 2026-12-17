"""An agent waiting on others (`lighthouse actors wait`, AgentAPI's `actors_wait`; DESIGN.md, "Step 26": an agent waits on
its subagents) -- answered once every actor named is done, or at the time given: each one's status and, done, its
whole final reply (what its latest turn said last, not clipped as a watch's news is).

    wait(coordination, actor, refs, seconds, stopped)

Done as a watch decides it (watches.py's `over`): not at work -- idle, closed, or stopped on an error; not while it
waits on the user, nor while work it left running in the background goes on -- after it was seen at work, or once a
message on its way to it had time to start it (WATCH_GRACE). Seen at work: at work at any look of this wait, or busy
since the newest message the agent service delivered to it (its record's latest activity after that delivery:
coordination's `delivered_at`); one delivered none here in the last WATCH_GRACE seconds has no message on its way, so
whatever it last did is what it did -- it is done at once if it is not at work.

It looks every LOOK seconds at what the home's records say of each (organization's records: `of`), as the watches do,
on the caller's own thread (the call is not ordered: AgentAPI's `"ordered": false`); it ends early, saying where each
one is, once `stopped()` (its request hung up on or cancelled) or the agent service stops. Refused, nothing waited on,
for an actor the asker does not reach (reach.py's `target`, as `send`'s), and for the asker itself.
"""

import sqlite3
import time
from typing import Any, Callable, Dict, List, Optional, Sequence

from lighthouse.agents.model import agent as kept_agents
from lighthouse.agents.model import status as status_words
from lighthouse.agents.model.home_agent import HomeAgent, LatestTurn
from lighthouse.agents.organization import reach as reaching
from lighthouse.agents.service import watches as watching

LOOK = 1.0                     # how often the actors waited on are looked at
CUT = "its agent service stopped"   # (AgentAPI 10.31) why one ended before its time, an actor not done: `cut`
SECONDS = 600.0                # how long a wait lasts at most, by default
MOST_SECONDS = 24 * 3600.0     # and at the very most


def wait(coordination: Any, actor: str, refs: Sequence[str], seconds: float = SECONDS,
         stopped: Callable[[], bool] = lambda: False) -> Dict[str, Any]:
    """{actors: [{id, name, status, done, reply}], cut?}, in the order `refs` names them (each once) -- once every one
    is done, or `seconds` on, or stopped (module doc): stopped first with one not done, `cut` says why (10.31).
    CoordinationError: none named, one the asker does not reach, or itself."""
    sc = coordination.reacher.reach(actor)
    named = [str(r).strip() for r in refs or () if str(r or "").strip()]
    if not named:
        raise reaching.CoordinationError("wait on which agents? Their ids (`lighthouse agents` lists them)")
    targets: List[HomeAgent] = []
    for ref in named:
        to = coordination.reacher.target(sc, ref)
        if to.id == sc.me.id:
            raise reaching.CoordinationError("that is you: your turn is over when you end it")
        if all(t.id != to.id for t in targets):
            targets.append(to)
    begun = time.time()
    end = begun + min(max(float(seconds or 0), 0.0), MOST_SECONDS)
    seen = {t.id: t.status in watching.BUSY for t in targets}
    cut: Optional[str] = None
    now_of = {t.id: t for t in targets}
    while True:
        now = time.time()
        done = {t.id: _done(now_of[t.id], seen[t.id], coordination.delivered_at(t.id), now) for t in targets}
        if all(done.values()) or now >= end:
            break
        if stopped() or coordination.stop.is_set():
            cut = CUT                                # (10.31) ended before its time: said, for the caller to ask again
            break
        coordination.stop.wait(min(LOOK, max(end - now, 0.0)))
        for t, a in _looked(coordination, targets, sc.g).items():
            now_of[t] = a
            seen[t] = seen[t] or a.status in watching.BUSY
    out: Dict[str, Any] = {"actors": [_said(coordination, sc.g, now_of[t.id], done[t.id]) for t in targets]}
    if cut and not all(done.values()):
        out["cut"] = cut
    return out


def _done(a: HomeAgent, seen: bool, delivered: Optional[float], now: float) -> bool:
    """Whether the actor `a` (as last looked at) is done (module doc): `seen` at work by this wait, `delivered` when the
    agent service last delivered it a message (None: none)."""
    if delivered is None or (a.last or 0) > delivered:
        seen = True                              # no message on its way, or it worked since the newest
    return watching.over(a.status, seen, delivered or now, now)


def _looked(coordination: Any, targets: List[HomeAgent], own: str) -> Dict[str, HomeAgent]:
    """Each actor waited on as the home's records say it now (watches.py's `check`'s read): one no longer listed, as
    closed; one whose group could not be read, as it was. (`own`: the asker's group, an actor's found with none.)"""
    started = coordination.reacher.started.list()
    now_as = kept_agents.aliases(r.agent for r in started)       # a codex session: its thread's
    out: Dict[str, HomeAgent] = {}
    for g in {t.group or own for t in targets}:
        mine = [t for t in targets if (t.group or own) == g]
        try:
            found = {a.id: a for a in coordination.reacher.records.of(g, {now_as.get(t.id, t.id) for t in mine}, started)}
        except sqlite3.Error:
            continue
        for t in mine:
            got = found.get(now_as.get(t.id, t.id))
            out[t.id] = got if got is not None else HomeAgent(id=t.id, agent=t.agent, harness=t.harness, cwd=t.cwd,
                                                                status=status_words.CLOSED, name=t.name, group=t.group)
            if out[t.id].group is None:
                out[t.id].group = g
    return out


def _said(coordination: Any, group: str, a: HomeAgent, done: bool) -> Dict[str, Any]:
    """One actor waited on, as the answer gives it: its whole final reply where it is done."""
    reply = None
    if done:
        try:
            got = coordination.reacher.records.latest(a.group or group, a.id, a.cwd)
        except Exception:  # noqa: BLE001 - said all the same, without it
            got = LatestTurn()
        reply = got.said.strip() if got.said and got.said.strip() else None
    return {"id": a.id, "name": a.name, "status": a.status or status_words.CLOSED, "done": done, "reply": reply}


__all__ = ["LOOK", "SECONDS", "wait"]
