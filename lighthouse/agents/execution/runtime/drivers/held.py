"""Agents' processes held by the supervisor (DESIGN.md, "Steps 16-21", 3.2; choice 6): where the agent service runs
under one (lighthouse/core/clients/supervisor.py's `current`), an agent's terminal and its headless process are the
supervisor's -- it drains each into a ring and keeps its exit status -- and the drivers reach them over its socket, so
the agent service can restart without ending any agent. Without one (the platform's own process, a test's daemon),
the drivers hold them themselves, as before (the runtime's ptys, subprocess).

    active()                  whether this process holds its agents through a supervisor
    spawn(argv, env, cwd, ...)  a process started by the supervisor: a terminal (`size`) or pipes, `keep_fd` passed on to
                              it at the same number (drivers/later.py's), `labels` what it is for (its kind, its session)
    held()                    the agents' processes the supervisor holds for this process: {session id: [Listing]} --
                              each its name there, pid, state, when it started, and what it was labelled with as it
                              started (its kind, the session, its screen, when its agent began having it, where its
                              stdout was read to)
    Held                      ptys.Pty's IO over the supervisor's: what a terminal printed read from its ring after a
                              number (`read`), what is typed, its size, signals, its end (`finish`, collected)
    HeldTerminal              the terminal driver's Terminal (drivers/terminal.py) on a Held terminal
    HeldProc                  a headless agent's process (Popen's part the headless driver uses) on Held pipes: its stdout
                              lines from its ring, the number read up to kept in its labels (`read`), so a reader after a
                              restart goes on where the last left off
    Detached                  the supervisor's connection ended under a reader: the agent service stopping (its agents
                              go on in the supervisor), or the supervisor gone -- what the process did is not recorded

ON A CLIENT (DESIGN.md, 32.3c2): each of these takes `machine` -- the client a run runs on (Agent's `machine`) -- and
then goes to that machine's supervisor, through the machines service's socket for it (runtime/on_machine.py's There:
this process's own token, so it reaches what it started there). A Held there whose connection ends -- the link down,
not this process stopping -- is not let go: its reader waits for the link (`AWAY`, backing off to AWAY_MOST) and goes
on from where it had read, the process having run on there meanwhile; what is typed meanwhile is refused, in plain
words (the machine is not reachable now), never lost unsaid.
"""

import dataclasses
import errno
import subprocess
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, Iterator, List, Optional, Self, Tuple

from lighthouse.core.clients import supervisor as sv
from lighthouse.utils.terminal import ptys

from .terminal import Terminal

WAIT = 30.0                       # a read of a ring waits this long for output, then asks again
AWAY, AWAY_MOST = 1.0, 15.0       # (a run on a client) its link down: tried again after this, doubling to that
KINDS = TERMINAL, HEADLESS = ("terminal", "headless")


@dataclass(frozen=True)
class Listing:
    """A process the supervisor holds for this process's agents, as it lists it (module doc): its labels as the runtime
    gave them (runner.py's `_labels`), `read` where a reader of its stdout read it to."""
    name: str
    pid: int
    state: str                     # "running", or how it ended
    started: float
    kind: str                      # TERMINAL or HEADLESS
    session: str
    fullscreen: bool = False
    since: Optional[float] = None  # when its agent began having it
    read: int = 0
    headless: str = ""             # a headless agent's way (sessions.py's `headless_of`): a process a session, or a turn
    machine: Optional[str] = None  # (32.3c2) the client whose supervisor holds it; None: the home's
    run: str = ""                  # its run's own id, made as it was launched (runner.py's `_labels`); "": none kept

    @classmethod
    def of(cls, listed: Dict[str, Any]) -> "Listing":
        labels: Dict[str, Any] = listed.get("labels") or {}
        since = labels.get("since")
        return cls(name=str(listed.get("name") or ""), pid=int(listed.get("pid") or 0),
                   state=str(listed.get("state") or ""), started=float(listed.get("started") or 0),
                   kind=str(labels.get("kind") or ""), session=str(labels.get("session") or ""),
                   fullscreen=bool(labels.get("fullscreen")),
                   since=float(since) if isinstance(since, (int, float)) and since else None,
                   read=int(labels.get("read") or 0), headless=str(labels.get("headless") or ""),
                   run=labels["run"] if isinstance(labels.get("run"), str) else "")


