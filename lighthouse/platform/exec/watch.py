"""The watcher a lighthouse_exec program runs under (DESIGN.md, "Step 33", section 4): the supervisor's job is this
process, run by Lighthouse's own Python outside the program's sandbox, and the sandboxed program is its one child -- so
nothing the program does reaches it.

    python -I -S -B watch.py '<limits as JSON>' -- <the sandbox's command ...>

- **Its child's limits**, set in the child before it starts the sandbox (and so before the program's first line), soft
  and hard alike, which the program cannot raise: CPU seconds, a file's size, no core file -- and on Linux its data
  (RLIMIT_DATA: the private memory it writes, what an allocation is; past it, the program's allocation fails:
  MemoryError) and, as a backstop, its address space (RLIMIT_AS, AS_TIMES the limit: what a shared mapping takes).
- **Its child's memory, watched**: every POLL seconds, macOS's footprint of it (libproc's proc_pid_rusage, else ps --
  macOS holds neither rlimit), Linux's resident size of it and every process under it (the sandbox's, /proc); past the
  limit the child is killed, and MEMORY said on stderr -- the job's log, which the platform reads (exec.ts).
- **Its child's time, watched** (`wall`: seconds): past it the child is killed, and TIME said on stderr. The platform
  stops a program at its own time first (exec.ts: `wall` is its timeout and LIMITS.beyond more); this one holds where
  the platform is gone meanwhile (restarted), its job left running with nothing to stop it -- a program waiting uses no
  CPU, so its CPU limit never comes (6 such programs ran on for up to 21 hours, 2026-12-08).

Its stdin and stdout are the program's (inherited): it writes nothing there. Its child is given its environment less
any LIGHTHOUSE_* variable (the supervisor marks its processes so). It ends with its child: its exit code, or
128 + the signal that ended it. The supervisor's stop (exec.ts's: past its time, or Esc) kills its process group, this
watcher and the sandbox with it. Standard library only, Python 3.9 on (sandbox.ts's OLDEST).
"""

import json
import os
import resource
import subprocess
import sys
import time
from typing import Callable, List, Optional

#: What the watcher says on stderr when it killed its child for its memory (exec.ts reads it).
MEMORY = "lighthouse_exec: stopped: memory"
#: What it says when it killed its child past its time (`wall`).
TIME = "lighthouse_exec: stopped: time"
#: Seconds between two reads of the child's memory.
POLL = 0.1
#: Linux's address-space backstop: this many times the memory limit (a thread's reserved arenas count there).
AS_TIMES = 4


def _limited(limits: dict) -> Callable[[], None]:
    """What the child runs before it starts the sandbox: its limits."""
    wanted = [(resource.RLIMIT_CPU, limits.get("cpu")), (resource.RLIMIT_FSIZE, limits.get("file")),
              (resource.RLIMIT_CORE, 0)]
    memory = limits.get("memory")
    if sys.platform.startswith("linux") and isinstance(memory, int):
        wanted += [(resource.RLIMIT_DATA, memory), (resource.RLIMIT_AS, memory * AS_TIMES)]

    def limit() -> None:
        for which, most in wanted:
            if isinstance(most, int) and most >= 0:
                resource.setrlimit(which, (most, most))
    return limit


def _resident_under(pid: int) -> Optional[int]:
    """Linux: the resident size, in bytes, of process `pid` and every process under it (None: it is gone)."""
    parents = {}
    for entry in os.listdir("/proc"):
        if entry.isdigit():
            try:
                with open("/proc/{}/stat".format(entry), "rb") as fh:
                    stat = fh.read()
            except OSError:
                continue
            parents[int(entry)] = int(stat[stat.rindex(b")") + 2:].split()[1])
    if pid not in parents:
        return None
    under, todo = {pid}, [pid]
    while todo:
        at = todo.pop()
        for child, parent in parents.items():
            if parent == at and child not in under:
                under.add(child)
                todo.append(child)
    page, total = os.sysconf("SC_PAGE_SIZE"), 0
    for p in under:
        try:
            with open("/proc/{}/statm".format(p)) as fh:
                total += int(fh.read().split()[1]) * page
        except (OSError, IndexError, ValueError):
            pass
    return total


def _footprint_reader() -> Callable[[int], Optional[int]]:
    """A reader of a process's memory footprint, in bytes (None: gone), on macOS: libproc's, else ps's resident size."""
    try:
        import ctypes

        class Usage(ctypes.Structure):                  # rusage_info_v0 (<sys/resource.h>)
            _fields_ = [("uuid", ctypes.c_uint8 * 16)] + [(f, ctypes.c_uint64) for f in (
                "user_time", "system_time", "pkg_idle_wkups", "interrupt_wkups", "pageins", "wired_size",
                "resident_size", "phys_footprint", "proc_start_abstime", "proc_exit_abstime")]

        libproc = ctypes.CDLL("/usr/lib/libproc.dylib")
        libproc.proc_pid_rusage.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.POINTER(Usage)]

        def footprint(pid: int) -> Optional[int]:
            usage = Usage()
            if libproc.proc_pid_rusage(pid, 0, ctypes.byref(usage)) != 0:
                return None
            return int(max(usage.phys_footprint, usage.resident_size))
        return footprint
    except (OSError, AttributeError):
        def by_ps(pid: int) -> Optional[int]:
            out = subprocess.run(["ps", "-o", "rss=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
            return int(out) * 1024 if out.isdigit() else None
        return by_ps


def _killed(child: "subprocess.Popen[bytes]", said: str) -> int:
    """`child` killed, and why said on stderr -> the watcher's exit code (128 + SIGKILL)."""
    child.kill()
    child.wait()
    sys.stderr.write(said + "\n")
    sys.stderr.flush()
    return 137


def main(argv: List[str]) -> int:
    if len(argv) < 4 or argv[2] != "--":
        sys.stderr.write("usage: watch.py '<limits JSON>' -- <command ...>\n")
        return 64
    limits = json.loads(argv[1])
    own = {k: v for k, v in os.environ.items() if not k.startswith("LIGHTHOUSE")}   # (the supervisor's marks: not the program's)
    child = subprocess.Popen(argv[3:], preexec_fn=_limited(limits), close_fds=False, env=own)
    memory = limits.get("memory")
    footprint: Optional[Callable[[int], Optional[int]]] = None
    if isinstance(memory, int) and sys.platform in ("darwin", "linux"):
        footprint = _footprint_reader() if sys.platform == "darwin" else _resident_under
    wall = limits.get("wall")
    deadline = time.monotonic() + wall if isinstance(wall, (int, float)) and wall > 0 else None
    while (footprint is not None or deadline is not None) and child.poll() is None:
        if footprint is not None:
            used = footprint(child.pid)
            if used is not None and isinstance(memory, int) and used > memory:
                return _killed(child, MEMORY)
        if deadline is not None and time.monotonic() >= deadline:
            return _killed(child, TIME)
        time.sleep(POLL)
    code = child.wait()
    return code if code >= 0 else 128 - code


if __name__ == "__main__":
    os._exit(main(sys.argv))
