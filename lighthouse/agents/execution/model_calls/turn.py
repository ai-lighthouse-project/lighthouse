"""A turn's context, read by the context service for a proxy hook (ProxyHook's context part; hook.py is the rest: what
is recorded of each call): the call's read (call.py's `call_ag`); from COUNT_FROM of the budget, the call counted as the
provider counts it before it is sent, and read again if it is over; the read it came from kept on the request, for the
provider's count of it once the answer is back (`measured`); the rows it stored kept, to be withdrawn should the
harness hang up on it (`report_withdrawn`); a hang-up while the hook still reads for the call told to the service at
once (`hung_up`), so the read stops waiting. Each harness's hook gives its own: what it reads of a call's history
first (`arrived`), what it keeps beside the read (`kept`), what it changes last (`sending`), how it counts
(`count`, `counting`: its counter's, counting.py).
"""

import asyncio
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from lighthouse.agents.execution.harnesses import Call

from .adaptor import CHANNEL
from .call import call_ag

READ = "ag_read"      # a proxy hook's key in the hook server's `request.state`: (group, read_id)
STORED = "ag_stored"  # and (group, properties, the rows the call stored), for `report_withdrawn`
#: The relay's status for a call the harness hung up on before its answer was through (relay.py's HUNG_UP: the
#: relay names nothing of its hooks).
HUNG_UP = 499


def keep_read(request, group: str, out: dict) -> None:
    """For a proxy hook: keep the read this request's context came from (`call_ag`'s `out`)
    on the request, for `report_measured` once the answer is back (and `read_of`)."""
    state = getattr(request, "state", None)
    if isinstance(state, dict) and isinstance(out.get("read_id"), int):
        state[READ] = (group, out["read_id"])


def read_of(request) -> Optional[int]:
    """The read this request's context came from (`keep_read`); None when not known."""
    kept = (getattr(request, "state", None) or {}).get(READ)
    return kept[1] if kept else None


async def report_measured(context, request, tokens: Optional[int]) -> Optional[str]:
    """For a proxy hook's `measured`: the provider's count of the request's context, to the
    read it came from (`keep_read`). Nothing when either is unknown. Why it was not recorded (the server's
    error: the database locked past its wait), None when it was or there was nothing to record."""
    kept = (getattr(request, "state", None) or {}).get(READ)
    if kept is None or not tokens:
        return None
    group, read_id = kept
    got = await context.measured(group=group, read_id=read_id, tokens=tokens)
    return str(got.get("error")) if isinstance(got, dict) and got.get("error") else None


def keep_stored(request, group: str, properties: Dict[str, Any], rows: List[int]) -> None:
    """For a proxy hook: keep the rows of the events this request's call stored (`call_ag`'s `inserted`, of each
    read it made), for `report_withdrawn` should the harness hang up on it."""
    state = getattr(request, "state", None)
    if isinstance(state, dict) and rows:
        state[STORED] = (group, dict(properties), list(rows))


async def report_withdrawn(context, request) -> bool:
    """For a proxy hook whose harness took back what it sent when it hung up on the call (`failed` with HUNG_UP):
    the events the call stored (`keep_stored`) withdrawn -- in no read until the harness sends one again. With the
    call's properties, so the server takes it in the channel's order. Nothing when none were stored. Whether any were."""
    state = getattr(request, "state", None) or {}
    kept = state.get(STORED)
    if kept is None:
        return False
    group, properties, rows = kept
    await context.withdraw(group=group, rows=rows, properties=properties,
                           read_id=state[READ][1] if state.get(READ) else None)
    return bool(rows)