class Detached(Exception):
    """The supervisor's connection ended: this process lets go of its agents, which go on (module doc)."""


def client(machine: Optional[str] = None) -> Optional[sv.Client]:
    """The supervisor that holds this process's agents on `machine` (None: the home's own); None where none can be
    reached now (on a client: the link down, or no supervisor here to reach it by)."""
    if not machine:
        return sv.current()
    from lighthouse.agents.execution.runtime import on_machine
    from lighthouse.agents.execution.runtime.errors import SessionError
    try:
        return on_machine.There(machine).client()
    except SessionError:
        return None


def active() -> bool:
    return client() is not None


def spawn(argv: List[str], env: Dict[str, str], cwd: str, labels: Dict[str, Any], size: Optional[Tuple[int, int]] = None,
          log: Optional[str] = None, keep_fd: Optional[int] = None, machine: Optional[str] = None) -> Dict[str, Any]:
    """The supervisor's process for `argv` -> its listing {name, pid, seq}: a terminal of `size` (cols, rows), or pipes
    (its stdin held, its stdout a ring, its stderr appended to `log`) -- on `machine` (module doc; None: the home's).
    OSError where it cannot be started."""
    c = client(machine)
    if c is None:
        raise OSError(errno.ENOTCONN, f"{machine} is not reachable now" if machine else
                      "no supervisor holds this process's agents")
    spec: Dict[str, Any] = {"argv": list(argv), "env": sv.without_own(dict(env)), "cwd": cwd, "labels": dict(labels)}
    if size is not None:
        spec["terminal"] = {"cols": int(size[0]), "rows": int(size[1])}
    else:
        spec.update(stdin="pipe", output="ring", **({"log": log} if log else {}))
    if keep_fd is not None:
        spec["fds"] = [{"at": keep_fd}]
    try:
        return c.start(spec, fds=[keep_fd] if keep_fd is not None else [])
    except sv.Refused as exc:
        raise OSError(errno.EIO, f"the supervisor did not start it: {exc}") from None


def held(machine: Optional[str] = None) -> Dict[str, List[Listing]]:
    """The agents' processes the supervisor holds for this process, by session: each its Listing, the newest last --
    on `machine` (None: the home's)."""
    c = client(machine)
    if c is None:
        return {}
    out: Dict[str, List[Listing]] = {}
    try:
        listed = c.list()
    except sv.Refused:
        return {}
    for p in sorted(map(Listing.of, listed), key=lambda p: p.started):
        if p.kind in KINDS and p.session:
            out.setdefault(p.session, []).append(dataclasses.replace(p, machine=machine or None))
    return out


def let_go(name: str, machine: Optional[str] = None) -> None:
    """A process held for no session now: stopped, and forgotten once it has ended."""
    c = client(machine)
    if c is None:
        return
    try:
        c.stop(name, wait=5.0)
        c.wait(name, 10.0)
        c.collect(name)
    except sv.Refused:
        pass


def _call(do: Callable[[sv.Client], Any], machine: Optional[str] = None) -> Any:
    c = client(machine)
    if c is None:
        if machine:
            raise OSError(errno.EHOSTUNREACH, f"{machine} is not reachable now: try again once its link is back "
                                              f"(Settings -> Machines)")
        raise OSError(errno.EBADF, "the terminal is gone: no supervisor")
    try:
        return do(c)
    except sv.Gone as exc:
        if machine:
            _lost(machine)
            raise OSError(errno.EHOSTUNREACH, f"{machine} is not reachable now ({exc}): try again once its link is "
                                              f"back (Settings -> Machines)") from None
        raise OSError(errno.EBADF, f"the terminal is gone: {exc}") from None
    except sv.Refused as exc:
        raise OSError(errno.EBADF, str(exc)) from None


def _lost(machine: str) -> None:
    """`machine`'s supervisor client let go of: made again at its next use (its link back)."""
    from lighthouse.agents.execution.runtime import on_machine
    on_machine.forget(machine)


