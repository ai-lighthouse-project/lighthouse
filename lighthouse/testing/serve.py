"""`python -m lighthouse.testing.serve --app <folder> [--app <folder> ...] --port N`: the browser tests' home --
group `demo` with a Claude Code actor and a Codex actor (home.py, at its fixed clock) -- built in a temporary folder,
and a platform on it at port N, with those app folders installed and no other, until stopped; the folder removed then.
Lighthouse's index of apps is read as none (LIGHTHOUSE_APPS_INDEX empty, unless set already): the home's first run installs
nothing, and nothing reaches the apps' repositories. Its clock is an hour after the sessions (home.NOW),
as the tests hold the page's, so every run draws the same page. What a Playwright config's webServer starts:

    webServer: { command: `${python} -m lighthouse.testing.serve --app . --port ${PORT}`,
                 url: `http://127.0.0.1:${PORT}/api/home`,
                 gracefulShutdown: { signal: "SIGTERM", timeout: 60_000 } }   // (stopped, not killed: it ends its
                                                                              // platform and removes its home)

The platform is the server under test -- Lighthouse's, the TypeScript one (platform.py's `server_command`;
LIGHTHOUSE_TEST_SERVER names another) -- in a process of its own, its clock held (--clock-behind), run as `lighthouse start`
runs it: by the home's supervisor (lighthouse/core/supervisor/), started here and ended with this process -- its standard
input this process's pipe, and the web server's end ending everything (`ends_all`) -- which runs the agent service on
the same clock (`python -m lighthouse.agents.service --clock-behind`), its agents' terminals held there, and the web
server. Its apps' processes keep that clock too (LIGHTHOUSE_CLOCK_BEHIND in their environment: lighthouse_app's
held_clock). `--home DIR`: build it there instead (kept after); `--empty`: a home
as a first run finds it, no group and no model set; `--as-is` (with `--home`): that home served as it is -- not
built, on the computer's clock, its streams live -- as the desktop app's tests serve the homes they make; `--split`
(or LIGHTHOUSE_TESTS_SPLIT=1: home.py's SPLIT_ENV): the home built, or made empty, split (DESIGN.md, step 42) -- its data
in its server's folder beside it, <home>-server, removed with it (kept with a --home).

LIGHTHOUSE_SERVE_SAY_LOGS=1 (Lighthouse's own browser tests set it; off by default): as it ends a home of its own, the end of
each of that home's logs -- its services', its apps' backends' -- said on its output first, where the test's runner
keeps it (a Playwright worker's platform-w<N>.log, which the test selection shows for a worker with a failure).

LIGHTHOUSE_SERVE_TEST_CONTROL=1 (Lighthouse's own browser tests set it: frontend/compositor/e2e/platforms.ts; off by default):
the platform started with --test-control, its control routes (/_test/...: README.md, "The control routes") answered --
the e2e helpers' /_test/attach, an agent put with an app as the app puts its own (DESIGN.md step 44). Never for a home
of anyone's: the platform answers them on a test home alone (GX_TESTING=1).

`--port 0`: any free port, and `--ready-file FILE`: the platform's address (http://127.0.0.1:<port>) written there once
its page answers -- what a Playwright worker's own platform is started with (frontend/compositor/e2e/platforms.ts: one
platform per worker, each on a home and ports of its own); `--watch-stdin`: stopped, as Ctrl-C stops it, once this
process's standard input closes (the worker that started it gone, however it went)."""

import argparse
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from typing import Callable, Optional, Sequence, Tuple

from lighthouse_app.app import CLOCK_ENV

from . import home as homes
from .apps import installed
from .platform import INDEX_ENV, STUB_ENV, kill_supervised, supervised

STOP_WAIT = 45.0                # seconds the platform has to stop, its apps with it, before it is killed with all its
                                # supervisor runs: longer than the supervisor's own wait before it kills the platform
                                # (platform.py's SUPERVISOR_WAIT says why)
START_WAIT = 120.0              # and to listen (a loaded machine's start, a checkout's page built first)


def _interrupt(signum, frame):
    raise KeyboardInterrupt


def _stdin_watched() -> None:
    """This process stopped as a SIGTERM stops it once its standard input closes (--watch-stdin). Read from its file
    descriptor, not sys.stdin's buffer: a daemon thread blocked in the buffer's read holds its lock, and the
    interpreter, ending while it does, aborts (SIGABRT, "could not acquire lock for <stdin> at interpreter shutdown":
    app-drawn:113's platform, 38.2)."""
    def watch() -> None:
        try:
            while os.read(0, 4096):
                pass
        except (OSError, ValueError):
            pass
        os.kill(os.getpid(), signal.SIGTERM)
    threading.Thread(target=watch, name="stdin-watch", daemon=True).start()


