"""A platform on the test's home (home.py) -- Lighthouse's server, run as `lighthouse start` runs it: by the home's
supervisor, beside the home's log service and agent service, each a process of its own -- with the given app
folders installed and no other (Lighthouse's index of apps read as empty, LIGHTHOUSE_APPS_INDEX: nothing reaches the apps'
repositories), as an app's own tests run it. The test reaches it only as anything else does -- over HTTP: the page's
routes, each app's own origin, an app panel's connection (panel.py) -- and, for what no such route gives, through its
control routes (/_test/...), which the server answers only when the harness starts it so (README.md, "The control
routes"). The server is Lighthouse's platform, the TypeScript one (lighthouse/platform/'s bundle, on Node) -- or the command
LIGHTHOUSE_TEST_SERVER names -- and passes or fails the tests as any server would.

    with Platform(apps=["path/to/my-app"]) as d:      # in a HomeBase test: its home is the one served
        inst = d.open("my_app", "g", folder)           # an instance opened, as the page opens one (lighthouse_app's Instance)
        d.get("/api/apps")                             # the platform's own routes, as its page asks them (JSON)
        d.system().value("agents.state", {...})        # its system tier's calls, on the page's own connection
        d.sessions()                                   # the sessions it started, as its home lists them
        d.stream("/api/stream?gatherer=g&channel=c1")  # one of its streams of server-sent events: .next("chat")
        d.app_get("my_app", inst, "count")             # its backend's /api/<path>, on its own origin
        d.tool("my_app", inst, "add", {"text": "x"})   # its tool, called as agent c1 (caller=None: the user, its panel)
        d.panel_tool("my_app", inst, "picked", {})     # a tool its panel answers, called as agent c1 (a Panel answers)
        d.set_settings("my_app", color="blue")         # its settings, as the Apps page sets them
        d.instances("g", "my_app"); d.agents_of(inst)  # its open instances, and the agents attached to one
        d.in_task(inst, "c1")                          # the instance put in agent c1's task (c1 may use it then)
        d.events("my_app", inst, ["my_app.added"])     # its events, as it may read them (its records written first)
        d.guard("g", "c1", path)                       # what its edit guard says of c1 changing `path` (None: nothing)
        d.backend_pid("my_app")                        # its backend's process (started, if it was not)
        d.data_folder("my_app")                        # its data folder in the home, as data.folder() answers it
        s = d.schedules(); s.tick(at)                  # its [[schedules]] run as the platform runs them, at `at`
        d.adopt_actors(rows)                           # actors an older version of the app started, adopted
        d.desktop_token()                              # what the desktop app connects to /api/desktop with

Stopped -- its supervisor, and with it its server, its apps' processes, the agent service and its agents, the log
service -- by `close()`, or leaving the `with`, or (`d.within(test)`) before the HomeBase test's home goes; and,
whatever happens to the test's process, once that process is gone (the supervisor watches its standard input). What
the server says on its output is kept in a file (`log`, the home's logs/platform.log) and shown once it stops."""

import atexit
import http.client
import json
import os
import secrets
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.parse
from typing import Any, Callable, Iterable, List, Optional, Tuple, Union

from lighthouse_app import Instance

from lighthouse.core import home as homes

CLIENTS_ENV = "LIGHTHOUSE_CLIENTS"     # (core/machines/client.py's ENV: the clients' folder)


def _clients_folder(own: str) -> str:
    """The clients' folder the server and what it starts use: the test's, where it gave one of its own, else one in
    the server's folder -- never the user's ~/.lighthouse-clients (refused under tests: `lighthouse update --plan` reads it)."""
    given = os.environ.get(CLIENTS_ENV, "").strip()
    if given and not homes.users_own(given):
        return given
    return os.path.join(own, "clients")

from .apps import installed

