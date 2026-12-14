"""An agent run headless (the runtime's headless driver), as its harness runs that way (its `headless`): one process
for the session ("session"), driven through its harness's own protocol -- its `headless_driver`
(harnesses/driver.py: Claude Code's stream-json control, codex's app server) says what to write to it (`write`) and
what each line it prints means (`lines`); or a process per turn, the message on its stdin, ending with the turn
("turn"). Its stderr, and every line it printed, go to its log (sessions.py's `log_path`).

    HeadlessAgent    one session's running process, and what waits for it: started (`start`), written to (`write`; a
                     process per turn's message, `give_last`), read (`lines`; as its harness reads a turn's, `events`),
                     and ended
    Process          what it uses of its process: subprocess.Popen's, with pipes (`start`), or the supervisor's
                     (drivers/held.py's HeldProc) -- one Protocol for both

Its runner (runner.py) decides what each event means for the session: a turn's end, the next message, its end.
"""

import json
import subprocess
import threading
import time
from typing import IO, TYPE_CHECKING, Any, Dict, Iterator, List, Optional, Protocol, Tuple, cast

from galaxia.utils.processes import end_group

if TYPE_CHECKING:
    from galaxia.agents.execution.harnesses.driver import Ask, Driver


class Input(Protocol):
    """A process's stdin, as the driver writes it: text."""

    def write(self, text: str, /) -> int: ...

    def flush(self) -> None: ...

    def close(self) -> None: ...


class Output(Protocol):
    """A process's stdout, as the driver reads it: its lines, as text."""

    def __iter__(self) -> Iterator[str]: ...

    def close(self) -> None: ...


class Process(Protocol):
    """What the driver uses of its agent's process (module doc): its pid, its stdin and stdout (each there: started
    with pipes), whether and how it ended."""

    @property
    def pid(self) -> int: ...

    @property
    def stdin(self) -> Input: ...

    @property
    def stdout(self) -> Output: ...

    def poll(self) -> Optional[int]: ...

    def wait(self, timeout: Optional[float] = None) -> int: ...

    def terminate(self) -> None: ...

    def kill(self) -> None: ...


class _Piped:
    """A Popen started with pipes (`start`), as a Process: its stdin and stdout there."""

    def __init__(self, proc: "subprocess.Popen[str]"):
        self.proc = proc
        self.stdin: IO[str] = cast(IO[str], proc.stdin)
        self.stdout: IO[str] = cast(IO[str], proc.stdout)

    @property
    def pid(self) -> int:
        return self.proc.pid

    def poll(self) -> Optional[int]:
        return self.proc.poll()

    def wait(self, timeout: Optional[float] = None) -> int:
        return self.proc.wait(timeout)

    def terminate(self) -> None:
        self.proc.terminate()

    def kill(self) -> None:
        self.proc.kill()


class HeadlessAgent:
    """One session's running process and what waits for it."""

    def __init__(self, proc: Process, log: Any):
        self.proc, self.log = proc, log
        self.since = time.time()        # when it started: what Claude Code started in the background before was not its
        self.busy = False               # a turn was sent and its result has not come back
        self.yielding = False           # between turns: gives way to another process opening the session
        self.taken = False              # another process took the session over: it is being stopped
        self.unsure = False             # whether it still has the session could not be established: asked again, and
        #                                 answered that it has, before anything more is written to it
        self.ended = False              # the page ended it (`stop`), whatever it was doing
        self.kept = False               # put away: its end is kept, and a message meanwhile waits for the next
        self.queue: List[str] = []      # messages waiting for the turn to end (or, a driver that steers, to be given)
        self.reader: Optional[threading.Thread] = None
        self.driver: Optional["Driver"] = None     # its harness's protocol, a session's process ("session")
        self.given: List[Tuple[int, str, bool]] = []   # (key, text, steered): the messages written to it, not taken
        #                                                in yet -- `steered`, written into a turn under way: it waits
        self.asks: Dict[str, "Ask"] = {}           # what it waits on an answer to, by the driver's id for it
        self.keys = 0                              # the messages given so far: each one's key
        self.stopped_at: Optional[float] = None    # when a key that stops a turn last interrupted it

    @classmethod
    def start(cls, argv: List[str], cwd: str, env: Dict[str, str], log: Any,
              keep_fd: Optional[int] = None) -> "HeadlessAgent":
        """`argv` run in `cwd`, in a process group of its own: its stdin and stdout pipes, its stderr `log`, `keep_fd`
        left open in it (drivers/later.py's: what it is launched by). OSError where it cannot be."""
        proc = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log,
                                text=True, bufsize=1, start_new_session=True,
                                pass_fds=() if keep_fd is None else (keep_fd,))
        return cls(_Piped(proc), log)

    @property
    def pid(self) -> int:
        return self.proc.pid

    def running(self) -> bool:
        return self.proc.poll() is None

    def give(self, line: str) -> None:
        """A message, as its harness takes one (`headless_message`), on its stdin. OSError or ValueError: it is gone."""
        self.proc.stdin.write(line)
        self.proc.stdin.flush()

    def write(self, lines: List[str]) -> None:
        """What its driver says to write, on its stdin, in order. OSError or ValueError: it is gone."""
        for line in lines:
            self.proc.stdin.write(line)
        if lines:
            self.proc.stdin.flush()

    def lines(self) -> Iterator[Dict[str, Any]]:
        """What it prints, until it exits: each line logged, and each that is a JSON object yielded, for its driver to
        read. Its reader's."""
        for line in self.proc.stdout:
            self.log.write(line)
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if isinstance(event, dict):
                yield cast(Dict[str, Any], event)

    def give_last(self, line: str) -> None:
        """A turn's one message on its stdin, which is then closed (a process per turn)."""
        try:
            self.proc.stdin.write(line)
            self.proc.stdin.close()
        except OSError:
            pass

    def end_input(self) -> None:
        """Its stdin closed: idle, it exits."""
        try:
            self.proc.stdin.close()
        except (OSError, ValueError):
            pass

    def cut_off(self) -> None:
        """Its process group ended: a turn cut off."""
        try:
            end_group(self.proc.pid)
        except OSError:
            pass

    def events(self, harness: Any) -> Iterator[Dict[str, Any]]:
        """What it prints, until it exits: each line logged, and each that is JSON read as `harness` (harness_kit's)
        reads it (`headless_event`: a turn's end, an error, its harness's own id for the session) -- {} where it says
        nothing of it. Its reader's."""
        for line in self.proc.stdout:
            self.log.write(line)
            try:
                event = json.loads(line)
            except ValueError:
                continue
            yield (harness.headless_event(event) if harness is not None else None) or {}

    def finish(self) -> int:
        """Once it has printed all: its process waited for, its pipes closed. -> its exit code."""
        code = self.proc.wait()
        for pipe in (self.proc.stdin, self.proc.stdout):
            try:
                pipe.close()
            except OSError:
                pass
        return code