class Turns:
    """ProxyHook's context part (the module doc): a mixin of the hook, which gives it `context` (reach.py's Context),
    `log`, `adaptor`, `counter`, `count_events`, its `request.state` keys (ANSWERED, SESSION) and what it records of a
    turn's call (`calling`)."""

    #: How long the hook waits for ag to take a hang-up (`hung_up`): it answers at once, beside the reads.
    HUNG_UP_SECONDS = 5.0

    #: Of the budget, by the policy's count: from there a turn's context is counted before it is sent, and read again
    #: if it is over (`turn`).
    COUNT_FROM = 0.5

    async def turn(self, request, call: Call, group: str, channel: str, cwd: Optional[str], items: list, field: str,
                   body: dict, preamble: list, since: float, adaptor=None, run: Optional[str] = None,
                   first: Optional[Callable[[dict], None]] = None) -> Tuple[Optional[list], dict]:
        """A turn's call of the session, read for by ag, the same for every harness: recorded before ag reads for it
        (`calling`); its keys kept for its answer; what came since derived (`arrived`); its context read (`call_ag`),
        and -- from COUNT_FROM of the budget -- counted as the provider counts (`count`) and read again if over; the read kept (`kept`), and the counter started (`counting`).
        `items` is the harness's history, sent as `body[field]`; `adaptor`, this call's (else the hook's); `first`, what
        the call does with its first read's `out`, before it is counted. -> (the history to send, or None: the harness's
        own; the read's `out`)."""
        await self.calling(request, group, channel, call)
        if isinstance(getattr(request, "state", None), dict):
            request.state[self.ANSWERED] = (group, channel, cwd)
        self.arrived(group, channel, items)
        client = self.context

        async def read():
            out = {}
            new, note = await call_ag(client, group, {CHANNEL: channel}, cwd, items, adaptor or self.adaptor, out=out,
                                      limit=getattr(request, "limit", None), preamble=preamble,
                                      process=getattr(request, "process", None), run=run)
            self.log(group, f"[{channel}] {note}")
            return new, out

        new, out = await read()
        if first is not None:
            first(out)
        stored = list(out.get("inserted") or [])           # what this call stored, over both reads
        size, budget = out.get("sent_tokens"), out.get("budget")      # all of it, as the provider counts
        if "read_id" in out and budget and size is not None and size >= self.COUNT_FROM * budget:
            counted = await self.count(request, group, channel, dict(body, **{field: items if new is None else new}))
            if counted is not None and counted > budget:
                self.log(group, f"[{channel}] counted {counted} tokens before sending (ag's count {size}), "
                                   f"over the budget {budget}: read again")
                await client.measured(group=group, read_id=out["read_id"], tokens=counted)
                again, out_again = await read()
                stored += out_again.get("inserted") or []
                if "read_id" in out_again:
                    new, out = again, out_again
        keep_read(request, group, out)                 # what was sent is the read's context either way
        self.kept(request, group, channel, call, out, stored)
        new = self.sending(new, out)
        if self.count_events and "read_id" in out:
            self.counting(request, client, group, channel, body, items, items if new is None else new, out, preamble)
        return new, out

    def arrived(self, group: str, channel: str, items: list) -> None:
        """A turn's history come in, before ag reads for it: what the subclass reads of it (`derive`). Nothing here."""

    async def count(self, request, group: str, channel: str, body: dict) -> Optional[int]:
        """The tokens `body` holds, as the provider counts them; None when it cannot be told (the shared counter's)."""
        return await self.counter.exact(group, channel, request, body)

    def kept(self, request, group: str, channel: str, call: Call, out: dict, stored: List[int]) -> None:
        """A turn's read kept for its answer: what the subclass keeps beside it (`stored`, the rows its reads stored).
        Nothing here."""

    def sending(self, new: Optional[list], out: dict) -> Optional[list]:
        """The history to send, as the subclass changes it last. As it is here."""
        return new

    def counting(self, request, client, group: str, channel: str, body: dict, items: list, sent: list, out: dict,
                 preamble: list) -> None:
        """What was sent, to the counter (the shared one's, counting.py): kept, and counted as the call goes."""
        self.counter.sent(group, channel, out, sent, preamble)
        self.counter.start(request, client, group, {CHANNEL: channel}, body, items, sent, out)

    # ---- the relay's reports

    async def hung_up(self, request) -> None:
        """The hook server's report that the harness hung up on a call while the hook still read for it (the user pressed
        Esc as ag waited for its build): ag told (its `hung_up`), so the session's read stops waiting and answers with what
        it has -- nothing will be sent. The hook then finishes as it would, and the hang-up is recorded (`failed`)."""
        state = getattr(request, "state", None) or {}
        kept = state.get(self.ANSWERED) or state.get(self.SESSION)
        if kept is None:
            return
        group, channel = kept[0], kept[1]
        try:
            got = await asyncio.wait_for(self.context.hung_up(group=group, properties={CHANNEL: channel}),
                                         self.HUNG_UP_SECONDS)
        except asyncio.TimeoutError:
            return
        if isinstance(got, dict) and got.get("stopped") and not state.get("ag_stopped"):
            state["ag_stopped"] = True
            self.log(group, f"[{channel}] the harness hung up as ag read for the call: told to stop waiting")

    async def measured(self, request, tokens: Optional[int]) -> None:
        """The hook server's report, once the answer is back: the call's input tokens, to the read -- and to the
        counter, which counts by them what the count endpoint cannot (the shared counter's `reported`, counting.py)."""
        begun = time.monotonic()
        error = await report_measured(self.context, request, tokens)
        reported = getattr(getattr(self, "counter", None), "reported", None)   # (a counter that learns nothing
        #                                                                      from it returns at once: Claude Code's)
        state = getattr(request, "state", None) or {}
        read, answered = state.get(READ), state.get(self.ANSWERED)
        if error and read:                                # the harness waited for it: said, with how long
            self.log(read[0], f"[{answered[1] if answered else '-'}] the call's count not recorded after "
                              f"{time.monotonic() - begun:.1f} s: {error}")
        if reported and getattr(self, "count_events", False) and read and answered and isinstance(tokens, int):
            group, read_id = read
            reported(request, self.context, group, answered[1], read_id, tokens,
                     request.body if isinstance(request.body, dict) else {})
