"""The home the suite runs on: never the user's own, whatever LIGHTHOUSE_HOME says.

Code that falls back to the default home writes there: Lighthouse's -- LIGHTHOUSE_HOME's, else ~/.lighthouse: lighthouse.core.home's
LIGHTHOUSE and the context side's paths.HOME, read as they are imported; the agent service, the platform and the
`lighthouse` command as they run. A shell's LIGHTHOUSE_HOME is often the user's real home. So as the suite starts, if it is
unset or names a folder that is not a temporary one, it is set to a fresh home in the temporary folder, removed as the
process exits, and said so once; a temporary one (`mktemp -d`) is kept as it is.

It runs first, however a test module is run: every one imports it before anything outside the standard library
(tests/selection/checks.py, "unguarded test modules", checks it), so a module run on its own -- by name from tests/
or from the repository's root (tests/__init__.py puts tests/ on the path there), or as a script -- is guarded as the
whole suite is. `python -m unittest discover` in tests/ -- CI's command, and the usual one, with `-t .` or without --
imports this folder's packages and test modules in sorted order, packages whatever their name, and `_` sorts before
them all (test_suite_home.py checks that nothing comes before it); tests/context/ imports it first when it runs alone.
So it is set before any module that reads a home is imported, and every process the tests start inherits it. (A
tests/context/ module run as a script, or by name from that folder, has no tests/ on its path: it stops at that
import, before anything reads a home.)

`NOT_TEMPORARY`: folders (os.pathsep apart) the guard takes for the user's own home though they are in the temporary
folder -- for a test of the guard, which runs tests on a stand-in for the user's home and checks it is left as it
was.

The clients' folder (LIGHTHOUSE_CLIENTS, else ~/.lighthouse-clients: lighthouse/core/machines/client.py) is moved the same way.
And the suite is marked as tests (TESTING, GX_TESTING=1, for this process and every one it starts -- a name the tests'
stripping of LIGHTHOUSE_* and AG_* leaves): under it, wherever a command or a service picks its home, the user's own --
~/.lighthouse, its server's folder, the clients' -- is refused, said, rather than used (lighthouse/core/home.py's UNDER TESTS;
GX_TESTING_DEFAULT_HOME=1 a test that means it).

A process that is not in a test run already (the selection's `run` makes one for all it starts) makes its own run
folder first (tests/selection/runfolder.py): its temporary folder -- every home, socket and file its tests make there,
and every process they start -- ended with it, whatever its tests leave; one a killed process left is swept by the
next."""

import atexit
import os
import shutil
import sys
import tempfile

NOT_TEMPORARY = "LIGHTHOUSE_TESTS_NOT_TEMPORARY"
LIGHTHOUSE = "LIGHTHOUSE_HOME"
CLIENTS = "LIGHTHOUSE_CLIENTS"
TESTING = "GX_TESTING"                  # (lighthouse/core/home.py's TESTING_ENV)
#: The modules that read a home as they are imported: imported before the guard, they would keep the home it moves the
#: suite off.
READ_AS_IMPORTED = ("lighthouse.core.home", "lighthouse.agents.context.store.paths")


def temporary(path: str) -> bool:
    """Whether `path` is a folder in the computer's temporary folder -- the run's, or the system's it was made in
    (runfolder's ROOT_ENV) -- and not one NOT_TEMPORARY names. One that is not, as written, is not looked at (no
    symbolic link of it followed): the user's home is never touched."""
    real = os.path.realpath(path)                   # (a link out of it is not in it)
    taken = {os.path.realpath(p) for p in os.environ.get(NOT_TEMPORARY, "").split(os.pathsep) if p}
    roots = {tempfile.gettempdir(), os.environ.get("LIGHTHOUSE_TESTS_TMP_ROOT") or tempfile.gettempdir()}
    if real in {os.path.realpath(top) for top in roots}:
        return False                                # (a temporary folder itself -- the run's, which is in the system's)
    for top in roots:
        tops = tuple({os.path.abspath(top) + os.sep, os.path.realpath(top) + os.sep})
        if os.path.abspath(path).startswith(tops) and real.startswith(os.path.realpath(top) + os.sep):
            return real not in taken
    return False


def _run_folder() -> None:
    """This process's own run folder (module doc), unless it is in a run already -- on a system with file locks."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        from selection import runfolder             # (standard library only)
    except ImportError:                             # (no fcntl: Windows)
        return
    finally:
        sys.path.pop(0)
    if runfolder.in_run():
        return
    run = runfolder.Run()
    atexit.register(run.end)                        # (registered first: run last, after the services below end)


def _guard() -> None:
    os.environ[TESTING] = "1"
    said = {name: os.environ.get(name) or "" for name in (LIGHTHOUSE, CLIENTS)}
    moved = [name for name, was in said.items() if not (was and temporary(was))]
    if not moved:
        return
    early = [m for m in READ_AS_IMPORTED if m in sys.modules]
    if early and LIGHTHOUSE in moved:
        raise RuntimeError(f"tests: {', '.join(early)} read a home before the suite's guard ran (tests/_suite_home)")
    if LIGHTHOUSE in moved:
        home = tempfile.mkdtemp(prefix="lighthouse-tests-home-")
        atexit.register(shutil.rmtree, home, True)
        os.environ[LIGHTHOUSE] = home
    if CLIENTS in moved:
        clients = tempfile.mkdtemp(prefix="lighthouse-tests-clients-")
        atexit.register(shutil.rmtree, clients, True)
        os.environ[CLIENTS] = clients
    for name in (n for n in moved if n == LIGHTHOUSE):    # (the clients' folder moved without a word)
        was = said[name]
        why = f"{name} ({was}) is not a temporary folder" if was else f"{name} is not set"
        sys.stderr.write(f"tests: {why}: the suite runs on a home of its own, {os.environ[name]}\n")


_run_folder()
_guard()
# Every database the tests open through a database service, the suite's own (db.py; DESIGN.md, step 38), as every
# process of a home goes through its home's.
from . import db as _db  # noqa: E402

_db.start()
# Every read of the home's index (lighthouse/agents/knowledge/agents/home_index.py) checked against the SQL read of the
# same agents, in the suite and every process it starts: the two differing fails the read.
os.environ.setdefault("LIGHTHOUSE_HOME_INDEX_CHECK", "1")
# Each module's files left open counted as its tests end, a module leaving too many failing (files.py): a run in one
# process holds what every module leaves.
from . import files  # noqa: E402,F401
