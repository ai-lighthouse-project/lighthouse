"""A test run's own temporary folder (DESIGN.md, "Testing"): every file a run's tests make in "the temporary folder",
and every process they leave behind, found in one place and ended with the run.

    Run()                the run's folder made -- /tmp/gxt.XXXXXX (short: see ROOT), held by a lock for the run's life
                         -- and TMPDIR pointed at it for this process and all it starts (Python's tempfile, Node's
                         os.tmpdir, Playwright's and Chromium's folders); the folders of earlier runs that have ended
                         swept first (`sweep`)
      .left()            what still runs from the folder: each process whose command line or working folder names it
      .end()             those killed (with every process under them), the folder removed -> what was left running
    sweep()              every run folder whose run has ended (its lock free: the run's process gone, however it went)
                         -- what still runs from it killed, the folder removed
    in_run()             whether this process is in a run already (its temporary folder a run's)

Standard library only: the suite's guard (tests/_suite_home) uses it as a test module run alone starts, before anything
reads a home; the selection's `run` (runners.py) as it starts each run."""

import errno
import fcntl
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from typing import Dict, List, Optional, Tuple

PREFIX = "gxt."
LOCK = ".run.lock"
#: The system's temporary folder as it was before the run's: what the run's own folder is told apart from.
ROOT_ENV = "LIGHTHOUSE_TESTS_TMP_ROOT"
#: A folder made this recently with no lock in it yet is not swept (its run between making it and locking it).
YOUNG = 30.0


def root() -> str:
    """Where run folders go: /tmp where there is one -- a path SHORTER than a Mac's temporary folder (49 bytes, under
    /var/folders), as CI's Linux /tmp is, so that a socket's path in a test's home stays under the 104 bytes a Unix
    socket's may have and is placed as it would be without the run's folder (a longer one moves it: core/home.py's
    socket_path) -- else the system's temporary folder."""
    if os.name == "posix" and os.path.isdir("/tmp") and os.access("/tmp", os.W_OK | os.X_OK):
        return "/tmp"
    return os.environ.get(ROOT_ENV) or tempfile.gettempdir()


def in_run() -> bool:
    """Whether this process's temporary folder is a run's (it was started in a run, or made one)."""
    return os.path.basename(os.path.realpath(tempfile.gettempdir()).rstrip(os.sep)).startswith(PREFIX)


def _processes() -> List[Tuple[int, int, str]]:
    """(pid, parent's pid, command line) of every process, as `ps` lists them now."""
    try:
        out = subprocess.run(["ps", "-A", "-ww", "-o", "pid=,ppid=,command="], capture_output=True, text=True,
                             timeout=60).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    found = []
    for line in out.splitlines():
        parts = line.strip().split(None, 2)
        if len(parts) >= 2:
            try:
                found.append((int(parts[0]), int(parts[1]), parts[2] if len(parts) > 2 else ""))
            except ValueError:
                pass
    return found


def _cwds() -> Dict[int, str]:
    """Each process's working folder (lsof), where it can say."""
    try:
        out = subprocess.run(["lsof", "-n", "-P", "-d", "cwd", "-Fpn"], capture_output=True, text=True,
                             timeout=60).stdout
    except (OSError, subprocess.TimeoutExpired):
        return {}
    cwds: Dict[int, str] = {}
    pid = None
    for line in out.splitlines():
        if line.startswith("p"):
            pid = int(line[1:])
        elif line.startswith("n") and pid is not None:
            cwds[pid] = line[1:]
    return cwds


def running_from(folder: str) -> List[Tuple[int, str]]:
    """(pid, command line) of each process whose command line or working folder names `folder` -- this one, and those
    it runs under, left out."""
    names = {os.path.abspath(folder).rstrip(os.sep), os.path.realpath(folder).rstrip(os.sep)}

    def names_it(text: str) -> bool:
        return any(n + os.sep in text or text.endswith(n) or (n + " ") in text for n in names)

    mine = {os.getpid()}
    p = os.getppid()
    procs = _processes()
    parents = {pid: ppid for pid, ppid, _ in procs}
    while p and p not in mine and p != 1:
        mine.add(p)
        p = parents.get(p, 0)
    cwds = _cwds()
    return [(pid, cmd) for pid, _, cmd in procs
            if pid not in mine and pid != 1 and (names_it(cmd) or names_it(cwds.get(pid, "") + " "))]


