"""The harness's own record of each session, followed as it grows, and what it says recorded as events of the session
(records.py) -- what no model call carries, or carries only much later: a message typed while the agent works, a
question answered or dismissed in its terminal, Esc, a model call given up on, a background task's end. What each
line says is the harness's to read (harness_kit's `record_path` and `Follower`); here it is followed and recorded.
Run by the proxy hooks:

    a call of a session comes in       `SessionFiles.follow`: its record found (where the session runs, the
                                       harness's own folder for it, as its launcher named it; none yet: looked
                                       for every FIND_EVERY seconds for FIND_SECONDS -- a harness may write it
                                       only once its first call is under way, and a run that ends with that call
                                       (`claude -p` refused) makes no other -- then again with the next call),
                                       recorded as followed (`session_file`),
                                       and read on in the background every
                                       POLL_SECONDS while it changes -- each new fact inserted (the server's
                                       `insert`, in its lane for records: beside the session's, so not held up
                                       behind a read that waits for its build), each the same event however
                                       often it is read, by its line's place in the file -- through the hook's
                                       outbox (records.py's `Outbox`), which sends again, in order, what a locked
                                       database failed: the record is read on past its lines, which are not read
                                       again, so a fact lost there (a message's `message_sent`) would be lost for good
    the record unchanged QUIET_SECONDS  followed no more; the session's next call follows it again, from where
                                       it was
    the hook server started again      `SessionFiles.resume`: what the one before it on its port followed (`kept`:
                                       written as each record is followed, and as one goes quiet) followed again at
                                       once, each read from its start -- a record quiet for QUIET_SECONDS not. Its
                                       restart broke the stream of any answer under way, and a harness that had
                                       some of the answer gives the turn up with no other call (Claude Code's "API
                                       Error: Connection lost mid-response"): its record says so, and is read now,
                                       not only at the session's next call
    a background task started          `SessionFiles.task` (the hook's `derive`, from the call's result): its output
                                       file looked at every ACTIVITY_SECONDS while the record is followed, its
                                       growing recorded (`task_activity`), until the task ends

The first time a hook server follows a record it reads it from its start, so a fact it missed while it did not run
is recorded then, and one recorded before is not stored twice. Nothing raises into the hook: a failure is a line in
its log, and the call is never held up for it."""
import asyncio
import json
import os
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from lighthouse.agents.execution.harnesses import Fact, Facts, Harness

from .records import Outbox, fact, session_file

POLL_SECONDS = 0.25         # how often a followed record is looked at
QUIET_SECONDS = 3600.0      # unchanged this long, with no call of its session: followed no more
FIND_SECONDS = 30.0         # a record not there at a call: looked for this long
FIND_EVERY = 0.5            # that often
ACTIVITY_SECONDS = 5.0      # how often a running background task's output is looked at
BATCH = 200                 # the most events inserted at once
KEPT_VERSION = 1            # the form of what is kept of the records followed (`kept`)


class _Followed:
    """One session's record, as followed so far."""

    def __init__(self, harness: Harness, session: str, cwd: Optional[str], config: Optional[str]):
        self.harness, self.session, self.cwd, self.config = harness, session, cwd, config
        self.path: Optional[str] = None
        self.follower = None
        self.offset = 0
        self.seen: Optional[Tuple[int, int, int]] = None     # (inode, size, mtime) when last read
        self.called = time.time()                             # the session's newest call
        self.task: Optional[asyncio.Task] = None
        self.outputs: Dict[str, str] = {}                     # a running background task -> the file it writes to
        self.written: Dict[str, float] = {}                   # -> when that was last seen written, as recorded
        self.looked = 0.0                                     # when they were last looked at
        self.active = False                                   # followed now: in what is kept (`kept`)