def _address(file: str, ended: Callable[[], Optional[str]], wait: float = START_WAIT) -> str:
    """The address the platform wrote to `file` once it listened (its --ready-file), waited for -- unless `ended()`
    says why it never will (its end, said)."""
    end = time.time() + wait
    while time.time() < end:
        try:
            with open(file, encoding="utf-8") as fh:
                said = fh.read().strip()
            if said:
                return said.rstrip("/")
        except OSError:
            pass
        why = ended()
        if why:
            raise SystemExit(f"serve: {why}")
        time.sleep(0.05)
    raise SystemExit(f"serve: the platform did not listen in {wait:g} s")


#: Lines of each of its home's logs said as it stops, before the home goes -- if asked (SAY_LOGS_ENV: module doc).
LOG_LINES = 200
SAY_LOGS_ENV = "LIGHTHOUSE_SERVE_SAY_LOGS"
#: The platform started with its control routes -- if asked (TEST_CONTROL_ENV: module doc).
TEST_CONTROL_ENV = "LIGHTHOUSE_SERVE_TEST_CONTROL"


def _said(home: str) -> None:
    """The end of each log of `home` -- its services' (logs/*.log: the platform's, the agent, log and context services',
    the supervisor's) and its apps' backends' (apps/<name>/log) -- said on this process's output, where a browser
    test's worker keeps it (its platform-w<N>.log, which the selection's summary shows for a worker with a failure),
    since the home, a temporary one, goes now."""
    found = []
    for folder, pick in ((os.path.join(home, "logs"), lambda n: n.endswith(".log")),
                         (os.path.join(home, "apps"), None)):
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            continue
        for name in names:
            if pick is None:                        # (an app's folder: its backend's log in it)
                found.append((f"apps/{name}/log", os.path.join(folder, name, "log")))
            elif pick(name):
                found.append((f"logs/{name}", os.path.join(folder, name)))
    for label, path in found:
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                tail = fh.read().splitlines()[-LOG_LINES:]
        except OSError:
            continue
        if tail:
            print(f"-- serve: its home's {label}, its last {len(tail)} lines:", *tail, sep="\n", flush=True)


def _ready(file: Optional[str], url: str) -> None:
    """`url` written to `file` (--ready-file), whole or not at all."""
    if file:
        with open(file + ".tmp", "w", encoding="utf-8") as fh:
            fh.write(url + "\n")
        os.replace(file + ".tmp", file)


def serve(port: int, apps: Sequence[str] = (), home: Optional[str] = None,
          before: Optional[Callable[[], None]] = None, empty: bool = False, as_is: bool = False,
          ready_file: Optional[str] = None, watch_stdin: bool = False, split: Optional[bool] = None) -> None:
    """The home (module doc) and the platform on it at `port` (0: any free one), until stopped -- Ctrl-C, SIGTERM or
    SIGHUP, or the platform's own end. `before`: run once the home is built, before the platform starts (what a caller
    fakes: an app's outside service, in the environment the platform is started with). `empty`: a home as a first run
    finds it -- no group, no actor, no config.toml (no model set) -- in place of the test home. `as_is`: `home` served
    as it is, on the computer's clock. `ready_file`: the platform's address written there once its page answers;
    `watch_stdin`: stopped once this process's standard input closes. `split`: the home split (module doc; None: as
    SPLIT_ENV says)."""
    split = homes.split_by_default() if split is None else split
    for name in ("ANTHROPIC_BASE_URL", "LIGHTHOUSE_AGENT", "LIGHTHOUSE_PLATFORM"):     # never the session's own it was started in
        os.environ.pop(name, None)
    os.environ.setdefault(STUB_ENV, "1")                         # its agents the stub: no real harness, no real session
    os.environ[homes.TESTING_ENV] = "1"                          # under tests (core/home.py's UNDER TESTS)
    tmp = tempfile.mkdtemp(prefix="lighthouse-test-home-")
    os.environ["LIGHTHOUSE_APPS_PATH"] = os.pathsep.join(
        p for p in (installed(apps, os.path.join(tmp, "apps")), os.environ.get("LIGHTHOUSE_APPS_PATH", "")) if p)
    os.environ.setdefault(INDEX_ENV, "")                         # no index: the first run installs nothing
    supervisor = None
    where = home or os.path.join(tmp, "home")
    stopping = {}
    for name in ("SIGTERM", "SIGHUP"):                           # stopped as Ctrl-C stops it: the platform with it
        sig = getattr(signal, name, None)
        if sig is not None:
            stopping[sig] = signal.signal(sig, _interrupt)
    if watch_stdin:
        _stdin_watched()
    address = os.path.join(tmp, "address")                      # where the platform writes its address as it listens
    try:
        if as_is:
            if not home or not os.path.isdir(home):
                raise SystemExit(f"serve: --as-is serves a home that is there already: {home!r}")
        elif empty:
            os.makedirs(where, exist_ok=True)
            if split:
                homes.make_split(where)
            os.environ.pop("LIGHTHOUSE_LLM_MODEL", None)                 # (no model set: nor for this platform)
        else:
            homes.build(where, split=split)
        os.environ["LIGHTHOUSE_HOME"] = where              # the platform's home, and ag's in it: the test's alone
        if before is not None:
            before()
        shift = 0.0 if as_is else time.time() - homes.NOW   # the platform's clock starts at NOW, as the page's is
        if shift:                                           # held, and its apps' processes' (lighthouse_app's held_clock)
            os.environ[CLOCK_ENV] = repr(shift)
        supervisor, url = _supervised(where, port, shift, address)      # as `lighthouse start` runs it
        _ready(ready_file, url)
        supervisor.wait()
    except KeyboardInterrupt:
        pass
    finally:
        if supervisor is not None and supervisor.poll() is None:
            try:
                supervisor.stdin.close()               # it ends everything it runs, then itself
                supervisor.wait(STOP_WAIT)
            except (OSError, subprocess.TimeoutExpired):
                kill_supervised(supervisor.pid, where)  # (and all it runs: each a session of its own)
                supervisor.wait()
        for sig, was in stopping.items():
            signal.signal(sig, was)
        if not home and os.environ.get(SAY_LOGS_ENV) == "1":    # (a home of its own, removed now: what its services
            _said(where)                                        # said first -- asked for: module doc)
        shutil.rmtree(tmp, ignore_errors=True)