def kill(found: List[Tuple[int, str]]) -> None:
    """Each process found, and every process under it, SIGKILLed -- each by its own pid (a process a supervisor starts
    is a session of its own: its group is not its parent's)."""
    procs = _processes()
    kids: Dict[int, List[int]] = {}
    for pid, ppid, _ in procs:
        kids.setdefault(ppid, []).append(pid)
    spare = {os.getpid(), 1}
    todo, pids = [pid for pid, _ in found], []
    while todo:
        p = todo.pop()
        if p in pids or p in spare:
            continue
        pids.append(p)
        todo += kids.get(p, [])
    for p in pids:
        try:
            os.kill(p, signal.SIGKILL)
        except OSError:
            pass


def _ended(folder: str) -> bool:
    """Whether `folder`'s run has ended: no process holds its lock (its run's process gone, however it went)."""
    try:
        fd = os.open(os.path.join(folder, LOCK), os.O_RDWR)
    except OSError:
        try:
            return time.time() - os.stat(folder).st_mtime > YOUNG       # (no lock in it: one made, never locked)
        except OSError:
            return False
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError as e:
        if e.errno not in (errno.EWOULDBLOCK, errno.EAGAIN):
            raise
        return False
    finally:
        os.close(fd)


def sweep(where: Optional[str] = None) -> List[Tuple[str, List[Tuple[int, str]]]]:
    """Every run folder in `where` (default: `root()`) whose run has ended: what still runs from it killed, the folder
    removed -> [(folder, what was left running)]."""
    where = where or root()
    swept = []
    try:
        names = [n for n in os.listdir(where) if n.startswith(PREFIX)]
    except OSError:
        return swept
    for n in sorted(names):
        folder = os.path.join(where, n)
        if not os.path.isdir(folder) or os.path.islink(folder) or not _ended(folder):
            continue
        left = running_from(folder)
        kill(left)
        shutil.rmtree(folder, ignore_errors=True)
        swept.append((folder, left))
    return swept


class Run:
    """This process's run folder (module doc): made in `where` (default: `root()`), TMPDIR pointed at it, held locked
    until `end()` -- or this process's end, however it ends (the lock is the OS's: released with the process)."""

    def __init__(self, where: Optional[str] = None) -> None:
        where = where or root()
        os.environ.setdefault(ROOT_ENV, tempfile.gettempdir())
        self.swept = sweep(where)
        self.folder = tempfile.mkdtemp(prefix=PREFIX, dir=where)
        self._fd = os.open(os.path.join(self.folder, LOCK), os.O_RDWR | os.O_CREAT, 0o600)
        fcntl.flock(self._fd, fcntl.LOCK_EX)
        os.set_inheritable(self._fd, False)
        os.environ["TMPDIR"] = self.folder + os.sep
        tempfile.tempdir = None
        self.ended = False

    def left(self) -> List[Tuple[int, str]]:
        return running_from(self.folder)

    def end(self) -> List[Tuple[int, str]]:
        """What still runs from the folder killed, the folder removed, its lock let go -> what was left running."""
        if self.ended:
            return []
        self.ended = True
        left = self.left()
        kill(left)
        shutil.rmtree(self.folder, ignore_errors=True)
        try:
            os.close(self._fd)
        except OSError:
            pass
        return left


def said(left: List[Tuple[int, str]], most: int = 5) -> List[str]:
    """What was left running, a line each (the first `most`), short."""
    lines = [f"  pid {pid}: {cmd[:160]}" for pid, cmd in left[:most]]
    if len(left) > most:
        lines.append(f"  ... and {len(left) - most} more")
    return lines


if __name__ == "__main__":
    for folder, left in sweep(sys.argv[1] if len(sys.argv) > 1 else None):
        print(folder, len(left))