class SessionFiles:
    """The hook's: `follow` on each call of a session.

    Args:
        context: the context service (the hook's own: reach.py's Context).
        log: (group, line) -> None.
        poll, quiet, find: POLL_SECONDS, QUIET_SECONDS and FIND_SECONDS, for a test.
        outbox: where its events are sent (the hook's, shared: one order per channel); None: its own.
        kept: the file the records it follows are kept in, for the hook server started next on its port (`resume`);
            None: not kept (`keep_in` names it later).
    """

    def __init__(self, context, log: Callable[[str, str], None], poll: float = POLL_SECONDS,
                 quiet: float = QUIET_SECONDS, find: float = FIND_SECONDS, outbox: Optional[Outbox] = None,
                 kept: Optional[str] = None):
        self.context, self.log, self.poll, self.quiet, self.find = context, log, poll, quiet, find
        self.outbox = outbox if outbox is not None else Outbox(context, log)
        self.own_outbox = outbox is None
        self.kept = kept
        self.followed: Dict[Tuple[str, str], _Followed] = {}

    def keep_in(self, kept: Optional[str]) -> None:
        """The records it follows kept in `kept` from now on (None: not kept)."""
        self.kept = kept

    def follow(self, group: str, channel: str, harness: Harness, session: Optional[str], cwd: Optional[str] = None,
               config: Optional[str] = None) -> None:
        """A call of `session` (the channel's) has come in: its record followed, if it is not already."""
        if not session:
            return
        try:
            f = self.followed.get((group, channel))
            if f is None or f.harness.name != harness.name:
                f = self.followed[(group, channel)] = _Followed(harness, session, cwd, config)
            f.called = time.time()
            f.cwd, f.config = cwd or f.cwd, config or f.config
            if f.task is None or f.task.done():
                f.task = asyncio.ensure_future(self._follow(group, channel, f))
                if not f.active:
                    f.active = True
                    self._keep(group)
        except Exception as exc:  # noqa: BLE001 - never in the way of the call
            self.log(group, f"[{channel}] session file: not followed: {exc!r}")

    async def resume(self, harness: Harness) -> int:
        """What the hook server before this one on its port followed (`kept`), of `harness`, followed again now --
        but a record unchanged for `quiet` seconds (module doc) -- each as if its session had called when its record
        was last written: how many. What is kept from now on is what this one follows."""
        entries: List[Any] = []
        try:
            with open(self.kept or "", encoding="utf-8") as fh:
                got = json.load(fh)
            if isinstance(got, dict) and isinstance(got.get("followed"), list):
                entries = got["followed"]
        except (OSError, ValueError):
            pass
        resumed = 0
        for e in entries:
            if not isinstance(e, dict) or e.get("harness") != harness.name or not all(
                    isinstance(e.get(k), str) and e[k] for k in ("group", "channel", "session")):
                continue
            written = await asyncio.to_thread(_record_written, harness, e["session"], e.get("cwd"), e.get("config"))
            if written is None or time.time() - written > self.quiet:
                continue
            self.follow(e["group"], e["channel"], harness, e["session"], e.get("cwd"), e.get("config"))
            f = self.followed.get((e["group"], e["channel"]))
            if f is not None:
                f.called = written
                resumed += 1
        if entries:
            self._keep(None)                                  # those not followed again: out of what is kept
        return resumed

    def _stopped(self, group: str, f: _Followed) -> None:
        """A record followed no more, till its session's next call: out of what is kept."""
        if f.active:
            f.active = False
            self._keep(group)

    def _keep(self, group: Optional[str]) -> None:
        """The records followed now written to `kept` (whole, then put in its place), for the next hook server."""
        if not self.kept:
            return
        followed = [{"group": g, "channel": c, "harness": f.harness.name, "session": f.session, "cwd": f.cwd,
                     "config": f.config} for (g, c), f in sorted(self.followed.items()) if f.active]
        part = f"{self.kept}.{os.getpid()}.part"
        try:
            os.makedirs(os.path.dirname(self.kept), exist_ok=True)
            with open(part, "w", encoding="utf-8") as fh:
                json.dump({"version": KEPT_VERSION, "followed": followed}, fh)
            os.replace(part, self.kept)
        except OSError as exc:
            self.log(group or "", f"session files: not kept in {self.kept}: {exc!r}")

    async def _follow(self, group: str, channel: str, f: _Followed) -> None:
        try:
            if f.path is None and not await self._looked_for(group, channel, f):
                self._stopped(group, f)
                return
            while True:
                await self._read(group, channel, f)
                if time.time() - max(f.called, f.seen[2] / 1e9 if f.seen else 0) > self.quiet:
                    self._stopped(group, f)
                    return                                    # quiet: the next call follows it again
                await asyncio.sleep(self.poll)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - a lost record never breaks the hook
            self.log(group, f"[{channel}] session file: stopped following {f.path}: {exc!r}")

    async def _looked_for(self, group: str, channel: str, f: _Followed) -> bool:
        """Whether the session's record is there, or comes within `find` seconds (module doc)."""
        end = time.time() + self.find
        while not await self._found(group, channel, f):
            if time.time() >= end:
                return False                                  # the next call looks again
            await asyncio.sleep(min(FIND_EVERY, self.find))
        return True

    async def _found(self, group: str, channel: str, f: _Followed) -> bool:
        """Whether the session's record is there: then recorded as followed."""
        path = await asyncio.to_thread(f.harness.record_path, f.session, f.cwd, f.config)
        follower = f.harness.follower(path) if path else None
        if follower is None:
            return False
        f.path, f.follower = path, follower
        await self._insert(group, channel, [session_file(f.harness.name, f.path)])
        self.log(group, f"[{channel}] session file: following {f.path}")
        return True

    def task(self, group: str, channel: str, task: str, output: Optional[str]) -> None:
        """A background task of the session started, writing to `output`, which is looked at from now on (module
        doc); `output` None: it ended, and is looked at no more."""
        f = self.followed.get((group, channel))
        if f is None or not task:
            return
        if output:
            f.outputs[task] = output
        else:
            f.outputs.pop(task, None)
            f.written.pop(task, None)

    def _activity(self, f: _Followed) -> list:
        """The running background tasks whose output was written since last seen: a `task_activity` fact each."""
        out = []
        for task, path in list(f.outputs.items()):
            at = _written(path)
            if at is not None and at > f.written.get(task, 0):
                f.written[task] = at
                out.append(Fact(Facts.TASK_ACTIVITY, f"{task}.output.{int(at * 1000)}", at, {"task": task, "event": None}))
        return out

    async def _read(self, group: str, channel: str, f: _Followed) -> None:
        """What the record says since it was last read, and what has come due, recorded."""
        now = f.follower.stamp(f.path)                        # (inode, size, mtime), as harness_kit's Follower has it
        facts = []
        if now is not None and now != f.seen:
            if f.seen is not None and f.follower.anew(now, f.seen, f.offset):         # written anew: from its start
                f.follower, f.offset = f.harness.follower(f.path), 0
            if f.follower.database or now[1] - f.offset > 1 << 20:     # a database, or a long read: off the loop
                facts, f.offset = await asyncio.to_thread(f.follower.read_on, f.path, f.offset)
            else:
                facts, f.offset = f.follower.read_on(f.path, f.offset)
            f.seen = now
        facts += f.follower.due(time.time())
        if f.outputs and time.time() - f.looked >= ACTIVITY_SECONDS:
            f.looked = time.time()
            facts += await asyncio.to_thread(self._activity, f)
        if facts:
            await self._insert(group, channel, [fact(x, f.path) for x in facts])

    async def _insert(self, group: str, channel: str, events: list) -> None:
        for i in range(0, len(events), BATCH):
            await self.outbox.record(group, channel, events[i:i + BATCH], beside=True)

    async def close(self) -> None:
        """Every record followed no more."""
        tasks = [f.task for f in self.followed.values() if f.task is not None and not f.task.done()]
        for t in tasks:
            t.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        if self.own_outbox:
            await self.outbox.close()


def _record_written(harness: Harness, session: str, cwd: Optional[str], config: Optional[str]) -> Optional[float]:
    """When the harness's record of `session` was last written; None where it has none."""
    try:
        path = harness.record_path(session, cwd, config)
        return os.stat(path).st_mtime if path else None
    except (OSError, ValueError, TypeError):
        return None


def _written(path: str) -> Optional[float]:
    """When a task's output was last written: its file's time, or a folder's (a workflow's transcripts) newest file's."""
    try:
        if not os.path.isdir(path):
            return os.stat(path).st_mtime
        with os.scandir(path) as found:
            return max((e.stat().st_mtime for e in found if e.is_file()), default=None)
    except OSError:
        return None
