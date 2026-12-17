"""`lighthouse start`, `stop`, `restart` and `status` on a home the supervisor runs (DESIGN.md, "Steps 16-21", 3.3; "Step
22", "How it runs"): the supervisor (lighthouse/core/supervisor/), started once for the home, runs its processes, each
declared by its layer as core/services runs it (`declared`) and started again if it dies -- core's log service (`log`,
the home's one writer of events, lighthouse/core/log/service.py), core's machines service (`machines`, a link kept up to
each machine listed: lighthouse/core/machines/service.py), the agent layer's agent service (`agents`, which holds
the agents' terminals there and ensures the hook relays and context sources as they are wanted) and context service
(`context`, a pool's front and its workers), and the application's platform (`web`, the web server: the TypeScript
platform, lighthouse/platform/, on Node).

    declared(home, ...)  the home's services, as each layer declares them: log; machines; agents and context, each
                         needing log; web, needing agents -- by its role (A HOME SPLIT below): a server's folder, the
                         first two (`server_declared`: log, db-watch); an instance, the other four; a whole home, all
    start(home, args, show)
                         the supervisor started if none runs, then the declared services in the order of their `needs`
                         (core/services' `start_all`: each unless it runs, one of before replaced); returns once the
                         platform answers (its URL said), shown where `show` says: "browser" (the default: this
                         machine's browser opened on it), "desktop" (the desktop app, desktop.py), or -- --no-open --
                         nowhere
    stop(home, all)      the web server stopped -- its agents go on running in the supervisor -- or, with `all`,
                         everything: every agent ends
    restart(home, ...)   what is named started again on the code now on disk, from its declaration, the rest left
                         running: the log service, the agent service (its agents go on, taken back as it starts), the
                         context service (its pool's front and workers), the hook relays, the web server (the default;
                         `lighthouse restart`, as update-platform.sh does) -- the log service ensured first wherever it
                         does not run, or runs as before its declaration (an update from before it)
    status(home)         what runs: every declared service, a pool's workers (the keys each holds, its requests in
                         flight), the jobs, the hook relays and context sources, and the rest the supervisor holds

A HOME SPLIT (DESIGN.md, step 42; core/home.py's A HOME SPLIT): a server's folder (role.json) runs the log service and
db-watch alone (`server_declared`), by a supervisor of its own (server.py: `lighthouse server`); the instance beside it
(data.json naming that folder) runs the rest -- machines, agents, context, web -- what needs the log service waiting
for the server's at its socket (core/services' `start_all`, its `outside`). On an instance, `start` starts its server
first, `stop` (--all too) leaves it running, `restart` of the log service or db-watch is the server's supervisor's
(core/restarts.py's ON_SERVER), and `status` shows the server too. A home with no data.json is whole: all six, as
before. (Step 43) The server runs its router too; (step 45, R1) and its own machines service, `server-machines`
(lighthouse/core/machines/service.py's `server_declared`), while its machines.json lists a Lighthouse instance on another
machine -- that link carries the server's sockets to it -- and not otherwise: restarted by `restart --server-machines`,
on an instance by its server's supervisor (ON_SERVER), never confused with the instance's own `machines`.

The web service is the TypeScript platform (DESIGN.md, "Step 15"; the Python server it replaced, kept a release
after the switch behind `--platform python`, is gone since step 15.12a): its bundle, lighthouse/platform/dist/platform.mjs,
run on Node 22.13 or newer (`ts_problem`: in a checkout, built first where it is missing).

Where `lighthouse start` is asked what a test's server is (--port 0, --ready-file, --watch-stdin, --test-control) or a
one-off (--out, --routes), it runs the platform in its own process (the command's `foreground`), no supervisor."""

import os
import sys
import time
import webbrowser
from typing import Any, Dict, List, Optional, Tuple