class Held(ptys.Pty):
    """ptys.Pty's IO done over the supervisor's socket (module doc): `name` its process there, `seq` where in what it
    printed this has read to -- the supervisor's count, which `end` keeps to."""

    held_name = ""
    held_seq = 0
    held_machine: Optional[str] = None  # (32.3c2) the client it runs on; None: the home
    held_code: Optional[int] = None     # its exit code, once read to its end
    held_after: Optional[int] = None    # its exit code, told with the last bytes it printed: said at the next read

    def bind(self, name: str, seq: int = 0, machine: Optional[str] = None) -> Self:
        self.held_name, self.held_seq, self.held_machine = name, seq, machine or None
        return self

    def use_fd(self, act: Callable[[int], Any]) -> Any:
        raise OSError(errno.EBADF, "a terminal the supervisor holds has no fd here")

    def write(self, data: bytes) -> None:
        if self.closed:
            raise OSError(errno.EBADF, "the terminal is gone")
        _call(lambda c: c.input(self.held_name, bytes(data)), self.held_machine)

    def size(self) -> Tuple[int, int]:
        return _call(lambda c: c.size(self.held_name), self.held_machine)

    def set_size(self, cols: int, rows: int) -> None:
        _call(lambda c: c.resize(self.held_name, cols, rows), self.held_machine)

    def _signal(self, sig: str) -> None:
        try:
            _call(lambda c: c.signal(self.held_name, sig), self.held_machine)
        except OSError:
            pass

    def hang_up(self) -> None:
        self._signal("HUP")
        self._signal("CONT")

    def kill(self) -> None:
        self._signal("KILL")

    def _take(self, wait: float) -> bytes:
        """What it printed next, after `held_seq`, waiting up to `wait`; b"" with `held_code` set once it has ended.
        Detached: the connection ended. Where what was after `held_seq` is gone (a reader that starts at the ring's
        start, or fell behind it), what is kept here starts over there."""
        if self.held_machine:
            return self._take_there(wait)
        c = client()
        if c is None:
            raise Detached("no supervisor")
        try:
            data, start, end, _reset, code = c.output(self.held_name, self.held_seq, wait=wait)
        except sv.Gone as exc:
            raise Detached(str(exc)) from None
        except sv.Refused:                              # not held there now (collected): over
            self.held_code = -1 if self.held_code is None else self.held_code
            return b""
        return self._taken(data, start, end, code)

    def _take_there(self, wait: float) -> bytes:
        """`_take` for a run on a client (module doc): its link down, waited for -- backing off from AWAY to
        AWAY_MOST -- and gone on from where it had read; Detached only where this process lets go of its agents."""
        machine = str(self.held_machine)
        away = AWAY
        while True:
            c = client(machine)
            if c is not None:
                try:
                    data, start, end, _reset, code = c.output(self.held_name, self.held_seq, wait=wait)
                    return self._taken(data, start, end, code)
                except sv.Gone:
                    _lost(machine)
                except sv.Refused:                     # not held there now (collected): over
                    self.held_code = -1 if self.held_code is None else self.held_code
                    return b""
            if sv.current() is None:
                raise Detached("this process's supervisor is gone")
            time.sleep(away)
            away = min(away * 2, AWAY_MOST)

    def _taken(self, data: bytes, start: int, end: int, code: Optional[int]) -> bytes:
        """What `output` answered, kept (`_take`'s rest)."""
        if start != self.held_seq:
            with self.changed:
                self.out.clear()
                self.end = start
        self.held_seq = end
        if code is not None:                            # its end: told after these bytes, if any came with it
            if data:
                self.held_after = code
            else:
                self.held_code = code
        return data

    def read(self) -> bytes:
        """What it prints next (Pty's), from the supervisor's ring; b"" once it has ended and all it printed is read."""
        if self.held_after is not None:
            self.held_code, self.held_after = self.held_after, None
            return b""
        while True:
            data = self._take(WAIT)
            if data or self.held_code is not None:
                return data

    def read_now(self) -> bytes:
        """What it printed and this has not read yet, without waiting (b"": nothing more now)."""
        return self._take(0.0)

    def finish(self) -> int:
        """Its end, once all it printed is read: its exit code, as the supervisor kept it, and it forgotten there."""
        code = self.held_code
        c = client(self.held_machine)
        if c is not None:
            try:
                if code is None:
                    code = c.wait(self.held_name, 10.0)
                c.collect(self.held_name)
            except sv.Refused:
                pass
        code = -1 if code is None else code
        with self.fd_lock:
            self.closed = True
        with self.changed:
            self.exited = code
            self.changed.notify_all()
        return code