#: The command that starts the server under test, as shell words (the harness's flags follow it): another build of the
#: platform, say. None set: the platform's own (lighthouse/cli/supervised.py's `ts_command`, its bundle built first where it
#: is missing in a checkout). The supervisor runs it as the home's web service (core/services' Service `command`).
SERVER_ENV = "LIGHTHOUSE_TEST_SERVER"
APPS_PATH_ENV = "LIGHTHOUSE_APPS_PATH"           # the folders apps are found in, besides the home's own (the installer's)
INDEX_ENV = "LIGHTHOUSE_APPS_INDEX"         # Lighthouse's index of apps read from this file instead ("": none)
#: Seconds the server has to listen: its supervisor's log service, agent service and web server started -- 1-5 s at
#: load 40-66 (the agent service's socket 70-90% of it), more where the machine is loaded harder -- and above the
#: platform's own wait for the agent service (agent_service.ts's 60 s), so the harness's never runs out inside it.
#: serve.py's is the same.
START_WAIT = 120.0
STOP_WAIT = 30.0                         # and to stop, its apps with it, before it is killed
#: How long a supervisor has to end once told to, before it is killed with all it runs: longer than the longest wait it
#: gives a process of its own before it kills it (the web server's stop_wait, 30 s: lighthouse/cli/supervised.py), so
#: that it, not this harness, ends what it runs -- the harness killing it first would leave its processes running.
SUPERVISOR_WAIT = 45.0
#: What the server says as it starts, not shown: where it listens, and that its page is not built (the Python tests
#: need none) or older than frontend/.
QUIET = ("platform: http", "lighthouse: the platform's page")

_RUNNING: set = set()                    # the platforms not stopped yet: stopped as the test's process ends


@atexit.register
def _stop_all() -> None:
    for d in list(_RUNNING):
        d.close()


#: What has the platform's agents run the stub in place of every harness (lighthouse/agents/execution/harnesses/stub/): a test's
#: platform starts no real harness, nor resumes a real session -- unless the test set it to a stand-in of its own.
STUB_ENV = "LIGHTHOUSE_STUB_HARNESS"


def server_command() -> List[str]:
    """How the server under test is started (SERVER_ENV, else the platform's own), before the harness's flags
    (README.md, "The server"). The platform's own not there to run -- no Node 22.13, its bundle not built and no
    checkout to build it in -- is said (RuntimeError)."""
    said = os.environ.get(SERVER_ENV, "").strip()
    if said:
        return shlex.split(said)
    from lighthouse.cli import supervised as declared
    problem = declared.ts_problem()
    if problem:
        raise RuntimeError(f"no platform to test: {problem}")
    return declared.ts_command()


def supervised(home: str, port: int, passed: List[str], live_updates: bool = False,
               clock_behind: Optional[float] = None, env: Optional[dict] = None) -> Tuple[subprocess.Popen, dict]:
    """The home's supervisor, started here and ended with this process (its standard input this one's pipe), running
    what `lighthouse start` runs (lighthouse/cli/supervised.py) -- the log service, the agent service (its agents, their
    terminals held there; `live_updates`: as a platform of anyone's has it, else a test's) and the web server under
    test (SERVER_ENV's command, if set), given `passed` -- each on the test's clock (`clock_behind`), the web server's
    end ending everything -> (the supervisor's process, the web server's spec: its `log`). Not waited for: the caller
    waits for the web server as it knows how (a ready file, the page's answer)."""
    from lighthouse.cli import supervised as declared
    from lighthouse.core.clients import supervisor as sv
    env = dict(env if env is not None else server_env(), **{declared.STOPS_WITH_PLATFORM: "1"})
    cwd = os.getcwd()
    proc = sv.start(home, watch_stdin=True, env=env)
    try:
        client = sv.connect(home)
        try:
            if not declared.log_service(client, home, env, cwd):
                raise RuntimeError(f"the test's log service did not answer: {os.path.join(home, 'logs')}")
            agents = declared.agents_spec(home, env, cwd, live_updates)
            if clock_behind:
                agents["argv"] += ["--clock-behind", repr(float(clock_behind))]
            client.start(agents)
            web = declared.web_spec(home, env, cwd, "127.0.0.1", port, passed, command=server_command())
            client.start(web)
        finally:
            client.close()
    except BaseException:
        _end(proc, home, web_first=False)
        raise
    return proc, web


def _end(proc: subprocess.Popen, home: str, web_first: bool = True) -> None:
    """`home`'s supervisor, started here, ended: its web server stopped first (`web_first`: its apps with it, while the
    services it talks to still answer), then the supervisor's standard input closed (it stops everything else it runs,
    then itself), waited for, else killed with everything it runs."""
    if web_first and proc.poll() is None:
        from lighthouse.cli.supervised import WEB
        from lighthouse.core.clients import supervisor as sv
        try:
            client = sv.connect(home)
            try:
                client.stop(WEB, STOP_WAIT)
                client.wait(WEB, STOP_WAIT)
            finally:
                client.close()
        except Exception:                               # (gone already, or not answering: the supervisor's end does it)
            pass
    try:
        if proc.stdin is not None:
            proc.stdin.close()
    except OSError:
        pass
    try:
        proc.wait(SUPERVISOR_WAIT)
    except subprocess.TimeoutExpired:
        kill_supervised(proc.pid, home)
        proc.wait()


