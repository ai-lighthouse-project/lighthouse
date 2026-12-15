"""`lighthouse restart [--host H] [--port N] [--open]` (`main`): the home's platform stopped and started again, so that it
runs the code now on disk (after a pull). `ag stop` leaves the platform alone: it stops what ag's launchers started, the
hook servers, which start again only as ag next starts a harness -- until then the sessions that call through them have
their calls refused; a platform does not come back by itself either. Its agents run in the home's agent daemon
(galaxia/agents/service/process.py, the default) and go on running while it restarts; only what the platform itself runs
-- its apps' processes (the Terminal app's shells with them) -- closes with it.

Which platform: the one this home's address file names (core's home.py's `address_file`, written as each starts), and
only once its process runs and its page says it serves this home -- never a process only the file names, whose pid may
since be another program's. With none running, one is started.

The stop is the one Ctrl-C makes (SIGTERM), which closes every terminal the platform runs: its agents' harnesses, and
this command's own when it runs in one of them. So the stop and the start are done by a process of their own (`python
-m galaxia.cli.restart --worker ...`, in a session of its own, writing to LOG), which outlives that
terminal; the command waits for it and says what it did, if it is still there to say it.

The new platform -- the TypeScript one (supervised.py's `ts_command`), on Node -- listens where the old one did (--host
/ --port: elsewhere) and starts in its working directory, where new agents start. It reaches its agents through the
home's agent service, which it never starts itself: with none running (outside a supervisor), nothing is stopped or
started -- `lighthouse start` runs both (galaxia/cli/platform.py's `restart` sends a home where nothing runs there). Its environment is the caller's less what ties it to an agent (galaxia.agents.service.environment's
`without_agent`): an agent's shell is a usual place to run this from. It is started detached, its output added to LOG.
Its agents are listed as they were, each to open again; an open page or the desktop app reconnects by itself, but a page
keeps the script it loaded until it is reloaded."""

import argparse
import json
import os
import signal
import socket
import subprocess
import sys
import time
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlsplit

from galaxia.agents.service import files as agent_service, environment, where as homes
from galaxia.agents.service.where import point_at
from galaxia.core import home as core_home
from galaxia.utils.processes import running as process_runs

LOG = "restart.log"                                         # in Lighthouse's logs folder of the home
STOP_WAIT = 30.0            # seconds the old platform is given to close its terminals and end, before it is killed
KILL_WAIT = 5.0
START_WAIT = 120.0          # a checkout's platform builds its page first (build.mjs --ensure), as the app allows for
MARK = "restart:"


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="lighthouse restart",
                                 description="Stop the home's platform and start it again, on the code now on disk. "
                                             "Its agents run in the home's agent daemon and go on running; its apps "
                                             "stop and start again (a Terminal app's shells close, this one too, if it "
                                             "is one of them).")
    ap.add_argument("--home", help="Lighthouse's home (default: LIGHTHOUSE_HOME, or ~/.lighthouse -- ~/.galaxia "
                                        "where that is the folder of before)")
    ap.add_argument("--host", help="where the new one listens (default: where the old one did, else 127.0.0.1)")
    ap.add_argument("--port", type=int, help="its port (default: the old one's, else 4200)")
    ap.add_argument("--open", action=argparse.BooleanOptionalAction, default=False,
                    help="open the page once it is up (default: not: a page already open reconnects by itself)")
    args = ap.parse_args(argv)
    if args.home:
        point_at(args.home)
    old, problem = running()
    if problem:
        print(f"{MARK} {problem}", file=sys.stderr)
        return 1
    host, port, cwd = where(old, args.host, args.port)
    if not agent_service.running(homes.home()):
        print(f"{MARK} no agent service runs for {homes.home()}, which the platform reaches its agents through: "
              "`lighthouse start` runs both (under a supervisor)", file=sys.stderr)
        return 1
    if not old and serves(_url(host, port)):
        print(f"{MARK} a platform of this home answers at {_url(host, port)}, but "
              f"{address_file()} names no process for it: stop it yourself (Ctrl-C where it runs), then run this "
              "again", file=sys.stderr)
        return 1
    log = os.path.join(core_home.logs(homes.home()), LOG)
    os.makedirs(os.path.dirname(log), exist_ok=True)
    if old:
        daemon = agent_service.running(homes.home())
        kept = (f"its agents go on running in the home's agent daemon (pid {daemon}); its apps' shells close"
                if daemon else "the terminals it runs close")
        print(f"{MARK} stopping the platform at {old['url']} (pid {old['pid']}): {kept}, this one too "
              f"if it is one of them. Then starting it again; its log: {log}", file=sys.stderr)
    else:
        print(f"{MARK} no platform of {homes.home()} is running: starting one; its log: {log}",
              file=sys.stderr)
    since = os.path.getsize(log) if os.path.exists(log) else 0
    with open(log, "ab") as out:
        worker = subprocess.Popen(
            [sys.executable, "-m", "galaxia.cli.restart", "--worker", "--home", homes.home(), "--host", host,
             "--port", str(port), "--cwd", cwd, "--pid", str(old["pid"] if old else 0),
             "--open" if args.open else "--no-open"],
            env=environ(), cwd=cwd, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
            start_new_session=True)
    try:
        code = worker.wait()
    except KeyboardInterrupt:
        print(f"\n{MARK} it goes on without this command; its log: {log}", file=sys.stderr)
        return 130
    for line in _said(log, since):
        print(line, file=sys.stderr)
    if code == 0 and old:
        print(f"{MARK} reload the open page for its new script", file=sys.stderr)
    return code