class HeldTerminal(Terminal, Held):
    """A session's terminal (drivers/terminal.py's Terminal) that the supervisor holds."""

    def catch_up(self) -> None:
        """What it printed and this has not read, read now -- all its ring keeps, for one taken back after a restart --
        kept and its screen drawn from it, before its reader goes on (`follow`)."""
        while True:
            data = self.read_now()
            if not data:
                return
            self.take(data)


class _Input:
    """A headless agent's stdin, as the headless driver writes it (text, flushed or closed): sent to the supervisor."""

    def __init__(self, proc: "HeldProc"):
        self.proc, self.closed = proc, False
        self.buf: List[str] = []

    def write(self, text: str) -> int:
        if self.closed:
            raise ValueError("its input is closed")
        self.buf.append(text)
        return len(text)

    def flush(self) -> None:
        if self.buf:
            data, self.buf = "".join(self.buf).encode("utf-8"), []
            _call(lambda c: c.input(self.proc.name, data), self.proc.machine)

    def close(self) -> None:
        if self.closed:
            return
        try:
            self.flush()
        finally:
            self.closed = True
            try:
                _call(lambda c: c.close_input(self.proc.name), self.proc.machine)
            except OSError:
                pass


class _Lines:
    """A headless agent's stdout, as the headless driver reads it (its lines, as text), from the supervisor's ring:
    after each line, where it was read to kept in the process's labels (`read`)."""

    def __init__(self, proc: "HeldProc", seq: int):
        self.proc, self.seq = proc, seq

    def __iter__(self) -> Iterator[str]:
        held = Held(self.proc.pid, -1).bind(self.proc.name, self.seq, self.proc.machine)
        buf: bytes = b""
        while True:
            data = held.read()
            if not data:
                break
            buf += data
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                self.seq = held.held_seq - len(buf)
                yield line.decode("utf-8", "replace") + "\n"
                try:
                    _call(lambda c: c.label(self.proc.name, {"read": self.seq}), self.proc.machine)
                except OSError:
                    pass
        if buf:
            yield buf.decode("utf-8", "replace")
        self.proc.returncode = held.held_code if held.held_code is not None else -1

    def close(self) -> None:
        pass


class HeldProc:
    """A headless agent's process the supervisor holds: what the headless driver uses of a Popen (module doc)."""

    def __init__(self, name: str, pid: int, read: int = 0, machine: Optional[str] = None):
        self.name, self.pid, self.machine = name, pid, machine or None
        self.returncode: Optional[int] = None
        self.stdin = _Input(self)
        self.stdout = _Lines(self, read)

    def poll(self) -> Optional[int]:
        return self.returncode

    def wait(self, timeout: Optional[float] = None) -> int:
        if self.returncode is None:
            c = client(self.machine)
            code = None
            if c is not None:
                try:
                    code = c.wait(self.name, timeout if timeout is not None else 24 * 3600.0)
                except sv.Refused:
                    code = -1
            if code is None:
                if timeout is not None:
                    raise subprocess.TimeoutExpired(self.name, timeout)
                code = -1
            self.returncode = code
        c = client(self.machine)
        if c is not None:
            try:
                c.collect(self.name)
            except sv.Refused:
                pass
        return self.returncode

    def _signal(self, sig: str) -> None:
        try:
            _call(lambda c: c.signal(self.name, sig, group=False), self.machine)
        except OSError:
            pass

    def terminate(self) -> None:
        self._signal("TERM")

    def kill(self) -> None:
        self._signal("KILL")
