"""`lighthouse`, the platform's command (DESIGN.md, "As built (Lighthouse's own home)"): the console script, pyproject.toml's
`lighthouse`. Each command is on one home, Lighthouse's -- LIGHTHOUSE_HOME, else ~/.lighthouse, or `--home DIR` given before the
command (or among start's, stop's, restart's, status's and home's own options) -- and ag's in it, its ag/.

    lighthouse [start] [browser | desktop] [--port N] [--no-open] [--home DIR] ...
                        the platform: the home's supervisor started (lighthouse/core/supervisor/), unless it runs, and through
                        it the agent service and the web server (the TypeScript platform, lighthouse/platform/, on Node
                        22.13 or newer: the options it takes, passed on), each started again if it dies; once the
                        platform answers (lighthouse/cli/supervised.py), shown in this machine's browser (browser, the
                        default) or in the desktop app (desktop: frontend/desktop, Electron fetched and the app built
                        first where they are not; lighthouse/cli/desktop.py) -- --no-open: shown nowhere
    lighthouse stop [--all]
                        the platform stopped; its agents go on running in the supervisor -- with --all, everything
                        stopped: the web server, the agent service, the context service, the hook servers, every agent
                        (on an instance, its server left running: lighthouse server stop)
    lighthouse restart [--host H] [--port N] [--open] [--log] [--db-watch] [--machines] [--agents] [--context] [--hooks]
                    [--web]
                        started again on the code now on disk, the rest left running, in this order (core/restarts.py's
                        ORDER): the log service (--log: writes wait for it, a model call meanwhile goes out unmanaged),
                        the database service's watch (--db-watch: nothing waits for it),
                        the machines service (--machines: the links to the other machines reconnect, what runs there
                        going on), the agent service (--agents: its agents go on, taken back as it starts), the
                        context service (--context), the web server (the default, --web: its agents and their
                        terminals going on, the page and panels reconnecting on their ports), the hook servers
                        (--hooks: each waits for the replies streaming through it, then a model call under way is
                        cut -- the page not waiting with them); the log service started first wherever it does not
                        run
    lighthouse status      what runs: the supervisor and each of its processes, where the platform listens (exit 1:
                        no platform); on an instance (DESIGN.md, step 42), its server's too (server.py)
    lighthouse apps [list] | install <folder | git URL | name> | uninstall <name> [--data] | update <name> [--yes]
                        the apps: every one installed, those that couldn't load and those to install; installing,
                        uninstalling and updating one, each said and asked first (--yes: not) -- through the running
                        platform, as its Apps page does (`lighthouse apps`: a client of the Apps page's routes)
    lighthouse agents | ls | groups ...
                        the platform's client commands (`lighthouse agents`, `lighthouse ls`, `lighthouse groups`: each its --help) on this home
                        -- LIGHTHOUSE_HOME the home, LIGHTHOUSE_PLATFORM the platform's address -- so that they work from a terminal
                        outside an agent (`--as <agent>`: asking as that agent)
    lighthouse home        Lighthouse's home

What runs ag's commands is this Python's ag (`python -P -m lighthouse.cli`: its working directory not on its path, which
may be a checkout of another ag), Lighthouse's own (its ag/ package, installed with it)."""

import os
import subprocess
import sys
from typing import List, Optional, Tuple

USAGE = __doc__.split("\n\n")[1]
COMMANDS = ("start", "stop", "restart", "status", "apps", "actors", "ls", "tasks", "groups", "home")
APPS_OPS = ("list", "install", "uninstall", "update")