START_WAIT = 120.0          # how long the web server has to answer (a checkout's builds its page first)
AGENTS_WAIT = 60.0          # how long the agent service has to answer again after a restart
STOP_WAIT = 60.0            # how long a stop of everything is waited for
FOREGROUND = ("--out", "--routes", "--ready-file", "--watch-stdin", "--test-control")
STOPS_WITH_PLATFORM = "LIGHTHOUSE_DAEMON_STOPS_WITH_PLATFORM"     # a test's: everything ends with its platform
WEB = "web"
#: The platform (DESIGN.md, "Step 15"): its bundle (lighthouse/platform's build: build.mjs), run on Node -- the web
#: service's `command` (`ts_command`), and the harness's server under test (lighthouse/testing).
TS_PLATFORM = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "platform", "dist",
                           "platform.mjs")
#: The oldest Node the TypeScript platform runs on: node:sqlite with no flag (DESIGN.md, "Step 15", choice 11).
NODE_LEAST = (22, 13)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


#: Lighthouse's Python, named to the platform (the web service's environment): what it runs Python with -- a Python app's
#: environment made (the Python SDK's command, `python -m lighthouse_app.environment`), an app's backend on Lighthouse's
#: Python.
PYTHON_ENV = "LIGHTHOUSE_PLATFORM_PYTHON"


def ts_command(node: str = "") -> List[str]:
    """The platform's command, before the flags the web service gives it (`web`'s `command`): `node` (none given: this
    machine's on PATH) running the bundle."""
    import shutil
    node = node or shutil.which("node") or "node"
    return [node, "--disable-warning=ExperimentalWarning", TS_PLATFORM]     # (node:sqlite is, in Node 22)


