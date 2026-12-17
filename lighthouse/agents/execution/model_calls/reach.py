"""The context service as a harness's hook asks it (Python, under the hook relay's asyncio; reach.ts is the same for the
plugins in Node or Bun): lighthouse/agents/protocols/context.json's generated AsyncClient, one connection for every group,
over a transport whose calls never raise.

    context = Context()                       # the home's service, as LIGHTHOUSE_CONTEXT_SOCKET names it
    answer = await context.rewrite(group=..., events=[...], properties={...})
    answer.get("error")                       # the call failed: the harness sends its own messages

Where LIGHTHOUSE_CONTEXT_SOCKET names the context service of the home LIGHTHOUSE_HOME is in (never another's: core's home.py's
`context_socket_named`) it connects there, on its first call and again once its connection has ended. Where none is
named -- a hook relay started by `lighthouse <harness>` from a shell, with no agent service to name one -- it finds the
home's where the home's supervisor runs it (`running_at`: its socket where core's home.py puts it, answering), looked
for again every FIND_AGAIN seconds while none is, else answers each call `{"error"}`. (Context management is asked over
its interface alone: nothing here imports it. Before step 22.5a a hook ensured the service itself, through its
declaration, where the supervisor ran but it did not: the agent service ensures it as it starts, and the supervisor
starts it again should it end.)

A call never raises: it answers the op's value, or `{"error", "error_kind"}` -- rpc's error's words and kind -- when the
service is not there (nothing answers within CONNECT_WAIT), goes away, or does not answer in time, or the worker
answering it is gone (the pool's front answers "lost"), so a broken service never blocks a model call. A read
(`rewrite`, `read`, `compaction`) answered "lost" -- cut off under it -- is told as a gap in the group's read log
(`gap`): at once, in the background, and where that fails too (the whole service gone) after the next call answered.
"""

import asyncio
import socket
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Mapping, Optional

from lighthouse.agents.protocols import context_client
from lighthouse.core import home as homes
from lighthouse.utils import rpc
from lighthouse.utils.rpc import aio

TIMEOUT = 300.0                                   # how long a call waits for its answer
CONNECT_WAIT = 1.0                                # how long a connection to the service is tried for, before {"error"}
READS = ("read", "rewrite", "compaction")         # what is told as a gap when cut off (module doc)
GAPS_KEPT = 100                                   # the most gaps waiting to be told
FIND_AGAIN = 30.0                                 # seconds before a process with no service named looks again
#: The error kinds a call answered with may pass if tried again (the service starting again, not answering yet).
PASSING_KINDS = ("lost", "timeout", "unavailable")


def running_at(home: str) -> Optional[str]:
    """The home's context service's socket for a process none was named to (LIGHTHOUSE_CONTEXT_SOCKET): where the home's
    supervisor runs and something answers there (the service's pool front), else None (the harness's own messages go
    out). A process the platform started is named one; this is for `lighthouse <harness>` from a shell, and the like."""
    named = homes.context_socket_named()
    if named:
        return named
    from lighthouse.core.clients import supervisor as sv
    if sv.running(home) is None:
        return None
    path = homes.context_socket(home)
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
        probe.settimeout(CONNECT_WAIT)
        try:
            probe.connect(path)
        except OSError:
            return None
    return path


class Answering(aio.AsyncClient):
    """aio's client whose calls never raise (module doc): an error answered as {"error", "error_kind"}, a read cut off
    kept as a gap and told."""

    def __init__(self, path: Optional[str], home: Optional[str] = None, **options: Any):
        super().__init__(path or "", **options)
        self.home = home
        self.found_at: Optional[float] = None if path else 0.0     # when the service was last looked for (none named)
        self.gaps: List[Dict[str, Any]] = []
        self.telling: Optional["asyncio.Future[None]"] = None

    async def _where(self) -> bool:
        """Whether there is a service to ask: named, or found (module doc)."""
        if self.path:
            return True
        if self.found_at is None or time.monotonic() - self.found_at < FIND_AGAIN and self.found_at:
            return False
        self.found_at = time.monotonic()
        try:
            found = await asyncio.to_thread(running_at, self.home or homes.lighthouse_home())
        except Exception:  # noqa: BLE001 - none to be had: the harness's own messages
            found = None
        if found:
            self.path = found
        return bool(found)

    async def call(self, op: str, args: Optional[Mapping[str, Any]] = None, *, key: Optional[str] = None,
                   lane: Optional[str] = None, timeout: Optional[float] = None) -> Any:
        if not await self._where():
            return {"error": "no context service: none is named here (LIGHTHOUSE_CONTEXT_SOCKET), and none runs for "
                             "this home", "error_kind": rpc.Unavailable.kind}
        asked = datetime.now(timezone.utc).isoformat()
        try:
            got = await super().call(op, args, key=key, lane=lane, timeout=timeout)
        except rpc.Error as exc:
            if op in READS and exc.kind == rpc.Lost.kind and args:
                self.cut_off(op, args, asked)
            return {"error": exc.message or exc.kind, "error_kind": exc.kind}
        if self.gaps and (self.telling is None or self.telling.done()):
            self.telling = asyncio.ensure_future(self.tell_gaps())
        return got

    def cut_off(self, op: str, args: Mapping[str, Any], asked: str) -> None:
        """A read cut off: kept as a gap, and told in the background."""
        gap = {k: args[k] for k in ("group", "properties", "process", "run") if args.get(k) is not None}
        gap.update(at=asked, lost=op)
        self.gaps = (self.gaps + [gap])[-GAPS_KEPT:]
        if self.telling is None or self.telling.done():
            self.telling = asyncio.ensure_future(self.tell_gaps())

    async def tell_gaps(self) -> None:
        """The gaps kept, told (`gap`): each kept again where it could not be."""
        gaps, self.gaps = self.gaps, []
        for n, gap in enumerate(gaps):
            try:
                await aio.AsyncClient.call(self, "gap", gap, key=gap.get("group"), timeout=30.0)
            except rpc.Lost:
                self.gaps = (gaps[n:] + self.gaps)[-GAPS_KEPT:]       # (the service gone: told after a call answers)
                return
            except rpc.Error:
                pass                                                  # (refused: no group's database; dropped)


class Context(context_client.AsyncClient):
    """The context service's ops, typed (context_client.AsyncClient), over Answering: each answers its value or
    {"error", "error_kind"} (module doc)."""

    def __init__(self, path: Optional[str] = None, timeout: float = TIMEOUT, home: Optional[str] = None,
                 connect_wait: float = CONNECT_WAIT):
        named = path if path is not None else homes.context_socket_named()
        super().__init__(Answering(named, home=home, interface=context_client.INTERFACE,
                                   version=context_client.VERSION, errors=context_client.ERRORS, timeout=timeout,
                                   connect_wait=connect_wait))

    @property
    def path(self) -> str:
        return self.rpc.path

    async def close(self) -> None:
        """Its connection closed, the gaps it could tell told first (a second at most)."""
        link = self.rpc
        if isinstance(link, Answering) and link.telling is not None and not link.telling.done():
            try:
                await asyncio.wait_for(asyncio.shield(link.telling), 1.0)
            except (asyncio.TimeoutError, Exception):  # noqa: BLE001
                pass
        await link.close()


def failed_kind(answer: Any) -> Optional[str]:
    """The error kind a call was answered with, where its client turned an rpc error into its answer; None else."""
    if isinstance(answer, dict):
        kind = answer.get("error_kind")  # type: ignore[union-attr]
        return kind if isinstance(kind, str) else None
    return None