def main(argv: Optional[List[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    home, argv, wrong = _home_first(argv)
    if wrong:
        return _error(wrong)
    if argv[:1] in (["-h"], ["--help"], ["help"]):
        print(_help())
        return 0
    if not argv or argv[0].startswith("-"):
        command, rest = "start", argv                   # `lighthouse --no-open --port N`: start's options alone
    else:
        command, rest = argv[0], argv[1:]
    if command not in COMMANDS:
        return _error(f"no command {command!r}: one of {', '.join(COMMANDS)} (lighthouse --help)")
    given = ["--home", home] if home else []
    if command == "start":
        from . import supervised
        show, rest = _shown(rest)
        if supervised.foreground(rest):
            if show:
                return _error(f"start {show}: a server run in this process (a test's, --out, --routes) is shown "
                              "nowhere")
            return foreground(home, given, rest)
        home, rest, wrong = _home_among(rest, home)
        if wrong:
            return _error(wrong)
        if show == "desktop":
            from . import desktop
            problem = desktop.problem()
            if problem:
                return _error(problem)
        _point(home)
        from lighthouse.agents.service import where
        return supervised.start(where.home(), rest, show)
    if command == "restart":
        return restart(home, rest, given)
    if command in ("stop", "status", "home"):
        home, rest, wrong = _home_among(rest, home)
        if wrong:
            return _error(wrong)
        if rest[:1] in (["-h"], ["--help"]):
            print(_help(command))
            return 0
        everything = command == "stop" and "--all" in rest
        rest = [r for r in rest if not (command == "stop" and r == "--all")]
        if rest:
            return _error(f"{command}: takes no {' '.join(rest)!r} (lighthouse {command} --help)")
        _point(home)
        if command == "stop":
            return stop(everything)
        return {"status": status, "home": show_home}[command]()
    _point(home)
    if command == "apps":
        if not rest or rest[0] == "list":
            rest = ["list", "--all", *rest[1:]]
        elif rest[0] in ("-h", "--help"):
            print(_help("apps"))
            return 0
        elif rest[0] not in APPS_OPS:
            return _error(f"apps: no {rest[0]!r}: one of {', '.join(APPS_OPS)} (lighthouse apps --help)")
    return ag(command, rest)


# -- the platform

def platform() -> Tuple[Optional[dict], Optional[str]]:
    """The platform of this home that runs, as its address file names it ({url, pid, host, cwd}), and what is wrong
    instead (restart.py's `running`)."""
    from . import restart
    return restart.running()


def restart(home: Optional[str], rest: List[str], given: List[str]) -> int:
    """`lighthouse restart`: through the home's supervisor where one runs (supervised.py), else the platform this home's
    address file names, stopped and started again by a process of its own (restart.py) -- or, where nothing of the home
    runs (no platform, no agent service), the home started as `lighthouse start` starts it."""
    import argparse
    from . import supervised
    ap = argparse.ArgumentParser(prog="lighthouse restart", description="Start again on the code now on disk what is "
                                 "named (the web server by default), leaving the rest running.")
    ap.add_argument("--home")
    ap.add_argument("--host")
    ap.add_argument("--port", type=int)
    ap.add_argument("--open", action=argparse.BooleanOptionalAction, default=False)
    for name, what in (("web", "the web server, the platform (the default)"),
                       ("log", "the log service: writes wait for it, a model call meanwhile goes out unmanaged"),
                       ("db-watch", "the database service's watch: nothing waits for it"),
                       ("router", "the server's router (a split home's): requests between instances wait a moment"),
                       ("server-machines", "the server's machines service (a split home's, while it lists a Lighthouse "
                                           "instance on another machine): those links reconnect"),
                       ("machines", "the machines service: the links to the other machines reconnect"),
                       ("agents", "the agent service: its agents go on running, taken back as it starts"),
                       ("context", "the context service: its pool's front and workers"),
                       ("hooks", "the hook servers: a model call under way is cut")):
        ap.add_argument(f"--{name}", action="store_true", help=what)
    args = ap.parse_args(rest)
    _point(args.home or home)
    from lighthouse.agents.service import where
    from lighthouse.core.restarts import ORDER
    what = [n for n in ORDER if getattr(args, n.replace("-", "_"))] or ["web"]
    code = supervised.restart(where.home(), what, args.host, args.port, args.open)
    if code != -1:
        return code
    if what != ["web"]:
        return _error(f"no supervisor runs for {where.home()}: only the platform restarts (lighthouse start runs one)")
    from lighthouse.agents.service import files as agent_service
    from . import restart as unsupervised
    old, problem = unsupervised.running()
    if not old and not problem and not agent_service.running(where.home()):
        start = [*(["--host", args.host] if args.host else []), *(["--port", str(args.port)] if args.port else []),
                 "--open" if args.open else "--no-open"]
        return supervised.start(where.home(), start)
    return unsupervised.main(given + rest)


def foreground(home: Optional[str], given: List[str], rest: List[str]) -> int:
    """`lighthouse start` run in this process's place, not under a supervisor (supervised.py's `foreground`: a test's
    server, --out, --routes): the platform on Node, given the same options (its agents the agent service's, over its
    socket)."""
    from . import supervised
    named, _, wrong = _home_among(rest, home)
    if wrong:
        return _error(wrong)
    _point(named)
    problem = supervised.ts_problem("--no-build" not in rest)
    if problem:
        return _error(problem)
    return subprocess.call([*supervised.ts_command(), *given, *rest],
                           env={**os.environ, supervised.PYTHON_ENV: sys.executable})


def stop(everything: bool = False) -> int:
    from lighthouse.agents.service import files as agent_service, where
    from . import restart, supervised
    code = supervised.stop(where.home(), everything)
    if code != -1:
        return code
    if everything and agent_service.running(where.home()):
        pid = agent_service.stop(where.home())
        print(f"lighthouse: stopped the agent daemon (pid {pid}): its agents ended", file=sys.stderr)
    old, problem = platform()
    if problem:
        return _error(problem)
    if not old:
        print(f"lighthouse: no platform runs on {where.home()}", file=sys.stderr)
        return 0
    said = restart.stop(old["pid"])
    if said:
        return _error(said)
    daemon = agent_service.running(where.home())
    print(f"lighthouse: stopped the platform at {old['url']} (pid {old['pid']})"
          + (f"; its agents go on running in the home's agent daemon (pid {daemon})" if daemon else ""),
          file=sys.stderr)
    return 0


def status() -> int:
    """What runs on the home (supervised.py's `status`): the platform's address, the supervisor, every declared service
    (one not running "absent"), a pool's workers -- the groups each holds, its requests in flight -- the jobs running,
    the hook relays and context sources, the agents' terminals and headless processes, and what else it holds -- and,
    on an instance, its server's (server.py's `lines`)."""
    from lighthouse.agents.service import files as agent_service, where
    from . import supervised
    old, problem = platform()
    alone = agent_service.running(where.home())
    platform_said = f"{old['url']} (pid {old['pid']})" if old else problem or "not running"
    print(f"home:          {where.home()}")
    print(f"platform:      {platform_said}")
    held = supervised.status(where.home())
    if held is None:
        print("supervisor:    not running")
        print(f"agent daemon:  {'pid %d (outside a supervisor)' % alone if alone else 'not running'}")
        server_lines(where.home())
        return 0 if old else 1
    procs = held["processes"]
    print(f"supervisor:    pid {held['pid']}")
    shown = set()
    kind_of = {p["name"]: (p.get("labels") or {}).get("kind") for p in procs}
    words = {"agent_service": "agent service", "web": "web server", "context_server": "context service",
             "hook_server": "hook relay", "log_service": "log service", "context_source": "context source"}
    for r in held["services"]:
        shown.add(r.name)
        if r.process == "worker":
            what = f"  worker {r.worker}"
        elif r.process == "job":
            what = f"job {r.job or ''}".strip()
        else:
            what = words.get(kind_of.get(r.name) or "", r.name)
        line = f"  {what + ':':<16}{r.name}  " + (f"pid {r.pid}  {r.state}" if r.state != "absent" else "absent")
        line += f" (exit {r.code})" if r.state == "exited" else ""
        line += f"  restarted {r.restarts}x" if r.restarts else ""
        if r.process == "worker":
            line += f"  {r.in_flight} in flight" + (f", holds {', '.join(r.keys)}" if r.keys else "")
        print(line)
    kinds = {}
    for p in procs:
        kind = (p.get("labels") or {}).get("kind") or "other"
        kinds.setdefault(kind, []).append(p)
        if p["name"] in shown or kind in ("terminal", "headless"):
            continue
        what = words.get(kind, kind)
        print(f"  {what + ':':<16}{p['name']}  pid {p['pid']}  {p['state']}  (as before its declaration)"
              + (f" (exit {p['code']})" if p["state"] == "exited" else "")
              + (f"  restarted {p['restarts']}x" if p.get("restarts") else ""))
    agents = kinds.get("terminal", []) + kinds.get("headless", [])
    running = [p for p in agents if p["state"] == "running"]
    print(f"  {'agents:':<16}{len(running)} running ({len(kinds.get('terminal', []))} terminals, "
          f"{len(kinds.get('headless', []))} headless held)")
    for line in old_rule_lines(where.home()):
        print(line)
    server_lines(where.home())
    return 0 if old else 1


def server_lines(home: str) -> None:
    """(step 42) An instance's server, printed after the home's own (server.py's `lines`); nothing for a whole home."""
    from lighthouse.core import home as homes
    if homes.is_instance(home) and not homes.is_server(home):
        from . import server
        for line in server.lines(homes.data(home)):
            print(line)


#: (32.3a) each state of a run on the old rule, said
OLD_RULE_SAID = {"waiting": "started again with a run token once its turn is over (answered as it says meanwhile)",
                 "kept": "keeps the old rule until it ends", "failed": "not started again",
                 "starting": "started again with a run token, coming up in its terminal",
                 "asking": "started again with a run token",
                 "stored": "launched before its tools carried its run token: started again once its turn is over "
                           "(32.3c0)"}


def old_rule_lines(home: str) -> List[str]:
    """(DESIGN.md, "Step 32", 32.3a) The runs still on the old rule -- answered as they say with no run token -- and
    those that could not be started again with one, a line each, for the user to act on, as the home's agent service
    answers them (AgentAPI's `old_rule`); [] where there are none, or no agent service answers it (none runs, or one of
    before 10.19). Never starts one."""
    from lighthouse.agents.protocols import agent_api
    from lighthouse.core import home as homes
    from lighthouse.utils import rpc
    path = homes.agents_socket(home)
    if not os.path.exists(path):
        return []
    try:
        link = rpc.Client(path, interface=agent_api.INTERFACE, version=agent_api.VERSION, caller="platform",
                          timeout=5.0, connect_wait=0.5, reconnect=False, name="lighthouse-status")
    except rpc.Error:
        return []
    try:
        listed = list(link.call("old_rule", {}) or [])
    except rpc.Error:
        return []
    finally:
        link.close()
    if not listed:
        return []
    out = [f"  {'run tokens:':<16}{len(listed)} run(s) from before run tokens (32.3a):"]
    for r in listed:
        out.append(f"    {str(r['agent'])[:8]} ({r.get('group') or 'no group'}): "
                   f"{OLD_RULE_SAID.get(r['state'], r['state'])}" + (f" -- {r['why']}" if r.get("why") else ""))
    return out


def show_home() -> int:
    from lighthouse.agents.service import where
    print(f"{where.home()}\tLighthouse's home")
    return 0


# -- ag's own client commands, on this home

def ag(command: str, rest: List[str]) -> int:
    """`ag <command> <rest>` (this Python's ag), its LIGHTHOUSE_HOME this home's ag/ and its LIGHTHOUSE_PLATFORM the platform that runs
    on it -> its exit code. None running: said, and not run (but for its help)."""
    from lighthouse.agents.service import where
    env = dict(os.environ, LIGHTHOUSE_HOME=where.home())
    old, problem = platform()
    if old:
        env["LIGHTHOUSE_PLATFORM"] = old["url"]
    elif not {"-h", "--help"} & set(rest):
        return _error(problem or f"no platform runs on {where.home()}: start one (lighthouse start)")
    return subprocess.call([sys.executable, "-P", "-m", "lighthouse.cli", command, *rest], env=env)   # (-P: module doc)


# -- its arguments

def _home_first(argv: List[str]) -> Tuple[Optional[str], List[str], Optional[str]]:
    """`--home DIR` (or `--home=DIR`) before the command taken out -> (DIR or None, the rest, what is wrong)."""
    home = None
    while argv and (argv[0] == "--home" or argv[0].startswith("--home=")):
        if argv[0] == "--home":
            if len(argv) < 2:
                return None, argv, "--home: a folder"
            home, argv = argv[1], argv[2:]
        else:
            home, argv = argv[0].split("=", 1)[1], argv[1:]
    return home, argv, None


#: start's options that take a value (supervised.py's `_options`): the word after one is its value, not where to show.
_VALUED = ("--home", "--host", "--port", "--agents")


def _shown(rest: List[str]) -> Tuple[str, List[str]]:
    """start's `browser` or `desktop` (supervised.py's SHOWN), wherever it is among its options, taken out -> (it, or
    "": none, the rest)."""
    from .supervised import SHOWN
    i = 0
    while i < len(rest):
        if rest[i] in _VALUED:
            i += 2
            continue
        if rest[i] in SHOWN:
            return rest[i], rest[:i] + rest[i + 1:]
        i += 1
    return "", rest


def _home_among(rest: List[str], home: Optional[str]) -> Tuple[Optional[str], List[str], Optional[str]]:
    """`--home DIR` among a command's own options taken out -> (the home, the rest, what is wrong)."""
    out, i = [], 0
    while i < len(rest):
        if rest[i] == "--home":
            if i + 1 >= len(rest):
                return home, rest, "--home: a folder"
            home, i = rest[i + 1], i + 2
        elif rest[i].startswith("--home="):
            home, i = rest[i].split("=", 1)[1], i + 1
        else:
            out.append(rest[i])
            i += 1
    return home, out, None


def _point(home: Optional[str]) -> None:
    """This process's agent layer, and so the application's, at Lighthouse's home `home` (None: LIGHTHOUSE_HOME's, else
    ~/.lighthouse)."""
    if home:
        from lighthouse.agents.service import where
        where.point_at(home)


def _help(command: Optional[str] = None) -> str:
    if command is None:
        return ("usage: lighthouse [--home DIR] [COMMAND]\n\nThe platform: Lighthouse's server, its apps and its agents.\n\n"
                + USAGE)
    lines = USAGE.splitlines()
    at = next(i for i, line in enumerate(lines) if line.startswith(f"    lighthouse {command}") or
              line.startswith(f"    lighthouse [{command}]"))
    end = next((i for i in range(at + 1, len(lines)) if lines[i].startswith("    lighthouse ")), len(lines))
    return "\n".join(lines[at:end])


def _error(said: str) -> int:
    print(f"lighthouse: {said}", file=sys.stderr)
    return 1 if not said.startswith("no command") else 2


if __name__ == "__main__":
    sys.exit(main())