def address_file() -> str:
    """Where the platform serving this home says it listens ({url, pid, host, cwd}: the platform writes it as it
    starts, core's home.py names it)."""
    return core_home.address_file(homes.home())


def serves(url: str, timeout: float = 10) -> bool:
    """Whether the server at `url` (ending in "/") is the platform of this home: its /api/home says so, as the desktop
    app tells its own (frontend/desktop/src/platform.ts)."""
    import urllib.request
    try:
        with urllib.request.urlopen(url + "api/home", timeout=timeout) as answer:
            return json.load(answer).get("home") == homes.home()
    except (OSError, ValueError, AttributeError):
        return False


def _url(host: str, port: int) -> str:
    """The page's address for a browser on this machine (a platform on every address is on localhost too)."""
    if host in ("", "0.0.0.0", "::"):
        host = "127.0.0.1"
    return f"http://[{host}]:{port}/" if ":" in host else f"http://{host}:{port}/"


def running() -> Tuple[Optional[dict], Optional[str]]:
    """The platform the home's address file names, when its process runs and its page serves this home: {url, pid,
    host, cwd} (host and cwd None from one older than them); else None. What is wrong instead, as the second: a
    platform of this home answering whose process is not the file's, which cannot be told apart to stop it."""
    try:
        with open(address_file(), encoding="utf-8") as fh:
            kept = json.load(fh)
        url, pid = kept["url"], int(kept["pid"])
    except (OSError, ValueError, KeyError, TypeError):
        return None, None
    answering = serves(url + "/")
    if answering and process_runs(pid):
        return {"url": url, "pid": pid, "host": kept.get("host"), "cwd": kept.get("cwd")}, None
    if answering:
        return None, (f"a platform of this home answers at {url}, but not the process {address_file()} names "
                      f"(pid {pid}, not running): stop it yourself, then run this again")
    return None, None                                  # stopped, or its pid reused by another program: left alone


def where(old: Optional[dict], host: Optional[str], port: Optional[int]) -> Tuple[str, int, str]:
    """Where the new platform listens and runs: the old one's address and working directory, but for what was asked;
    with no old one, 127.0.0.1:4200 and the caller's directory."""
    if not old:
        return host or "127.0.0.1", port or 4200, os.getcwd()
    parts = urlsplit(old["url"])
    cwd = old.get("cwd") or cwd_of(old["pid"])
    return (host or old.get("host") or parts.hostname or "127.0.0.1", port or parts.port or 4200,
            cwd if cwd and os.path.isdir(cwd) else os.getcwd())


