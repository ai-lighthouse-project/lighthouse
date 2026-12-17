"""A process as it is recorded: {"pid", "started"}, `started` when it started, so a later process given the same pid --
another start, another boot -- is not taken for it. On Linux the boot's id and the process's start in clock ticks since
boot, as /proc gives them ("<boot id>:<ticks>"); on macOS its start since the epoch, to the microsecond, as the kernel
gives it ("<seconds>.<microseconds>": darwin.py, 2026-12-09); elsewhere nothing can be told (None). Standard library
only.

    identity(pid)                          {"pid", "started"} of a running process, or None
    alive(pid, started, start_unreadable)  whether that same process still runs: True, False, or None
    command(pid)                           its command line, for a refusal's words ("" when it can't be read)

One copy for every side that records processes and asks after them: ag's store (the process of each call's read,
`_reads`), execution's claims (who holds a session open: agents.db's `claims`), the hook server (who sent a request:
peer.py), and the agent layer (whether the process that holds a session, or made its newest call, still runs).
"""

import os
import sys
from typing import Optional

PROC = "/proc"
#: Which system's way: "darwin" asks macOS's kernel (darwin.py), any other reads PROC. A test lays out a /proc of its
#: own on any system by setting this too.
SYSTEM = sys.platform


def _darwin_started(pid) -> Optional[str]:
    """macOS: when `pid` started (darwin.py's `started`); None: no such process. OSError: it can't be told."""
    from . import darwin
    return darwin.started(int(pid))


def _boot_id() -> Optional[str]:
    try:
        with open(os.path.join(PROC, "sys", "kernel", "random", "boot_id"), encoding="ascii") as fh:
            return fh.read().strip()
    except OSError:
        return None


def _stat(pid) -> Optional[list]:
    """The fields of /proc/<pid>/stat after the command (which may hold spaces and ')'); None when it can't be read:
    no such process, no /proc, or a pid that is no number."""
    try:
        with open(os.path.join(PROC, str(int(pid)), "stat"), encoding="ascii", errors="replace") as fh:
            return fh.read().rsplit(")", 1)[-1].split()
    except (OSError, ValueError, TypeError):
        return None


def identity(pid) -> Optional[dict]:
    """{"pid", "started"} of process `pid` (a number, or its digits; `started` as the module doc says), or None if it
    does not run, or that cannot be told (no /proc, not macOS)."""
    if SYSTEM == "darwin":
        try:
            began = _darwin_started(pid)
        except (OSError, ValueError, TypeError):
            return None
        return None if began is None else {"pid": int(pid), "started": began}
    fields = _stat(pid)
    boot = _boot_id()
    if fields is None or len(fields) < 20 or boot is None:
        return None
    return {"pid": int(pid), "started": f"{boot}:{fields[19]}"}      # field 22 of stat: starttime


def alive(pid, started, start_unreadable: Optional[bool] = None) -> Optional[bool]:
    """Whether the process recorded as `pid` (an int), started at `started` (as `identity` gives it), still runs: True;
    False when no process has that pid, or a later one does (another start, another boot); None when it cannot be
    told -- nothing recorded (`pid` no int, `started` no string), or no /proc (on macOS: the kernel could not be asked).

    `start_unreadable`: what a process with that pid whose start can't be read (no boot id, a stat too short) counts
    as. None by default: that can't be told (the agent layer's copy, store/home.py's `process_alive`, said so). False:
    not that process (ag's copy, ag_harness/store/processes.py's `alive`, and the hook server's, peer.py's, said so;
    their callers pass it)."""
    if not isinstance(pid, int) or not isinstance(started, str):
        return None
    if SYSTEM == "darwin":                      # (its start is always read with the process: none unreadable)
        try:
            began = _darwin_started(pid)
        except (OSError, ValueError):
            return None
        return began is not None and started == began
    if not os.path.isdir(PROC):
        return None
    fields = _stat(pid)
    if fields is None:
        return False
    boot = _boot_id()
    if boot is None or len(fields) < 20:
        return start_unreadable
    return started == f"{boot}:{fields[19]}"


def command(pid) -> str:
    """Process `pid`'s command line, its arguments joined by spaces ("" when it can't be read: gone, another user's, no
    way to ask), for the words of a refusal naming it."""
    if SYSTEM == "darwin":
        from . import darwin
        return darwin.command(pid)
    try:
        with open(os.path.join(PROC, str(int(pid)), "cmdline"), "rb") as fh:
            return fh.read().replace(b"\0", b" ").decode(errors="replace").strip()
    except (OSError, ValueError, TypeError):
        return ""
