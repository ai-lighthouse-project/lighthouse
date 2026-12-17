"""A process in a pseudo-terminal of its own, and what it printed: an agent's terminal's (the agent layer's terminal
driver), and the supervisor's terminals' start and size. Unix only (AVAILABLE). Standard library only: the supervisor
imports it (a change here is the supervisor's, live only at a full restart, which ends every agent).

    fork()       a child forked into a new pseudo-terminal, its controlling terminal: (its pid, the terminal's fd) in
                 the parent, (0, an fd of no use) in the child -- which sizes it (`resize(0, ...)`) before its program
    resize(fd, cols, rows)
                 a terminal made `cols` x `rows` (its process told: SIGWINCH); `size_of(fd)` its (cols, rows)
    spawn(argv, env, cwd, cols, rows)
                 the process started in a new pseudo-terminal, sized before it runs: (its pid, the terminal's fd)
    Pty          that terminal: written to and sized only while it is open, hung up, its output kept (the last `limit`
                 bytes, `keep`) and read after a byte (`after`), and its end (`finish`)

Its fd is closed by the one that reads it, once the process has ended (`finish`). From then on its number is free, and
the next file or socket opened takes it: what would use it after -- a late write, a paste's Enter typed a moment after
the paste, a resize -- goes through `use_fd`, which refuses once it is closed.
"""

import errno
import os
import signal
import struct
import threading
from typing import Any, Callable, List, Optional, Tuple

try:                                    # a pseudo-terminal: Unix only
    import fcntl
    import pty
    import termios
    AVAILABLE = True
except ImportError:
    AVAILABLE = False

READ_SIZE = 65536                       # the most read of what it printed at once
#: The platform's own terminal's variables, left out of the page's terminal. The harness's composer uses faint
#: styling to distinguish its placeholder from typed text, so the platform's NO_COLOR must not carry over.
OUTER_TERMINAL = ("TMUX", "TMUX_PANE", "STY", "TERM_PROGRAM", "TERM_PROGRAM_VERSION", "TERM_SESSION_ID", "WINDOWID",
                  "VTE_VERSION", "KITTY_WINDOW_ID", "WEZTERM_PANE", "ITERM_SESSION_ID", "NO_COLOR")

#: What `after` answers: the bytes, where they end, whether they start further back than asked (all that is kept: a
#: reader starts over), and the process's exit code (None while it runs).
Printed = Tuple[bytes, int, bool, Optional[int]]


def fork() -> Tuple[int, int]:
    """A child forked into a new pseudo-terminal, which is its controlling terminal (its session's, its stdin, stdout
    and stderr): (its pid, the terminal's fd) in the parent; (0, an fd of no use) in the child. OSError where no
    terminal could be made."""
    return pty.fork()


def resize(fd: int, cols: int, rows: int) -> None:
    """The terminal on `fd` -- its fd in the parent, 0 in the child -- made `cols` x `rows`: its process told
    (SIGWINCH). OSError where it cannot be (the fd closed)."""
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))


def size_of(fd: int) -> Tuple[int, int]:
    """(cols, rows) of the terminal on `fd`, as it is now. OSError where it cannot be read."""
    rows, cols = struct.unpack("HHHH", fcntl.ioctl(fd, termios.TIOCGWINSZ, b"\0" * 8))[:2]
    return cols, rows


def spawn(argv: List[str], env: dict, cwd: str, cols: int, rows: int, keep_fd: Optional[int] = None) -> Tuple[int, int]:
    """`argv` run in a new pseudo-terminal, `cols` x `rows`, in `cwd`, in the environment `env`, its program found on
    the PATH; `keep_fd` left open in it (and in it alone: made inheritable in the child only). -> (its pid, the
    terminal's fd). OSError where no terminal could be made; a program that cannot be run exits 127."""
    pid, fd = fork()
    if pid == 0:                        # the child: its terminal sized, then the program
        try:
            resize(0, cols, rows)
            os.chdir(cwd)
            if keep_fd is not None:
                os.set_inheritable(keep_fd, True)
            os.execvpe(argv[0], argv, env)
        finally:
            os._exit(127)
    return pid, fd