def cwd_of(pid: int) -> Optional[str]:
    """A process's working directory, for a platform older than the address file's `cwd`: /proc's on Linux, lsof's on
    macOS; None where neither tells."""
    try:
        return os.readlink(f"/proc/{pid}/cwd")
    except OSError:
        pass
    try:
        out = subprocess.run(["lsof", "-a", "-p", str(pid), "-d", "cwd", "-Fn"], capture_output=True, text=True,
                             timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return next((line[1:] for line in out.splitlines() if line.startswith("n/")), None)


def environ() -> Dict[str, str]:
    """The new platform's environment: the caller's, less what ties it to an agent -- its harness's session variables
    and an API pointed at ag's hook server (the agent layer's `without_agent`, which also names the homes), and ag's
    GALAXIA_AGENT and GALAXIA_PLATFORM, which the platform gives each agent it runs."""
    return environment.without_agent()


def _said(log: str, since: int) -> List[str]:
    """The worker's lines in the log from `since` on (the new platform's own lines are the log's to keep)."""
    try:
        with open(log, "rb") as fh:
            fh.seek(since)
            text = fh.read().decode("utf-8", "replace")
    except OSError:
        return []
    return [line for line in text.splitlines() if line.startswith(MARK)]


# -- the worker: the stop and the start, in a session of its own


def work(argv: List[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m galaxia.cli.restart --worker")
    ap.add_argument("--home", required=True)
    ap.add_argument("--host", required=True)
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--cwd", required=True)
    ap.add_argument("--pid", type=int, default=0)
    ap.add_argument("--open", action=argparse.BooleanOptionalAction, default=False)
    args = ap.parse_args(argv)
    point_at(args.home)
    if args.pid:
        said = stop(args.pid)
        if said:
            say(said)
            if not _ended(args.pid, 0):
                return 1
    if not free(args.host, args.port, KILL_WAIT):
        say(f"{args.host}:{args.port} is still taken: not started")
        return 1
    from . import supervised
    problem = supervised.ts_problem()
    if problem:
        say(f"not started: {problem}")
        return 1
    proc = subprocess.Popen([*supervised.ts_command(), "--home", args.home, "--host", args.host, "--port", str(args.port),
                             "--open" if args.open else "--no-open"],
                            cwd=args.cwd, stdin=subprocess.DEVNULL, stdout=sys.stdout, stderr=sys.stderr,
                            env={**os.environ, supervised.PYTHON_ENV: sys.executable}, start_new_session=True)
    url = _url(args.host, args.port)
    until = time.time() + START_WAIT
    while time.time() < until:
        code = proc.poll()
        if code is not None:
            say(f"the new platform stopped (exit {code}) before it answered: its lines above say why")
            return 1
        if serves(url):
            say(f"started again: {url} (pid {proc.pid}, in {args.cwd})" if args.pid else
                f"started: {url} (pid {proc.pid}, in {args.cwd})")
            return 0
        time.sleep(0.25)
    say(f"the new platform (pid {proc.pid}) did not answer at {url} in {START_WAIT:g} s: it is left running")
    return 1


def stop(pid: int) -> Optional[str]:
    """The platform `pid` stopped as Ctrl-C stops it (SIGTERM), killed if it has not ended in STOP_WAIT: what went
    otherwise than planned, None when it ended as asked."""
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return None
    except PermissionError as exc:
        return f"cannot stop pid {pid}: {exc}"
    if _ended(pid, STOP_WAIT):
        return None
    try:
        os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        return None
    if _ended(pid, KILL_WAIT):
        return f"pid {pid} had not ended {STOP_WAIT:g} s after it was asked to: it was killed"
    return f"pid {pid} did not end, even killed: not started again"


def _ended(pid: int, wait: float) -> bool:
    """Whether `pid` ended within `wait`: gone, or a zombie its parent has yet to collect (which signals still reach)."""
    until = time.time() + wait
    while process_runs(pid) and not _zombie(pid):
        if time.time() >= until:
            return False
        time.sleep(0.2)
    return True


def _zombie(pid: int) -> bool:
    try:
        state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True,
                               timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return False
    return state.startswith("Z")


def free(host: str, port: int, wait: float) -> bool:
    """Whether nothing listens on host:port, waiting up to `wait` for it to be let go."""
    target = "127.0.0.1" if host in ("", "0.0.0.0") else "::1" if host == "::" else host
    until = time.time() + wait
    while True:
        try:
            with socket.create_connection((target, port), timeout=1):
                pass
        except OSError:
            return True
        if time.time() >= until:
            return False
        time.sleep(0.1)


def say(what: str) -> None:
    print(f"{MARK} {what}", flush=True)


if __name__ == "__main__":                                  # the worker alone: the command is `lighthouse restart`
    if sys.argv[1:2] != ["--worker"]:
        print("this is `lighthouse restart`'s worker: run `lighthouse restart` (its --help)", file=sys.stderr)
        sys.exit(2)
    sys.exit(work(sys.argv[2:]))