def node_version(node: str) -> Optional[Tuple[int, ...]]:
    """`node --version` as numbers, or None: no such program."""
    import re
    import subprocess
    try:
        said = subprocess.run([node, "--version"], capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    found = re.match(r"v(\d+)\.(\d+)\.(\d+)", said.strip())
    return tuple(int(x) for x in found.groups()) if found else None


def ts_problem(build: bool = True) -> Optional[str]:
    """What keeps the platform from starting here, or None: no Node, one older than NODE_LEAST, or its bundle not
    built -- built first in a checkout (`node build.mjs --ensure`, as the platform builds the page as it starts) where
    `build`."""
    import shutil
    import subprocess
    node = shutil.which("node")
    least = ".".join(map(str, NODE_LEAST))
    if not node:
        return f"the TypeScript platform runs on Node {least} or newer: no `node` on PATH (install Node 22 LTS)"
    version = node_version(node)
    if version is None or version[:2] < NODE_LEAST:
        found = ".".join(map(str, version)) if version else "an unknown version"
        return f"the TypeScript platform runs on Node {least} or newer: {node} is {found} (install Node 22 LTS)"
    if not os.path.exists(TS_PLATFORM) and build and os.path.exists(os.path.join(ROOT, "build.mjs")):
        say("building the TypeScript platform (node build.mjs --ensure)")
        subprocess.run([node, os.path.join(ROOT, "build.mjs"), "--ensure"], cwd=ROOT, stdout=subprocess.DEVNULL)
    if not os.path.exists(TS_PLATFORM):
        return f"the TypeScript platform is not built: {TS_PLATFORM} (in a checkout: node build.mjs)"
    return None


def say(text: str) -> None:
    print(f"lighthouse: {text}", file=sys.stderr, flush=True)


def foreground(rest: List[str]) -> bool:
    """Whether `lighthouse start <rest>` runs the platform in its own process (module doc), not under the supervisor."""
    for i, arg in enumerate(rest):
        name, _, value = arg.partition("=")
        if name in FOREGROUND or name in ("-h", "--help"):
            return True
        if name == "--port" and (value or (rest[i + 1] if i + 1 < len(rest) else "")) == "0":
            return True
    return False


#: Where `lighthouse start` shows the platform once it answers (`start`'s `show`): the first is the default.
SHOWN = ("browser", "desktop")


def _options(rest: List[str]) -> Tuple[str, int, Optional[bool], List[str]]:
    """(host, port, --open or --no-open -- None: neither --, the rest passed on to the web server) of `lighthouse start`'s
    options (--agents, the web service's own -- `supervised` -- taken out)."""
    host, port, opened, passed, i = "127.0.0.1", 4200, None, [], 0
    while i < len(rest):
        name, eq, value = rest[i].partition("=")
        if name in ("--host", "--port", "--agents", "--home"):
            if not eq:
                i += 1
                value = rest[i] if i < len(rest) else ""
            if name == "--host":
                host = value
            elif name == "--port":
                port = int(value)
        elif name == "--open":
            opened = True
        elif name == "--no-open":
            opened = False
        else:
            passed.append(rest[i])
        i += 1
    return host, port, opened, passed


def where_shown(show: str, opened: Optional[bool]) -> str:
    """Where `lighthouse start` shows the platform: `show`, one of SHOWN named -- else as --open (True) or --no-open (False)
    said, "" for nowhere; neither said: SHOWN's first. ValueError: one named and --open or --no-open too."""
    if show and opened is not None:
        where = {"browser": "your browser", "desktop": "the desktop app"}.get(show, show)
        raise ValueError(f"lighthouse start {show} shows the platform in {where}: --open and --no-open are for "
                         "`lighthouse start` alone (--no-open: shown nowhere)")
    if show:
        return show
    return "" if opened is False else SHOWN[0]


def _url(host: str, port: int) -> str:
    if host in ("", "0.0.0.0", "::"):
        host = "127.0.0.1"
    return f"http://[{host}]:{port}/" if ":" in host else f"http://{host}:{port}/"


def _env(home: str) -> Dict[str, str]:
    """What the services run in: this command's environment less what ties it to an agent (or to another supervisor),
    the home named (core/services' `environment` puts this Lighthouse first on PYTHONPATH)."""
    from lighthouse.agents.service import environment
    from lighthouse.core.clients import supervisor as sv
    env = sv.without_own(environment.without_agent())
    env["LIGHTHOUSE_HOME"] = home
    return env


# -------------------------------------------------------------------------------------------- the declared services


def web(home: str, host: str, port: int, passed: List[str], cwd: str, env: Optional[Dict[str, str]] = None,
        command: Optional[List[str]] = None) -> Any:
    """The platform, the application layer's one service: the TypeScript platform (`ts_command`) serving the home at
    `host`:`port`, its agents the supervisor's agent service's (--agents supervised), told Lighthouse's Python
    (PYTHON_ENV); asked for nothing by `ensure` (an HTTP server: `_answers` looks that it is this home's), its end
    ending everything where the environment says so (a test's). `command`: another program in its place, given the
    same flags (a server under test: the harness's LIGHTHOUSE_TEST_SERVER)."""
    from lighthouse.core.services import Service
    ends = (env if env is not None else os.environ).get(STOPS_WITH_PLATFORM, "") not in ("", "0")
    # (`client`: the platform runs its apps' backends as processes of its own under the supervisor, given its token:
    # DESIGN.md, "Step 23", 6; `connect`, it may reach a port of another machine through that machine's supervisor --
    # machines.port's forwards.)
    return Service(WEB, "", "", needs=("agents",), restart="never" if ends else "always", client=True,
                   stop_wait=30.0, log="platform.log",
                   labels={"kind": "web", "url": _url(host, port), "host": host, "port": port, "passed": passed,
                           "cwd": cwd},
                   argv=("--home", home, "--host", host, "--port", str(port), "--no-open", "--agents", "supervised",
                         *passed),
                   cwd=cwd, answers="none", more={"ends_all": ends, "connect": True},
                   command=tuple(command or ts_command()), env={PYTHON_ENV: sys.executable})


def server_declared() -> List[Any]:
    """What a split home's server runs (A HOME SPLIT, module doc): the log service -- the database service in its
    process -- and db-watch; a whole home's first two. An instance's need of the log service is waited for at the
    server's socket (each declared `data`: core/services' `service_socket`)."""
    from lighthouse.core.db import watch
    from lighthouse.core.log import service as log
    return [log.declared(), watch.declared(log.NAME)]


def router_declared() -> Any:
    """(step 43) The server's router: a split home's server runs it beside `server_declared`'s; a whole home -- its own
    server's only instance -- needs none."""
    from lighthouse.core.router import server as router
    return router.declared()


def declared(home: str, live_updates: bool = True, host: str = "127.0.0.1", port: int = 4200,
             passed: Optional[List[str]] = None, cwd: str = "", env: Optional[Dict[str, str]] = None) -> List[Any]:
    """The home's services, as each layer declares them (module doc), in the order `lighthouse start` takes them -- by
    its role: a server's folder, `server_declared`'s alone; an instance, the rest; a whole home, all six."""
    from lighthouse.agents.service import process as agents
    from lighthouse.agents.context import service as context
    from lighthouse.core import home as homes
    from lighthouse.core.machines import service as machines
    if homes.is_server(home):
        from lighthouse.core.machines import store
        return [*server_declared(), router_declared(),     # (step 45: its machines service, for its remote instances)
                *([machines.server_declared()] if store.instances(home) else [])]
    own = [machines.declared(), agents.declared(live_updates), context.declared(home=home),
           web(home, host, port, list(passed or []), cwd or os.getcwd(), env)]
    if homes.copied(home):                          # (step 45, R3: on another machine than its server's -- its "log"
        from lighthouse.core.db import copy
        from . import server
        return own if server.moved_source(homes.data(home)) else [copy.declared(), *own]
    return own if homes.is_instance(home) else [*server_declared(), *own]


def outside(home: str) -> List[Any]:
    """What the home's services may need of another supervisor's: an instance's, its server's (`server_declared`);
    a whole home's, nothing."""
    from lighthouse.core import home as homes
    from . import server
    if homes.copied(home) and server.moved_source(homes.data(home)):
        from lighthouse.core.db import copy
        return [copy.declared()]
    return server_declared() if homes.split_here(home) and not homes.is_server(home) else []


def _declared_named(home: str, name: str) -> Any:
    return next(s for s in declared(home) if s.name == name)


# -- what a test's harness starts as `lighthouse start` would (lighthouse/testing/serve.py)


def agents_spec(home: str, env: Dict[str, str], cwd: str, live_updates: bool = True) -> dict:
    from lighthouse.agents.service import process as agents
    from lighthouse.core import services
    return services.spec(agents.declared(live_updates), home, env, cwd)


def web_spec(home: str, env: Dict[str, str], cwd: str, host: str, port: int, passed: List[str],
             command: Optional[List[str]] = None) -> dict:
    """The web service's spec, in the test's environment `env` -- less what would tie it to an agent's session
    (lighthouse.agents.service.environment's `without_agent`): its apps are started in its own. `command`: the server
    under test, if not the platform's own (`web`)."""
    from lighthouse.agents.service import environment
    from lighthouse.core import services
    env = environment.without_agent(dict(env))
    return services.spec(web(home, host, port, passed, cwd, env, command), home, env, cwd)


def log_service(client: Any, home: str, env: Dict[str, str], cwd: str) -> bool:
    """The home's log service ensured through the supervisor (core/services' `ensure`: started unless it runs, one of
    before its declaration replaced): whether it answers -- said otherwise. An instance's is its server's: the server
    ensured (server.py's `ensure`: its supervisor and services started where they do not run), never the instance's
    supervisor asked."""
    from lighthouse.core import home as homes, services
    from lighthouse.core.log import service as log
    if homes.split_here(home):
        from . import server
        return server.ensure(homes.data(home))
    if homes.copied(home):                          # (step 45, R3: its "log" the copy service, here)
        from . import server
        if server.moved_source(homes.data(home)):
            return server.ensure_moved_source(homes.data(home))
        from lighthouse.core.db import copy
        got = services.ensure(copy.declared(), home, client, env, cwd)
    else:
        got = services.ensure(log.declared(), home, client, env, cwd)
    if not got.answers:
        say(got.said)
        return False
    return True


def _client(home: str) -> Any:
    from lighthouse.core.clients import supervisor as sv
    return sv.connect(home)


def _listed(client: Any, name: str) -> Optional[dict]:
    return next((p for p in client.list() if p["name"] == name), None)


def _runs(p: Optional[dict]) -> bool:
    return p is not None and p["state"] in ("running", "waiting")


def _log_tail(path: str, lines: int = 12) -> str:
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return "".join(fh.readlines()[-lines:]).rstrip()
    except OSError:
        return ""


#: seconds a check that a platform answers waits for its /api/home, as `lighthouse restart`'s check does: the whole home
#: (megabytes on a large one), slow on a machine busy as a new platform starts (its apps' backends built) -- a shorter
#: limit drops every try of a platform that answers, the platform still making each read dropped
SERVES_WAIT = 10.0


def serves(url: str, home: str, timeout: float = SERVES_WAIT) -> bool:
    """Whether the server at `url` (ending in "/") is the platform of `home`: its /api/home says so, its connection and
    each read waited for `timeout` s at most."""
    import json
    import urllib.request
    try:
        with urllib.request.urlopen(url + "api/home", timeout=timeout) as answer:
            said = json.load(answer).get("home")
    except (OSError, ValueError, AttributeError):
        return False
    return isinstance(said, str) and os.path.realpath(said) == os.path.realpath(home)


def _answers(client: Any, url: str, spec: dict, wait: float = START_WAIT) -> bool:
    """Whether the web server comes to answer at `url` within `wait` -- said otherwise, with its log's end."""
    home = spec["env"]["LIGHTHOUSE_HOME"]
    end = time.time() + wait
    while time.time() < end:
        # (each try's I/O timeout -- connecting, and each read: no deadline for the whole answer -- from what is left
        # of the wait, 0.1 s at least)
        if serves(url, home, min(SERVES_WAIT, max(0.1, end - time.time()))):
            return True
        p = _listed(client, WEB)
        if p is not None and p["state"] == "exited":
            say(f"the platform ended (exit {p['code']}) before it answered; its log, {spec['log']}:\n"
                f"{_log_tail(spec['log'])}")
            return False
        time.sleep(0.1)
    say(f"the platform did not answer at {url} in {wait:g} s; its log: {spec['log']}")
    return False


def start(home: str, rest: List[str], show: str = "") -> int:
    """`lighthouse start [browser | desktop]`: the platform running (module doc), then shown where `show` says -- SHOWN's,
    none named: as --open or --no-open says, neither: the browser."""
    from lighthouse.agents.service import files as agent_service
    from lighthouse.core import home as homes, services
    from lighthouse.core.clients import supervisor as sv
    from . import server, split

    host, port, opened, passed = _options(rest)
    try:
        show = where_shown(show, opened)
    except ValueError as exc:
        say(str(exc))
        return 2
    try:
        split.initialize_fresh(home)
    except (OSError, ValueError, homes.UsersHome) as exc:
        say(str(exc))
        return 1
    if homes.is_server(home):
        say(f"{home} is a server's folder (role.json): `lighthouse server start --folder {home}` runs it; `lighthouse start` "
            "runs a home, or the instance beside it")
        return 1
    url = _url(host, port)
    pid = sv.running(home)
    alone = agent_service.running(home)
    if pid is None and alone:
        say(f"an agent service runs for {home} outside a supervisor (pid {alone}): stop it first (python -m "
            f"lighthouse.agents.service --home {home} --stop -- its agents end), then start again")
        return 1
    if homes.split_here(home):
        if not server.ensure(homes.data(home)):
            return 1
    elif homes.copied(home) and server.moved_source(homes.data(home)):
        if not server.ensure_moved_source(homes.data(home)):
            return 1
    if pid is None:
        try:
            sv.start(home, env=_env(home))
        except RuntimeError as exc:
            say(str(exc))
            return 1
    client = _client(home)
    try:
        env, cwd = _env(home), os.getcwd()
        running_web = _listed(client, WEB)
        listed = declared(home, "--no-live-updates" not in passed, host, port, passed, cwd, env)
        if _runs(running_web):
            labels = (running_web or {}).get("labels") or {}
            there = labels.get("url")
            if there and there != url and any(a in rest for a in ("--port", "--host")):
                say(f"the platform of {home} runs at {there}: `lighthouse restart --port {port}` moves it")
                return 1
        else:
            problem = ts_problem("--no-build" not in passed)
            if problem:
                say(problem)
                return 1
        got = services.start_all(listed, home, client, env, cwd,      # in the order of their needs (the server's
                                 outside(home))                       # waited for)
        for ensured in got:
            if ensured.service != WEB and not ensured.answers:
                say(ensured.said)
        web_made = services.spec(listed[-1], home, env, cwd)
        if _runs(running_web) and not got[-1].started:
            url = ((running_web or {}).get("labels") or {}).get("url") or url
            say(f"the platform runs already: {url} (home {home})")
        else:
            if not got[-1].started:
                say(got[-1].said)
                return 1
            if not _answers(client, url, web_made):
                return 1
            print(f"platform: {url}  (home {home}; supervisor pid {sv.running(home)}; its log: {web_made['log']})",
                  file=sys.stderr, flush=True)
    finally:
        client.close()
    if show == "desktop":
        from . import desktop
        return desktop.open_on(home, url)
    if show == "browser":
        webbrowser.open(url)
    return 0


def stop(home: str, everything: bool = False) -> int:
    """`lighthouse stop [--all]` (module doc) -> its exit code; -1: no supervisor runs. A server's folder is refused
    (`lighthouse server stop`); an instance's server goes on running, said."""
    from lighthouse.core import home as homes
    from lighthouse.core.clients import supervisor as sv
    if homes.is_server(home):
        say(f"{home} is a server's folder (role.json): `lighthouse server stop --folder {home}` stops it")
        return 1
    pid = sv.running(home)
    if pid is None:
        return -1                                   # (none: the command stops an unsupervised platform, as before)
    code = _stop(home, everything, pid)
    if homes.split_here(home):
        say(f"its server goes on running at {homes.data(home)} (lighthouse server stop ends it)")
    return code


def _stop(home: str, everything: bool, pid: int) -> int:
    from lighthouse.core.clients import supervisor as sv
    client = _client(home)
    try:
        if everything:
            client.shutdown()
        else:
            running_web = _listed(client, WEB)
            if not _runs(running_web):
                say(f"no platform runs on {home}; its agents run in the supervisor (pid {pid})")
                return 0
            client.stop(WEB)
            client.wait(WEB, STOP_WAIT)
            say(f"stopped the platform at {((running_web or {}).get('labels') or {}).get('url')}; its agents go on "
                f"running in the supervisor (pid {pid}: lighthouse stop --all ends them)")
            return 0
    finally:
        client.close()
    end = time.time() + STOP_WAIT
    while sv.running(home) is not None and time.time() < end:
        time.sleep(0.1)
    if sv.running(home) is not None:
        say(f"the supervisor (pid {pid}) did not end in {STOP_WAIT:g} s")
        return 1
    say(f"stopped everything on {home}: the platform, the agent service and every agent")
    return 0


def restart(home: str, what: List[str], host: Optional[str], port: Optional[int], opened: bool) -> int:
    """What is named started again, in the order given (module doc; platform.py gives core/restarts.py's ORDER: "log",
    "db-watch", "machines", "agents", "context", "web", "hooks"). -1: no supervisor runs. On an instance, the log
    service and db-watch (ON_SERVER) are restarted by its server's supervisor (`_on_server`), the rest by its own; on a
    server's folder, those two alone."""
    from lighthouse.core import home as homes, services
    from lighthouse.core.clients import supervisor as sv
    from lighthouse.core.restarts import ON_SERVER
    if homes.is_server(home) and set(what) - set(ON_SERVER):
        say(f"{home} is a server's folder (role.json): only its log service, db-watch, router and machines service "
            "run there (--log, --db-watch, --router, --server-machines)")
        return 1
    server = homes.data(home) if homes.split_here(home) else None
    if server is not None and what and set(what) <= set(ON_SERVER):     # (the server's alone: the instance's
        done = [_on_server(server, name) for name in what]                # supervisor not asked, run or not)
        return 0 if all(done) and _server_whole(server) else 1
    pid = sv.running(home)
    if pid is None:
        return -1
    client = _client(home)
    code = 0
    env, cwd = _env(home), os.getcwd()
    try:
        if "log" not in what and not log_service(client, home, env, cwd):
            code = 1                                # (where it did not run, or ran as before: an update from before)
        here = homes.is_server(home)                # (a server's folder named as the home: its own supervisor's)
        for name in what:
            if name == "router" and server is None and not here:
                say("no router here: a whole home is its own server's only instance, and needs none")
                continue
            if name == SERVER_MACHINES and server is None and not here:
                say("no server's machines service here: a whole home lists no Lighthouse instance on another machine")
                continue
            if server is not None and name in ON_SERVER:
                if not _on_server(server, name):
                    code = 1
            elif here and name in (SERVER_MACHINES, "router"):
                if _none_runs(home, name):
                    continue
                ran, failed = SERVER_SAID[name]
                got = services.restart(_declared_named(home, name), home, client, env, cwd, wait=AGENTS_WAIT)
                say(ran if got.answers else f"{failed}: {got.said}")
                if not got.answers:
                    code = 1
            elif name == "log":
                from . import server as data_server
                if homes.copied(home) and data_server.moved_source(homes.data(home)):
                    if not data_server.ensure_moved_source(homes.data(home), restart=True):
                        code = 1
                    continue
                got = services.restart(_declared_named(home, "log"), home, client, env, cwd, wait=AGENTS_WAIT)
                if got.answers:
                    say("the log service runs again: writes waited for it")
                else:
                    say(f"the log service did not answer again: {got.said}")
                    code = 1
            elif name == "db-watch":
                got = services.restart(_declared_named(home, "db-watch"), home, client, env, cwd, wait=AGENTS_WAIT)
                if got.answers:
                    say("the database service's watch runs again")
                else:
                    say(f"the database service's watch did not answer again: {got.said}")
                    code = 1
            elif name == "machines":
                got = services.restart(_declared_named(home, "machines"), home, client, env, cwd, wait=AGENTS_WAIT)
                if got.answers:
                    say("the machines service runs again: its links to the other machines reconnect")
                else:
                    say(f"the machines service did not answer again: {got.said}")
                    code = 1
            elif name == WEB:
                if not _restart_web(client, home, env, host, port, opened):
                    code = 1
            elif name == "agents":
                from lighthouse.agents.service import process as agents
                listed = _listed(client, agents.NAME)
                live = ((listed or {}).get("labels") or {}).get("live_updates") is not False
                got = services.restart(agents.declared(live), home, client, env, cwd, wait=AGENTS_WAIT)
                if not got.answers:
                    say(f"the agent service did not start again: {got.said}")
                    code = 1
                    continue
                say(f"the agent service runs again (pid {got.pid}): its agents went on, taken back")
            elif name == "context":
                if not context_service(client, home):
                    code = 1
            elif name == "hooks":
                from lighthouse.agents.execution.model_calls.relays import HookServers
                with _as_client(client):
                    names = HookServers(home).declare_again(client)
                say(f"restarted {', '.join(names) or 'nothing (none runs)'}")
    finally:
        client.close()
    if server is not None and not _server_whole(server):
        code = 1
    return code


def _server_whole(folder: str) -> bool:
    """(step 43) Every service the code on disk declares for the server's folder running -- one it did not run before
    started now (the first update that brings one, the router: an update's restarts are named by the code of before,
    which knows none of it), said; the rest left as they are. Whether each answers."""
    from . import server
    try:
        got = server.start(folder)
    except server.ServerError as exc:
        say(str(exc))
        return False
    for e in got:
        if e.started:
            say(f"the server at {folder}: started {e.service}, new in this code" if e.answers else
                f"the server at {folder}: {e.service} did not answer: {e.said}")
    return all(e.answers for e in got)


#: what restarting each of the server's services says, as on a whole home: (it runs again, it did not answer again)
SERVER_SAID = {"log": ("the log service runs again: writes waited for it", "the log service did not answer again"),
               "db-watch": ("the database service's watch runs again",
                            "the database service's watch did not answer again"),
               "router": ("the server's router runs again: each instance joins it again by itself",
                          "the server's router did not answer again"),
               "server-machines": ("the server's machines service runs again: its links to the Lighthouse instances on "
                                   "other machines reconnect", "the server's machines service did not answer again")}
#: (step 45, R1) the server's machines service, in `lighthouse restart` and an update (core/restarts.py's SERVICES)
SERVER_MACHINES = "server-machines"


def _none_runs(folder: str, name: str) -> bool:
    """(step 45, R1) Whether `name` is the server's machines service and the server's folder `folder` lists no Lighthouse
    instance on another machine -- so none runs there to restart: said."""
    from lighthouse.core.machines import store
    if name != SERVER_MACHINES or store.instances(folder):
        return False
    say(f"the server at {folder} lists no Lighthouse instance on another machine: no machines service of its own runs "
        "there")
    return True


def _on_server(folder: str, name: str) -> bool:
    """`name` (the log service, db-watch: core/restarts.py's ON_SERVER) started again on the code on disk by the
    server's supervisor of `folder` -- started first where it does not run -- an instance's agents going on in its own;
    whether it answers again, said."""
    from lighthouse.core import services
    from . import server
    if _none_runs(folder, name):
        return True
    ran, failed = SERVER_SAID[name]
    try:
        with server.connected(folder) as (client, env):
            got = services.restart(_declared_named(folder, name), folder, client, env, folder, wait=AGENTS_WAIT)
    except server.ServerError as exc:
        say(f"{failed}: {exc}")
        return False
    say(f"{ran} (the server's, at {folder})" if got.answers else f"{failed} (the server's, at {folder}): {got.said}")
    return got.answers


class _as_client:
    """The supervisor's client this command holds, as the one the agent layer's code starts its processes through
    (lighthouse/core/clients/supervisor.py's `use`), for as long as it is in the `with`."""

    def __init__(self, client: Any):
        self.client = client

    def __enter__(self) -> Any:
        from lighthouse.core.clients import supervisor as sv
        self.before = sv.current()
        sv.use(self.client)
        return self.client

    def __exit__(self, *_: Any) -> None:
        from lighthouse.core.clients import supervisor as sv
        sv.use(self.before)


def _restart_web(client: Any, home: str, env: Dict[str, str], host: Optional[str], port: Optional[int],
                 opened: bool) -> bool:
    """The web server started again on the code now on disk, from its declaration: where it listens (`host`, `port`,
    else as it does), its options passed on as they were; waited for until it answers. (One started before step
    15.12a as the Python server takes the platform's place the same way.)"""
    from lighthouse.core import services
    running_web = _listed(client, WEB)
    labels = (running_web or {}).get("labels") or {}
    passed = list(labels.get("passed") or [])
    problem = ts_problem("--no-build" not in passed)
    if problem:
        say(problem)
        return False
    host_now, port_now = host or labels.get("host") or "127.0.0.1", port or labels.get("port") or 4200
    made = web(home, host_now, int(port_now), passed, labels.get("cwd") or os.getcwd(), env)
    spec = services.spec(made, home, env, made.cwd)
    url = _url(host_now, int(port_now))
    if running_web is None:
        client.start(spec)
    else:
        client.restart(WEB, spec)
    say(f"restarting the platform at {url}" + (", the TypeScript platform in the Python server's place"
                                               if labels.get("platform") == "python" else "")
        + ": its agents go on running")
    time.sleep(0.3)
    if not _answers(client, url, spec):
        return False
    say(f"the platform runs again at {url}; reload the open page for its new script")
    if opened:
        webbrowser.open(url)
    return True


def context_service(client: Any, home: str) -> bool:
    """The context service started again on the code now on disk (lighthouse/agents/context/service.py): its pool's front
    and workers stopped -- what they have read answered first; a call cut off goes out unmanaged, logged as a gap --
    and the declared service started in their place (or in place of the context server of before step 22.2, whatever
    its spec); waited for until it answers. Whether it does."""
    from lighthouse.agents.context import service as context
    from lighthouse.core.services import restart as restart_service
    made = context.declared(home=home)
    got = restart_service(made, home, client)
    if got.answers:
        say(f"the context service runs again ({made.pool.workers if made.pool else 1} workers): "
            f"{got.said or 'it answers'}")
    else:
        say(got.said)
    return got.answers


def status(home: str) -> Optional[Dict[str, object]]:
    """What the supervisor runs for the home, or None where none runs: {pid, processes (the supervisor's list),
    services (core/services' Running records: every declared service -- "absent" where it does not run -- a pool's
    workers with their keys and requests in flight, the jobs, the hook relays and context sources)}. (An instance's
    server's, the same of its folder: platform.py's `status` shows it, server.py's `lines`.)"""
    from lighthouse.core import services
    from lighthouse.core.clients import supervisor as sv
    pid = sv.running(home)
    if pid is None:
        return None
    client = _client(home)
    try:
        listed = client.list()
        running = services.status(client, declared(home))
    finally:
        client.close()
    return {"pid": pid, "processes": listed, "services": running}