def _supervised(where: str, port: int, shift: float, address: str) -> Tuple[subprocess.Popen, str]:
    """The home's supervisor, started here and ended with this process (its standard input this one's pipe), running
    the log service, the agent service and the web server on the test's clock as `lighthouse start` has them run
    (platform.py's `supervised`), the web server's end ending everything -> the supervisor's process and the page's
    address, once the page answers there (the web server writes it to `address` as it listens)."""
    from lighthouse.cli import supervised as declared
    from lighthouse.core.clients import supervisor as sv
    held = [*(["--clock-behind", repr(shift)] if shift else []), "--ready-file", address,
            *(["--test-control"] if os.environ.get(TEST_CONTROL_ENV) == "1" else [])]
    supervisor, web = supervised(where, port, held, live_updates=True, clock_behind=shift or None)
    client = sv.connect(where)
    try:
        def ended() -> Optional[str]:
            p = declared._listed(client, declared.WEB)
            if p is not None and p["state"] == "exited":
                return (f"the platform ended (exit {p['code']}) before it listened; its log, {web['log']}:\n"
                        f"{declared._log_tail(web['log'])}")
            return None
        url = _address(address, ended)
        if not declared._answers(client, url + "/", web):
            raise SystemExit(f"serve: the platform did not answer at {url}/")
    finally:
        client.close()
    return supervisor, url


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m lighthouse.testing.serve", description=__doc__.split("\n\n")[0])
    ap.add_argument("--app", action="append", default=[], metavar="FOLDER", help="an app's folder, installed")
    ap.add_argument("--port", type=int, help="the platform's port (0: any free one)")
    ap.add_argument("--home", help="build the home here (a folder that does not exist yet), kept after")
    ap.add_argument("--empty", action="store_true", help="a home as a first run finds it: no group, no model set")
    ap.add_argument("--as-is", action="store_true", help="the --home given served as it is: not built, on the "
                    "computer's clock (the desktop app's tests')")
    ap.add_argument("--ready-file", metavar="FILE", help="the platform's address written there once its page answers")
    ap.add_argument("--watch-stdin", action="store_true", help="stopped once this process's standard input closes")
    ap.add_argument("--split", action="store_true", default=None, help="the home split: its data in its server's "
                    "folder beside it, <home>-server (step 42; LIGHTHOUSE_TESTS_SPLIT=1 the same)")
    a = ap.parse_args(argv)
    if a.port is None:
        ap.error("--port N")
    if a.as_is and not a.home:
        ap.error("--as-is serves the --home given")
    serve(a.port, [os.path.abspath(p) for p in a.app], os.path.abspath(a.home) if a.home else None, empty=a.empty,
          as_is=a.as_is, ready_file=os.path.abspath(a.ready_file) if a.ready_file else None, watch_stdin=a.watch_stdin,
          split=a.split)
    return 0


if __name__ == "__main__":
    sys.exit(main())