def kill_supervised(pid: int, home: str) -> bool:
    """`home`'s supervisor, process `pid`, killed with everything it runs -> whether it was. Each of its processes is a
    session of its own (the supervisor starts each with setsid), so its process group is itself alone: killed alone, it
    would leave them running, their parent then pid 1. So it is held still first (SIGSTOP: it starts nothing more),
    every process under it (its children, theirs, ...) found and killed, then it. Only if `pid` is that supervisor, its
    command line said right before (`is_supervisor`): a pid gone and given to another process -- the user's own
    Lighthouse's supervisor, say -- is left alone, and said so."""
    if not is_supervisor(pid, home):
        sys.stderr.write(f"lighthouse.testing: pid {pid} is not the supervisor of {home} (now: {command_of(pid)!r}): "
                         "nothing killed\n")
        return False
    try:
        os.kill(pid, signal.SIGSTOP)
    except OSError:
        return False
    for p in [*descendants(pid), pid]:
        try:
            os.kill(p, signal.SIGKILL)
        except OSError:
            pass
    return True


def command_of(pid: int) -> str:
    """Process `pid`'s command line, as `ps` says it now ("" where there is none)."""
    try:
        got = subprocess.run(["ps", "-ww", "-o", "command=", "-p", str(pid)], capture_output=True, text=True,
                             timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return got.stdout.strip() if got.returncode == 0 else ""


def is_supervisor(pid: int, home: str) -> bool:
    """Whether process `pid` is `home`'s supervisor: its command line the supervisor's script with --home `home`
    (lighthouse/core/clients/supervisor.py's `start`: the home's absolute path; the same folder however it is spelled)."""
    words = command_of(pid).split()
    script = any(os.path.basename(w) == "supervisor.py" for w in words)
    homes = [words[i + 1] for i, w in enumerate(words[:-1]) if w == "--home"]
    return bool(home) and script and any(os.path.realpath(h) == os.path.realpath(home) for h in homes)


def descendants(pid: int) -> List[int]:
    """Every process under `pid` (its children, theirs, ...), as `ps` lists them now; none if it can't say."""
    try:
        out = subprocess.run(["ps", "-A", "-o", "pid=,ppid="], capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    kids: dict = {}
    for line in out.splitlines():
        try:
            child, parent = (int(x) for x in line.split())
        except ValueError:
            continue
        kids.setdefault(parent, []).append(child)
    found, todo = [], list(kids.get(pid, []))
    while todo:
        p = todo.pop()
        if p not in found and p != pid:
            found.append(p)
            todo += kids.get(p, [])
    return found


def started_so_far(home: str) -> str:
    """Where a test platform's start is, said: what its supervisor runs and how each is, which of the home's sockets
    are there, and the end of each log of the home -- what a start that did not finish needs said (the web server
    prints nothing until it listens)."""
    from lighthouse.core import home as homes
    from lighthouse.core.clients import supervisor as sv
    lines = []
    try:
        client = sv.connect(home)
        try:
            for p in client.list():
                lines.append(f"  {p['name']}: {p.get('state')} (pid {p.get('pid')}, exit {p.get('code')})")
        finally:
            client.close()
    except Exception as e:                              # (its supervisor not answering: said)
        lines.append(f"  its supervisor did not answer: {e}")
    for name, path in (("log", homes.log_socket(home)), ("database", homes.db_socket(home)),
                       ("agents", homes.agents_socket(home))):
        lines.append(f"  {name} socket: {'there' if os.path.exists(path) else 'not there'} ({path})")
    logs = os.path.join(home, "logs")
    for name in sorted(os.listdir(logs)) if os.path.isdir(logs) else []:
        try:
            with open(os.path.join(logs, name), encoding="utf-8", errors="replace") as fh:
                tail = fh.read().splitlines()[-8:]
        except OSError:
            continue
        lines += [f"  logs/{name}:", *[f"    {t[:300]}" for t in tail]]
    return "\n".join(lines)


def temporary(path: str) -> bool:
    """Whether `path` is in the computer's temporary folder: this process's (a test run's own, tests/selection/
    runfolder.py), or the system's that one was made in (LIGHTHOUSE_TESTS_TMP_ROOT) -- a test's, never the user's home."""
    real = os.path.realpath(path)
    tops = {tempfile.gettempdir(), os.environ.get("LIGHTHOUSE_TESTS_TMP_ROOT") or tempfile.gettempdir()}
    return any(real.startswith(os.path.realpath(top) + os.sep) for top in tops)


def server_env() -> dict:
    """The environment the server is started in: the test's own -- what it passes on to its apps, which a test of an
    app compares with its own (the supervisor's services find this Lighthouse first on their PYTHONPATH: core/services'
    `environment`)."""
    return dict(os.environ)


def ended_left(home: str) -> None:
    """What a test's home still runs once its platform has stopped -- its supervisor (lighthouse start's: every process of
    it, its agents among them), an agent daemon the platform started (socket mode) -- stopped, waited for, and killed if
    it does not end: a test leaves nothing running. Only a home in the temporary folder, a test's."""
    if not home or not temporary(home):
        return
    from lighthouse.agents.service import files as agent_service
    from lighthouse.core.clients import supervisor as sv
    pid = sv.running(home)
    if pid:
        try:
            client = sv.connect(home)
            client.shutdown()
            client.close()
        except sv.Refused:
            pass
        end = time.time() + SUPERVISOR_WAIT
        while sv.running(home) and time.time() < end:
            time.sleep(0.05)
        if sv.running(home) and pid > 0:
            kill_supervised(pid, home)
    if agent_service.running(home):
        agent_service.stop(home)


class Platform:
    """(module doc) `apps`: app folders installed (LIGHTHOUSE_APPS_PATH); `live_updates`: its streams woken by the home's
    changes, not by their keep-alive alone, and what the server does as it starts with them (apps' actors adopted, their
    schedules run as they come due); `home`: Lighthouse's home it serves (none given: LIGHTHOUSE_HOME, a HomeBase test's --
    never one outside the computer's temporary folder: a test's server never serves the user's own home);
    `clock_behind`: its clock, and its apps', held that many seconds behind the computer's (none: the computer's).
    Lighthouse's index is read as none, unless the test names one (LIGHTHOUSE_APPS_INDEX set already); `first_run`: the
    home's first run made as `lighthouse start` makes it -- the index's defaults installed in the background (none: as a
    test's platform, never); `agents_live`: the agent service's live updates apart from the server's (none: as
    `live_updates`) -- the agent layer following the log and keeping what it read, as anyone's does, under a server
    that runs nothing of its own (the clone comparison's, step 15.10)."""

    def __init__(self, apps: Iterable[str] = (), live_updates: bool = False, home: Optional[str] = None,
                 clock_behind: Optional[float] = None, first_run: bool = False, agents_live: Optional[bool] = None):
        self.home = home or os.environ.get("LIGHTHOUSE_HOME") or ""
        if not self.home:
            raise ValueError("Platform: no home -- a HomeBase test's (LIGHTHOUSE_HOME), or `home`")
        if home is None and not temporary(self.home):
            raise ValueError(f"Platform: LIGHTHOUSE_HOME ({self.home}) is not a test's home (one in a temporary folder: "
                             "HomeBase's); give `home` to serve another")
        self._closed = True
        self._origins: dict = {}
        self._dir = tempfile.mkdtemp(prefix="lighthouse-test-server-")      # (removed as it stops, its apps' folder too)
        given = {APPS_PATH_ENV: installed(list(apps), tempfile.mkdtemp(prefix="lighthouse-apps-", dir=self._dir)),  # the
                 INDEX_ENV: os.environ.get(INDEX_ENV, ""),          # test's environment the server's: what it
                 STUB_ENV: os.environ.get(STUB_ENV) or "1",         # passes on to its apps, the test sees too
                 homes.TESTING_ENV: "1",            # (under tests, whoever runs it: core/home.py's UNDER TESTS)
                 CLIENTS_ENV: _clients_folder(self._dir)}
        # (the apps' folder named lighthouse-apps-*, as installed() names its own: what the conformance suite takes for
        # the harness's -- tests/platform_conformance/normalise.py's APPS_DIR)
        self._was = {k: os.environ.get(k) for k in given}           # put back as they were, these alone, as it stops
        os.environ.update(given)
        try:                                        # (a copy of the user's home whose data.json names the user's
            homes.refused(self.home)                # server: refused before anything is started -- core/home.py)
            homes.data(self.home)
        except Exception:
            self._undo()
            shutil.rmtree(self._dir, ignore_errors=True)
            raise
        ready = os.path.join(self._dir, "address")
        passed = ["--no-build", "--first-run" if first_run else "--no-first-run",
                  "--live-updates" if live_updates else "--no-live-updates",
                  "--ready-file", ready, "--test-control",
                  *(["--clock-behind", repr(float(clock_behind))] if clock_behind else [])]
        self.log = os.path.join(self.home, "logs", "platform.log")
        try:
            self.proc, web = supervised(self.home, 0, passed, live_updates if agents_live is None else agents_live,
                                        clock_behind)
        except BaseException:
            self._undo()
            ended_left(self.home)
            shutil.rmtree(self._dir, ignore_errors=True)
            raise
        self.log = web["log"]
        self._closed = False
        _RUNNING.add(self)
        try:
            self.url = self._listening(ready)
            self.pid = self._web_pid()
        except BaseException:
            self.close()
            raise
        self.port = int(self.url.rsplit(":", 1)[1])

    def _listening(self, ready: str) -> str:
        """Its address, once it listens (its --ready-file)."""
        end = time.time() + START_WAIT
        while not os.path.exists(ready):
            if self.proc.poll() is not None:
                raise RuntimeError(f"the server under test ended before it listened (its supervisor with it):\n"
                                   f"{self.said()[-4000:]}")
            if time.time() > end:
                raise TimeoutError(f"the server under test did not listen in {START_WAIT:g} s:\n{self.said()[-4000:]}"
                                   f"\n-- where its start was:\n{started_so_far(self.home)}")
            time.sleep(0.02)
        with open(ready, encoding="utf-8") as fh:
            return fh.read().strip()

    def _web_pid(self) -> int:
        """The web server's process id, as its supervisor lists it."""
        from lighthouse.cli.supervised import WEB
        from lighthouse.core.clients import supervisor as sv
        client = sv.connect(self.home)
        try:
            listed = next((p for p in client.list() if p["name"] == WEB), None)
        finally:
            client.close()
        if not listed or not listed.get("pid"):
            raise RuntimeError(f"the server under test is not listed by its supervisor: {listed!r}")
        return int(listed["pid"])

    @property
    def host(self) -> Any:
        raise AttributeError("Platform.host is gone: the server runs in a process of its own, reached over HTTP alone "
                             "(lighthouse/testing/README.md says what replaces each of its calls)")

    @property
    def closed(self) -> bool:
        return self._closed

    def said(self) -> str:
        """What the server has said on its output so far."""
        try:
            with open(self.log, encoding="utf-8", errors="replace") as fh:
                return fh.read()
        except OSError:
            return ""

    def within(self, test: Any) -> "Platform":
        """Closed before a HomeBase test's home goes (its `before_home_goes`)."""
        test.before_home_goes(self.close)
        return self

    def close(self) -> None:
        """The server stopped, and its apps with it: its supervisor's standard input closed (it stops what it runs,
        the server as a SIGTERM stops it, then itself), waited for (STOP_WAIT), else killed with all it runs. What the
        server said shown, if it said more than where it listens and how its page is built (QUIET)."""
        if self._closed:
            return
        self._closed = True
        _RUNNING.discard(self)
        try:
            _end(self.proc, self.home)
        finally:
            self._undo()
            ended_left(self.home)
            said = [line for line in self.said().splitlines() if not line.startswith(QUIET)]
            if any(line.strip() for line in said):
                print("-- the server under test said:\n" + "\n".join(said), file=sys.stderr)
            shutil.rmtree(self._dir, ignore_errors=True)

    def _undo(self) -> None:
        for k, v in self._was.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self._was = {}

    def __enter__(self) -> "Platform":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    # -- the platform's own routes, as its page asks them

    def ask(self, method: str, path: str, body: Any = None, port: Optional[int] = None,
            headers: Optional[dict] = None) -> Tuple[int, Any, dict]:
        """(status, its answer -- JSON parsed, else bytes -- its headers) of a request to the platform (or `port`)."""
        port = port or self.port
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
        raw = body if isinstance(body, (bytes, bytearray)) else (json.dumps(body).encode() if body is not None else None)
        conn.request(method, path, raw, {"Host": f"127.0.0.1:{port}", "Content-Type": "application/json",
                                         **(headers or {})})
        r = conn.getresponse()
        data = r.read()
        got_headers = {k.lower(): v for k, v in r.getheaders()}
        conn.close()
        if "json" in got_headers.get("content-type", ""):
            data = json.loads(data or b"null")
        return r.status, data, got_headers

    def get(self, path: str) -> Any:
        status, got, _ = self.ask("GET", path)
        if status >= 400:
            raise AssertionError(f"GET {path}: {status} {got!r}")
        return got

    def post(self, path: str, body: Any = None) -> Any:
        status, got, _ = self.ask("POST", path, body if body is not None else {})
        if status >= 400:
            raise AssertionError(f"POST {path}: {status} {got!r}")
        return got

    def system(self, timeout: float = 30.0) -> Any:
        """The page's own connection to it (/_lighthouse/ws: system.py's System), for its system tier's calls -- what
        no route answers: `with d.system() as s: s.value("agents.send", {...})`."""
        from .system import System
        return System(self.port, self.url, timeout)

    def sessions(self) -> List[dict]:
        """The sessions the platform started -- each agent's `session` as its home lists it (GET /api/home), every
        group's and those on their own."""
        home = self.get("/api/home")
        agents = [a for g in home.get("gatherers") or [] for a in g.get("agents") or []]
        agents += [a for a in home.get("alone") or [] if isinstance(a, dict)]
        return [a["session"] for a in agents if isinstance(a.get("session"), dict)]

    def stream(self, path: str, port: Optional[int] = None, timeout: float = 30.0) -> "Stream":
        """One of its streams of server-sent events -- the page's (/api/stream?gatherer=&channel=: `home`, `agent`,
        `chat`) -- open, read as they come: `next(name)`; `close()`."""
        return Stream(port or self.port, path, timeout)

    # -- the apps

    def origin(self, app: str) -> str:
        """App `app`'s panel's origin: http://127.0.0.1:<its own port> (GET /api/apps)."""
        if app not in self._origins:
            for a in self.get("/api/apps")["apps"]:
                self._origins[a["name"]] = a["origin"]
            if app not in self._origins:
                raise AssertionError(f"{app}: not an app this platform has")
        return self._origins[app]

    def open(self, app: str, group: str, folder: Optional[str] = None, channel: Optional[str] = None) -> Instance:
        """An instance of `app` in `group`, opened as the page opens one (POST /api/apps/open) -- and, given agent
        `channel`, that agent put with it as an app puts its own (in_task: since DESIGN.md step 44 an app opened for an
        agent is only opened) -- as lighthouse_app's Instance (its id, app, gatherer, folder, title, ...)."""
        got = self.post("/api/apps/open", {"app": app, "gatherer": group, "folder": folder})
        instance = Instance.from_dict(got)
        if channel:
            self.in_task(instance, channel)
        return instance

    def instances(self, group: str = "g", app: Optional[str] = None) -> List[Instance]:
        """The group's open instances (of `app`), as the page lists them (GET /api/apps?gatherer=)."""
        got = self.get(f"/api/apps?gatherer={urllib.parse.quote(group)}")["instances"]
        return [Instance.from_dict(i) for i in got if app is None or i.get("app") == app]

    def agents_of(self, instance: Instance) -> List[str]:
        """The agents attached to the instance -- those that may use it, for an app whose access is "task" -- as the
        page lists them (GET /api/apps?gatherer=)."""
        got = self.get(f"/api/apps?gatherer={urllib.parse.quote(instance.gatherer)}")
        return list((got.get("attached") or {}).get(instance.id) or [])

    def app_ask(self, app: str, instance: Optional[Instance], method: str, path: str, body: Any = None,
                headers: Optional[dict] = None, origin: Optional[str] = None) -> Tuple[int, Any, dict]:
        """Its backend's /api/<path> for `instance` (None: none), on the app's own origin, as its panel asks it."""
        port = int(self.origin(app).rsplit(":", 1)[1])
        where = f"/api/w/{instance.gatherer}/{instance.id}/{path}" if instance is not None else f"/api/{path}"
        return self.ask(method, where, body, port, {"Origin": origin if origin is not None else self.origin(app),
                                                     **(headers or {})})

    def app_get(self, app: str, instance: Optional[Instance], path: str, headers: Optional[dict] = None) -> Any:
        status, got, _ = self.app_ask(app, instance, "GET", path, headers=headers)
        if status >= 400:
            raise AssertionError(f"{app} GET {path}: {status} {got!r}")
        return got

    def tool(self, app: str, instance: Instance, tool: str, args: Optional[dict] = None,
             caller: Optional[str] = "c1", panel: Optional[str] = None, folder: Optional[str] = None,
             wait: Optional[float] = None) -> dict:
        """Its tool `tool` called as agent `caller` -- one that may use the instance; None: the user, from its panel
        (`panel`: that panel's id) -- as the tools' gateway calls it (`folder`: the agent's folder): MCP's result,
        {content, isError}. A tool its panel answers waits for an open panel's answer (panel_tool); `wait`: how long
        one of its panels is waited for to be open (the server's own, 30 s, by default). POST /_test/call."""
        return self.post("/_test/call", {"app": app, "gatherer": instance.gatherer, "instance": instance.id,
                                         "tool": tool, "args": dict(args or {}), "caller": caller, "panel": panel,
                                         "folder": folder, **({"wait": wait} if wait is not None else {})})

    def panel_tool(self, app: str, instance: Instance, tool: str, args: Optional[dict] = None, caller: str = "c1",
                   wait: Optional[float] = None) -> dict:
        """A tool its panel answers (`handled_by = "panel"`), called as agent `caller`: asked of the instance's open
        panels -- a browser's, or a Panel of the test's answering it (`p.handle("panel_tool", fn)` and `with
        p.serving():`) -- the first answer MCP's result, {content, isError}. `wait`: how long a panel is waited for (the
        server's own, 30 s, by default)."""
        return self.tool(app, instance, tool, args, caller, wait=wait)

    def set_settings(self, app: str, **values: Any) -> dict:
        """Its settings set as the Apps page sets them (POST /api/apps/settings): checked, kept, its backend and its
        open panels told -> all of them now. AssertionError: refused."""
        return self.post("/api/apps/settings", {"app": app, "settings": values})["settings"]

    def in_task(self, instance: Instance, channel: str) -> bool:
        """Agent `channel` put with the instance as an app puts its own agent (the control route /_test/attach: since
        DESIGN.md step 44 the page's Attach is refused) -- attached to it, so a caller known by its channel alone may
        use it -> whether it is attached now. An app every agent of the group uses: False."""
        status, got, _ = self.ask("POST", "/_test/attach", {"gatherer": instance.gatherer, "instance": instance.id,
                                                           "channel": channel})
        if status >= 400:
            raise AssertionError(f"POST /_test/attach: {status} {got!r}")
        return bool(got.get("attached"))

    def events(self, app: str, instance: Instance, types: Iterable[str], channel: Optional[str] = None,
               after: int = 0, limit: int = 500) -> List[dict]:
        """The instance's events of `types` after row `after` (`channel`: that agent's alone), as the app may read them
        (GET /api/apps/events), its records handed to be written so far written first (`flush`): each {row_id, type,
        payload, text, at, properties}."""
        self.flush()
        query = urllib.parse.urlencode({"app": app, "gatherer": instance.gatherer, "instance": instance.id,
                                        "types": ",".join(types), "after": after, "limit": limit,
                                        **({"channel": channel} if channel else {})})
        return self.get(f"/api/apps/events?{query}")["events"]

    def flush(self) -> None:
        """The apps' records the server was handed to write so far, written (POST /_test/flush)."""
        self.post("/_test/flush")

    def guard(self, group: str, channel: str, path: str) -> Optional[str]:
        """What the apps say to agent `channel` of `group` about to change `path` with its harness's own edit tools, as
        its guard asks (POST /api/apps/guard): why it may not (an app it is attached to refuses it), else None."""
        query = urllib.parse.urlencode({"gatherer": group, "channel": channel})
        return self.post(f"/api/apps/guard?{query}", {"path": path}).get("deny")

    def backend_pid(self, app: str) -> Optional[int]:
        """Its backend's process id, the backend started if it was not (POST /_test/backend); None: one in the
        server's own process."""
        return self.post("/_test/backend", {"app": app})["pid"]

    def data_folder(self, app: str) -> str:
        """Its data folder in the home, made, as lighthouse.data.folder() answers it: <home>/apps/<app>/data (the
        home's layout: the platform's installer's `dataFolder`)."""
        folder = os.path.join(self.home, "apps", app, "data")
        os.makedirs(folder, exist_ok=True)
        return folder

    def schedules(self, groups: Iterable[str] = ("g",), clock: Union[None, float, Callable[[], float]] = None) -> Any:
        """Its apps' [[schedules]], as the platform runs them, looked at by the test alone, afresh (POST
        /_test/schedules): `.tick(at)` looks at time `at` (seconds since the epoch) and runs each one due then, before
        it answers -> the names run ("<app>/<schedule>"); `.state[name]` is what it keeps of each ({"last": {"at", "ok",
        ...}}). Its first look only notes the time: each runs from its next time on. `groups`: the groups whose
        instances it reads first; `clock`: the time now, or what tells it (the test home's NOW)."""
        s = Schedules(self, clock)
        self.post("/_test/schedules", {"groups": list(groups), "now": s.now()})
        return s

    def adopt_actors(self, rows: Iterable[dict]) -> None:
        """Actors an app started before it was the app it is now -- each a session as the agent layer lists it
        ({session_id, gatherer, cwd, role}: its role naming the app and its instance, `{"<app>": "<instance id>"}`) --
        attached to that instance, as the platform does as it starts (POST /_test/adopt)."""
        self.post("/_test/adopt", {"rows": list(rows)})

    def desktop_token(self) -> str:
        """What the desktop app proves itself with as it connects to the platform's /api/desktop: the home's token,
        <home>/desktop-token, which it reads from the home (made, as the server makes it, if there is none
        yet) -- for a test playing the desktop app's link to an app asking `native_view`."""
        path = os.path.join(self.home, "run", "desktop-token")                     # the server's layout of the home (README)
        try:
            with open(path, encoding="utf-8") as fh:
                token = fh.read().strip()
            if token:
                return token
        except OSError:
            pass
        os.makedirs(os.path.dirname(path), exist_ok=True)
        token = secrets.token_urlsafe(32)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write(token)
        return token


class Stream:
    """A stream of server-sent events (Platform.stream), read as they come; a context manager that closes it."""

    def __init__(self, port: int, path: str, timeout: float = 30.0):
        self.conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
        self.conn.request("GET", path, headers={"Host": f"127.0.0.1:{port}", "Accept": "text/event-stream"})
        self.r = self.conn.getresponse()
        if self.r.status != 200:
            said = self.r.read()
            self.close()
            raise AssertionError(f"GET {path}: {self.r.status} {said!r}")

    def next(self, name: Optional[str] = None) -> Tuple[str, Any]:
        """The next event -- of `name`, those before it passed over -- as (its name, its data: JSON parsed, else its
        text). EOFError: the stream ended; a socket timeout: none came in the stream's `timeout`."""
        while True:
            event, data = "message", []
            while True:
                line = self.r.readline()
                if not line:
                    raise EOFError("the stream ended")
                line = line.decode("utf-8").rstrip("\r\n")
                if not line:
                    if data:
                        break
                    event = "message"
                    continue
                if line.startswith(":"):                 # a keep-alive
                    continue
                field, _, value = line.partition(":")
                value = value[1:] if value.startswith(" ") else value
                if field == "event":
                    event = value
                elif field == "data":
                    data.append(value)
            text = "\n".join(data)
            try:
                value = json.loads(text)
            except ValueError:
                value = text
            if name is None or event == name:
                return event, value

    def close(self) -> None:
        import socket
        try:                                             # what reads it woken first: closing alone waits for its read
            self.conn.sock.shutdown(socket.SHUT_RDWR)
        except (AttributeError, OSError):
            pass
        self.conn.close()

    def __enter__(self) -> "Stream":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()


class Schedules:
    """The apps' schedules a test looks at (Platform.schedules)."""

    def __init__(self, d: Platform, clock: Union[None, float, Callable[[], float]] = None):
        from .home import NOW
        self.d = d
        self.clock = NOW if clock is None else clock

    def now(self) -> float:
        return float(self.clock() if callable(self.clock) else self.clock)

    def tick(self, at: float) -> List[str]:
        """One look at time `at`: each run due then done -> their names."""
        return self.d.post("/_test/schedules/tick", {"at": at, "now": self.now()})["ran"]

    @property
    def state(self) -> dict:
        """What it keeps of each schedule, now: {"<app>/<schedule>": {ran, pending, retry_at, last}}."""
        return self.d.get("/_test/schedules")["state"]


__all__ = ["Platform", "Schedules", "Stream", "server_command", "server_env", "SERVER_ENV", "STUB_ENV"]