class Pty:
    """A process in a pseudo-terminal (`spawn`'s pid and fd), and what it printed: `out`, the last bytes kept, ends at
    `end`, how many it printed in all; `exited`, its exit code once it has ended. `changed` is notified at each change of
    them."""

    def __init__(self, pid: int, fd: int):
        self.pid, self.fd = pid, fd
        self.out = bytearray()
        self.end = 0
        self.exited: Optional[int] = None
        self.changed = threading.Condition()
        self.fd_lock = threading.Lock()  # its fd used (`use_fd`) or closed (`finish`) by one at a time
        self.closed = False              # its fd closed, once its process has ended

    def use_fd(self, act: Callable[[int], Any]) -> Any:
        """act(fd): what it returns -- while the terminal is open. Once it is closed, an OSError, and act not called."""
        with self.fd_lock:
            if self.closed:
                raise OSError(errno.EBADF, "the terminal is gone")
            return act(self.fd)

    def write(self, data: bytes) -> None:
        """`data` written to it, all of it; OSError once it is gone."""
        while data:
            data = data[self.use_fd(lambda fd: os.write(fd, data)):]

    def size(self) -> Tuple[int, int]:
        """(cols, rows), as its terminal is now; OSError once it is gone."""
        return self.use_fd(size_of)

    def set_size(self, cols: int, rows: int) -> None:
        """Its terminal made `cols` x `rows`: its process told (SIGWINCH). OSError once it is gone."""
        self.use_fd(lambda fd: resize(fd, cols, rows))

    def hang_up(self) -> None:
        """Closed as a terminal window is: its process group hung up."""
        for sig in (signal.SIGHUP, signal.SIGCONT):
            try:
                os.killpg(self.pid, sig)
            except OSError:
                pass

    def kill(self) -> None:
        """Its process group killed: one still there a while after it was hung up."""
        try:
            os.killpg(self.pid, signal.SIGKILL)
        except OSError:
            pass

    def read(self) -> bytes:
        """What it prints next, waited for; b"" once its process and its terminal are gone. Its reader's alone."""
        try:
            return os.read(self.fd, READ_SIZE)
        except OSError:                  # EIO: the process and its terminal are gone
            return b""

    def keep(self, chunk: bytes, limit: int) -> None:
        """`chunk`, read from it, kept -- the last `limit` bytes of all it printed -- and its watchers woken."""
        with self.changed:
            self.out += chunk
            self.end += len(chunk)
            if len(self.out) > limit:
                del self.out[:len(self.out) - limit]
            self.changed.notify_all()

    def finish(self) -> int:
        """Once what it prints has ended (`read`'s b""): its process reaped, its fd closed (nothing uses its number
        after), its end told. -> its exit code (-1: not known)."""
        try:
            _, status = os.waitpid(self.pid, 0)
            code = os.waitstatus_to_exitcode(status)
        except ChildProcessError:
            code = -1
        with self.fd_lock:
            self.closed = True
            try:
                os.close(self.fd)
            except OSError:
                pass
        with self.changed:
            self.exited = code
            self.changed.notify_all()
        return code

    def after(self, since: int, wait: float = 0.0) -> Printed:
        """What it printed after byte `since`, waiting up to `wait` seconds for something: (the bytes, where they end,
        whether they start further back than asked -- all that is kept --, its exit code or None)."""
        with self.changed:
            if self.end <= since and self.exited is None and wait > 0:
                self.changed.wait(wait)
            start = self.end - len(self.out)
            reset = since < start or since > self.end
            data = bytes(self.out) if reset else bytes(self.out[since - start:])
            return data, self.end, reset, self.exited
