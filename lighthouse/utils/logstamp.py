"""A process's log lines stamped with the time each was written: a process whose output goes to a log file whole -- a
context manager server's stderr, a hook server's stdout and stderr -- writes lines that, with no time, cannot be laid
beside another process's. One copy for both (until step 20 each kept its own: ag/ag_tools/stamped.py and
hook_server/stamped.py). Standard library only.

    stamp(stream) -> a stream that writes each line of what it is given as "<UTC time, to the millisecond> <line>"
    stamped()     sys.stdout and sys.stderr stamped, for a process whose output is a log (never a protocol's stdout)
"""

import io
import sys
import threading
from datetime import datetime, timezone


def now() -> str:
    """The time a line is stamped with: UTC, ISO, to the millisecond."""
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class Stamped(io.TextIOBase):
    """`stream`, each line it is given stamped with the time its first character was written. Whole lines go out at
    once, under a lock: threads that log at the same time never interleave inside a line."""

    def __init__(self, stream):
        self.stream = stream
        self.lock = threading.Lock()
        self.at_start = True

    def write(self, text: str) -> int:
        if not text:
            return 0
        with self.lock:
            out = []
            for piece in text.splitlines(keepends=True):
                if self.at_start:
                    out.append(now() + " ")
                out.append(piece)
                self.at_start = piece.endswith("\n")
            self.stream.write("".join(out))
        return len(text)

    def flush(self) -> None:
        self.stream.flush()

    def writable(self) -> bool:
        return True

    @property
    def encoding(self):
        return getattr(self.stream, "encoding", "utf-8")

    def fileno(self) -> int:
        return self.stream.fileno()

    def isatty(self) -> bool:
        return False


def stamp(stream):
    """`stream` stamped (`Stamped`); one stamped already, as it is."""
    return stream if isinstance(stream, Stamped) else Stamped(stream)


def stamped(stdout: bool = True) -> None:
    """This process's stderr -- and its stdout, unless `stdout` is False (a protocol's channel) -- stamped."""
    sys.stderr = stamp(sys.stderr)
    if stdout:
        sys.stdout = stamp(sys.stdout)

