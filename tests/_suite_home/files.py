"""The files a test module leaves open, counted as each module's tests end -- after its tearDownModule and module
cleanups -- against the count before its setUpModule. A module leaving more than FILES_LEFT open fails, as an error of
its tearDownModule naming what it left.

Why: a run in one process (the selection's `pyrun`, CI's) holds every file each module leaves, and stops with "Too many
open files" at the limit (a Mac's is 2,560 by default). The context side keeps a connection to a home's database per
thread until the thread ends (lighthouse/agents/context/store/connection.py): on the test's own thread, which never ends,
each test home it touched kept about ten files (the database, the log attached, their -wal and -shm) -- 2,776 over the
suite -- until each test released it (`connection.release()`, in its tearDown; lighthouse/testing's HomeBase does).

On however the tests run: the suite's guard (tests/_suite_home) imports this module, which wraps unittest's module
fixtures -- TestSuite._handleModuleFixture and _handleModuleTearDown, where setUpModule and tearDownModule run. Those
are unittest's own names, not its API: where a Python's unittest has them not, nothing is counted and NOT_COUNTED
says why -- test_suite_home fails on it, so the check never goes quietly."""

import gc
import os
import stat
import sys
import time
import unittest.suite

#: The most files a module may leave open: what a process keeps once for all (a client of a service, a cache's
#: connection), opened by the first module that asks.
FILES_LEFT = 8
#: How long a module's files may take to close once it has ended (a server's thread closing its own as it stops).
SETTLE = 3.0
_FD_DIR = "/proc/self/fd" if os.path.isdir("/proc/self/fd") else "/dev/fd"
_SUITE = unittest.suite.TestSuite
_NAMES = ("_handleModuleFixture", "_handleModuleTearDown", "_get_previous_module", "_createClassOrModuleLevelException")


class FilesLeftOpen(AssertionError):
    pass


def open_files() -> list:
    """This process's open file descriptors (the listing's own left out)."""
    try:
        listed = [int(n) for n in os.listdir(_FD_DIR) if n.isdigit()]
    except OSError:
        return []
    out = []
    for fd in listed:
        try:
            os.fstat(fd)
        except OSError:
            continue                                # the listing's own, closed by now
        out.append(fd)
    return out


def named(fd: int) -> str:
    """What `fd` is: a file's path (a device's), else its kind."""
    try:
        if _FD_DIR.startswith("/proc"):
            return os.readlink(f"/proc/self/fd/{fd}")
        mode = os.fstat(fd).st_mode
        if stat.S_ISSOCK(mode) or stat.S_ISFIFO(mode):
            return "a socket" if stat.S_ISSOCK(mode) else "a pipe"
        import fcntl
        got = fcntl.fcntl(fd, fcntl.F_GETPATH, b"\0" * 1024)
        return got.split(b"\0", 1)[0].decode(errors="replace")
    except (OSError, AttributeError):
        return "?"


def left_open(before: set) -> list:
    """The files opened since `before` still open -- waited for, SETTLE at most (garbage collected first), while there
    are more than FILES_LEFT."""
    left = [fd for fd in open_files() if fd not in before]
    if len(left) <= FILES_LEFT:
        return left
    gc.collect()
    end = time.monotonic() + SETTLE
    while True:
        left = [fd for fd in open_files() if fd not in before]
        if len(left) <= FILES_LEFT or time.monotonic() > end:
            return left
        time.sleep(0.1)


def said(module: str, left: list) -> str:
    """What `module` left (`left`, its descriptors), named, the same file's counted once."""
    import collections
    names = collections.Counter(named(fd) for fd in left).most_common()
    shown = "\n  ".join(f"{n}" + (f" (x{k})" if k > 1 else "") for n, k in names[:12])
    if len(names) > 12:
        shown += f"\n  ... and {len(names) - 12} more"
    return (f"{module} left {len(left)} files open (a module may leave {FILES_LEFT}): close what its tests open, in "
            f"their tearDown -- a test home's connections: `connection.release()` (tests/_suite_home/files.py)\n"
            f"  {shown}")


def _install() -> str:
    """unittest's module fixtures wrapped (module doc) -> "" , or why they cannot be."""
    missing = [n for n in _NAMES if not callable(getattr(_SUITE, n, None))]
    if missing:
        return (f"Python {sys.version.split()[0]}'s unittest has no TestSuite.{', TestSuite.'.join(missing)}: "
                "the files a module leaves open are not counted (tests/_suite_home/files.py)")
    if getattr(_SUITE, "_lighthouse_files_counted", False):
        return ""
    fixture, teardown = _SUITE._handleModuleFixture, _SUITE._handleModuleTearDown

    def _handleModuleTearDown(self, result):
        """unittest's -- the module before torn down: its tearDownModule, its module cleanups -- then what it left
        counted against the count before it was set up; and the count taken for the module set up next."""
        module = self._get_previous_module(result)
        teardown(self, result)
        before, result._files_before = getattr(result, "_files_before", None), None
        if module is not None and before is not None and before[0] == module \
                and not getattr(result, "_moduleSetUpFailed", False):
            left = left_open(before[1])
            if len(left) > FILES_LEFT:
                try:                                # (unittest reports the exception being handled: sys.exc_info)
                    raise FilesLeftOpen(said(module, left))
                except FilesLeftOpen as exc:
                    self._createClassOrModuleLevelException(result, exc, "tearDownModule", module)
        upcoming, result._files_next = getattr(result, "_files_next", None), None
        if upcoming is not None:
            result._files_before = (upcoming, set(open_files()))

    def _handleModuleFixture(self, test, result):
        """unittest's: on a new module, the one before torn down (counted, and this one's count taken: above), then
        this one's setUpModule."""
        if test.__class__.__module__ != self._get_previous_module(result):
            result._files_next = test.__class__.__module__
        fixture(self, test, result)

    _SUITE._handleModuleFixture = _handleModuleFixture
    _SUITE._handleModuleTearDown = _handleModuleTearDown
    _SUITE._lighthouse_files_counted = True
    return ""


#: Why the files modules leave open are not counted, "" when they are (test_suite_home fails on it).
NOT_COUNTED = _install()
if NOT_COUNTED:
    sys.stderr.write(f"tests: {NOT_COUNTED}\n")
