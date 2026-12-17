"""The agent layer's daemon (lighthouse/agents/service/process.py) and its socket (utils/rpc's frames, agent_api.json;
client.py, callbacks.py): its clients reach it, and find it again when it restarts; one daemon per home; a client and a
daemon of different versions of agent_api refuse each other; what crosses the socket (errors by their kind, feeds, calls
back both ways); and what each call back does while no application is connected. (That a platform's agents outlive it
in the agent service: the supervised tests, test_lighthouse_supervised.py.)

Every daemon runs on a scratch home, with the fake ag the sessions tests use: no real agent runs."""

import fcntl
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.service import process as agent_daemon  # noqa: E402
from lighthouse.agents.model.errors import AgentAPIError, NotFound, Refused
from lighthouse.agents.protocols.agent_api import Contributions, Ring, ToolServer
from lighthouse.agents.protocols import callbacks
from lighthouse.agents.service import callers, client
from lighthouse.agents.service import files as wire
from lighthouse.agents.protocols import agent_api  # noqa: E402
from lighthouse.utils import rpc  # noqa: E402
from lighthouse.agents.protocols.agent_api import AgentsMoved, App, AppInstance, GroupChange, GroupMade  # noqa: E402
from lighthouse.agents.model.plain import plain, typed  # noqa: E402
from lighthouse.agents.execution.runtime import launch  # noqa: E402
from test_platform_sessions import FAKE_AG  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PYTHON = sys.executable


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:                                            # a zombie is not running
        state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    except OSError:
        return True
    return bool(state) and not state.startswith("Z")


class DaemonBase(unittest.TestCase):
    """A scratch home, a fake ag, and the environment a platform in socket mode runs in."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="ag-daemon-")
        self.home = os.path.join(self.tmp.name, "home")              # Lighthouse's, ag's in its ag/
        self.work = os.path.join(self.tmp.name, "work")
        os.makedirs(self.home)
        os.makedirs(self.work)
        fake = os.path.join(self.tmp.name, "fake_ag.py")
        with open(fake, "w") as fh:
            fh.write(FAKE_AG)
        self.log = os.path.join(self.tmp.name, "fake.log")
        with open(os.path.join(self.home, "config.toml"), "w") as fh:
            fh.write('[agents]\nchat = "headless"\n')        # a message runs the agent headless: its process stays
        self.env = {**os.environ, "LIGHTHOUSE_HOME": self.home,
                    "LIGHTHOUSE_STUB_HARNESS": f"{PYTHON} {fake}", "FAKE_AG_LOG": self.log,
                    "LIGHTHOUSE_APPS_INDEX": "",                       # its platforms' first run: nothing to install
                    "FAKE_AG_DELAY": "0", "CLAUDE_CONFIG_DIR": os.path.join(self.tmp.name, "claude"),
                    "LIGHTHOUSE_APPS_PATH": os.path.join(self.tmp.name, "no-apps"), client.ENV: client.SOCKET,
                    "PYTHONPATH": os.pathsep.join([ROOT] + [p for p in os.environ.get("PYTHONPATH", "").split(os.pathsep)
                                                            if p])}
        for name in (client.STOPS_WITH_PLATFORM, "LIGHTHOUSE_AGENT", "LIGHTHOUSE_PLATFORM", "ANTHROPIC_BASE_URL"):
            self.env.pop(name, None)
        self.platforms = []
        self.addCleanup(self._clean)

    def _clean(self):
        for proc in self.platforms:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(20)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            for stream in (proc.stdout, proc.stderr):
                if stream is not None:
                    stream.close()
        wire.stop(self.home)                        # its agents end before the home is removed
        self.tmp.cleanup()

    def daemon_log(self) -> str:
        try:
            with open(wire.paths(self.home)["log"]) as fh:
                return fh.read()
        except OSError:
            return ""

    def until(self, check, timeout=60.0, what="it"):     # (a daemon's start: its log service 5 s at load ~50)
        end = time.time() + timeout
        while time.time() < end:
            got = check()
            if got:
                return got
            time.sleep(0.05)
        self.fail(f"timed out waiting for {what}\n--- the daemon's log:\n{self.daemon_log()}")

    def fake_log(self):
        try:
            with open(self.log) as fh:
                return [json.loads(line) for line in fh]
        except OSError:
            return []


class RestartTest(DaemonBase):
    def test_the_platform_connects_again_when_the_daemon_restarts(self):
        env = mock.patch.dict(os.environ, {"LIGHTHOUSE_HOME": self.home, "LIGHTHOUSE_STUB_HARNESS": self.env["LIGHTHOUSE_STUB_HARNESS"]})
        env.start()
        self.addCleanup(env.stop)
        api = client.SocketAgentAPI(self.home, {}, live_updates=False)
        self.addCleanup(api.shutdown)
        heard = []
        threading.Thread(target=lambda: heard.extend(api.rings(0)), daemon=True).start()   # at 0 already: nothing
        first = wire.running(self.home)
        time.sleep(0.3)
        self.assertEqual(heard, [])
        self.assertEqual(wire.stop(self.home), first)
        self.until(lambda: heard, what="a change of everything")   # connected again, to another: everything changed
        self.assertEqual(heard, [Ring(v=0)])
        self.assertNotIn(wire.running(self.home), (None, first))
        self.assertEqual(api.sessions(), [])


    def test_a_platform_whose_home_was_removed_starts_no_daemon_for_it(self):
        env = mock.patch.dict(os.environ, {"LIGHTHOUSE_HOME": self.home, "LIGHTHOUSE_STUB_HARNESS": self.env["LIGHTHOUSE_STUB_HARNESS"]})
        env.start()
        self.addCleanup(env.stop)
        api = client.SocketAgentAPI(self.home, {}, live_updates=False)
        self.addCleanup(api.shutdown)
        pid = wire.running(self.home)
        shutil.rmtree(self.home, ignore_errors=True)        # its daemon sees its socket gone, and stops
        self.until(lambda: not _alive(pid), what="the daemon to stop")
        time.sleep(1.0)                                     # the platform tries to connect again meanwhile
        self.assertFalse(os.path.exists(wire.paths(self.home)["socket"]), "no daemon started again for it")


class OwnAgTest(DaemonBase):
    """The daemon asks its own Python's ag -- Lighthouse's own, installed with it -- in its own process (a new group made:
    the context code, called directly), never the `ag` first on the PATH, which may be another ag's (the user's
    ~/.local/bin/ag, actor-gatherer's). An agent's `ag`: test_runtime_ag.py."""

    def test_a_decoy_ag_first_on_the_path_is_not_the_one_it_runs(self):
        decoy = os.path.join(self.tmp.name, "decoy")
        ran = os.path.join(self.tmp.name, "decoy.log")
        os.makedirs(decoy)
        with open(os.path.join(decoy, "lighthouse"), "w") as fh:                     # another `lighthouse` first on the PATH
            fh.write(f'#!/bin/sh\necho "$@" >> "{ran}"\nexit 7\n')
        os.chmod(os.path.join(decoy, "lighthouse"), 0o755)
        env = mock.patch.dict(os.environ, {"LIGHTHOUSE_HOME": self.home,
                                           "PATH": decoy + os.pathsep + os.environ.get("PATH", "")})
        env.start()
        self.addCleanup(env.stop)
        os.remove(os.path.join(self.home, "config.toml"))                # the context's own, with its policies, made by it
        api = client.SocketAgentAPI(self.home, {}, live_updates=False)
        self.addCleanup(api.shutdown)
        self.assertEqual(api.make_group("work")["group"], "work")          # what `ag new work` does, in the daemon
        self.assertTrue(os.path.isfile(os.path.join(self.home, "groups", "work" + ".toml")))
        self.assertFalse(os.path.exists(ran), "the decoy ran")

    def test_a_daemon_started_in_a_checkout_of_another_ag_imports_nothing_of_it(self):
        """Started from a folder holding another ag's packages -- `lighthouse start` in a checkout of actor-gatherer's --
        the daemon imports none of them (-P: its working directory not on its path; client.py's `start_daemon`), and
        finds Lighthouse's on its PYTHONPATH, as the agents it runs do."""
        other = os.path.join(self.tmp.name, "other")
        imported = os.path.join(self.tmp.name, "imported.log")
        for package in ("ag", "harness_kit"):
            os.makedirs(os.path.join(other, package))
            with open(os.path.join(other, package, "__init__.py"), "w") as fh:
                fh.write(f"open({imported!r}, 'a').write(__file__ + '\\n')\nraise ImportError('another ag')\n")
        env = mock.patch.dict(os.environ, {"LIGHTHOUSE_HOME": self.home})
        env.start()
        self.addCleanup(env.stop)
        os.remove(os.path.join(self.home, "config.toml"))                # the context's own, with its policies, made by it
        was = os.getcwd()
        os.chdir(other)                                                   # the daemon started here, in this folder
        try:
            api = client.SocketAgentAPI(self.home, {}, live_updates=False)
        finally:
            os.chdir(was)
        self.addCleanup(api.shutdown)
        self.assertEqual(api.sessions(), [])
        self.assertEqual(api.make_group("work")["group"], "work")          # its ag too
        self.assertFalse(os.path.exists(imported), "the daemon imported the other ag's packages")


class LongHomeTest(DaemonBase):
    """A home whose path is too long for a socket's (AF_UNIX: 104 bytes on macOS): its daemon's socket in the temporary
    folder, named by the home's real path (wire.py's `paths`), where the daemon listens and its applications reach it --
    and the daemon still stops once its home is removed (its lock gone with it)."""

    def setUp(self):
        super().setUp()
        self.folder = os.path.join(self.tmp.name, "f" * 120)
        os.makedirs(self.folder)
        home = os.path.join(self.folder, "home")
        shutil.move(self.home, home)
        self.home = home
        self.env.update(LIGHTHOUSE_HOME=home)

    def test_a_home_at_a_long_path_starts_its_daemon_and_its_clients_reach_it(self):
        where = wire.paths(self.home)
        self.assertEqual(os.path.dirname(where["socket"]), tempfile.gettempdir())
        self.assertLess(len(os.fsencode(where["socket"])), wire.SOCKET_MAX)
        self.assertEqual((where["lock"], where["pid"]), (f"{self.home}/run/agents.lock", f"{self.home}/run/agents.pid"))
        short = os.path.join(self.tmp.name, "short")
        os.symlink(self.folder, short)                      # another spelling of the home: the same socket
        self.assertEqual(wire.paths(os.path.join(short, "home"))["socket"], where["socket"])

        with mock.patch.dict(os.environ, {"LIGHTHOUSE_HOME": self.home, "LIGHTHOUSE_STUB_HARNESS": self.env["LIGHTHOUSE_STUB_HARNESS"]}):
            first = client.SocketAgentAPI(self.home, {}, live_updates=False)      # a client: it starts the daemon
            self.addCleanup(first.shutdown)
            daemon = wire.running(self.home)
            self.assertIsNotNone(daemon)
            self.assertTrue(os.path.exists(where["socket"]))
            self.assertFalse(os.path.exists(os.path.join(self.home, "run", "lighthouse.sock")))   # too long: in the temporary folder
            self.assertEqual(first.sessions(), [])                                         # reached
            api = client.SocketAgentAPI(os.path.join(short, "home"), {}, live_updates=False, start=False)
            try:                                            # another, by the other spelling: the same daemon
                self.assertEqual(api._attached[id(api._client)]["pid"], daemon)
                self.assertEqual(api.sessions(), [])
            finally:
                api.shutdown()

        shutil.rmtree(self.home)                            # its home removed: the daemon stops, its socket gone
        self.until(lambda: not _alive(daemon), what="the daemon to stop")
        self.assertFalse(os.path.exists(where["socket"]))


class OneDaemonTest(DaemonBase):
    def test_two_daemons_never_run_for_one_home(self):
        runs = [subprocess.Popen([PYTHON, "-m", "lighthouse.agents.service", "--home", self.home, "--no-live-updates"],
                                 env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, text=True) for _ in range(3)]
        self.platforms += runs                     # (ended with the test, as its platforms are)
        self.until(lambda: wire.running(self.home), what="a daemon")
        self.until(lambda: sum(p.poll() is not None for p in runs) == 2, what="the others to end")
        time.sleep(0.5)
        ended = [p for p in runs if p.poll() is not None]
        kept = [p for p in runs if p.poll() is None]
        self.assertEqual((len(ended), [p.pid for p in kept]), (2, [wire.running(self.home)]))
        for p in ended:
            self.assertEqual(p.returncode, wire.ALREADY_RUNS)
            self.assertIn(f"one runs already for {self.home} (pid {kept[0].pid})", p.stdout.read())
        self.assertEqual(wire.stop(self.home), kept[0].pid)
        self.assertEqual(kept[0].wait(30), 0)

    def test_two_platforms_starting_at_once_share_one_daemon(self):
        env = mock.patch.dict(os.environ, {"LIGHTHOUSE_HOME": self.home, "LIGHTHOUSE_STUB_HARNESS": self.env["LIGHTHOUSE_STUB_HARNESS"]})
        env.start()
        self.addCleanup(env.stop)
        made, failed = [], []

        def connect():
            try:
                made.append(client.SocketAgentAPI(self.home, {}, live_updates=False))
            except Exception as exc:  # noqa: BLE001
                failed.append(exc)
        threads = [threading.Thread(target=connect) for _ in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(60)
        self.assertEqual(failed, [])
        for api in made:
            self.addCleanup(api.shutdown)
        self.assertEqual({api._attached[id(api._client)]["pid"] for api in made}, {wire.running(self.home)})
        self.assertEqual(self.daemon_log().count("started on"), 1, self.daemon_log())

    def test_one_started_beside_a_running_daemon_gives_way_at_once(self):
        """A daemon started while another runs -- its lock held, its pid file naming a process that runs -- does not
        wait for the lock: it would take it as the other stopped, and run on after a `--stop`. One whose pid file
        names none that runs waits, and takes the lock once it is free."""
        where = wire.paths(self.home)
        other = subprocess.Popen([PYTHON, "-c", "import time; time.sleep(60)"])
        self.addCleanup(other.wait)
        self.addCleanup(other.kill)
        held = os.open(where["lock"], os.O_RDWR | os.O_CREAT, 0o600)
        self.addCleanup(os.close, held)
        clock = mock.Mock(wraps=time)
        clock.sleep = lambda seconds: fcntl.flock(held, fcntl.LOCK_UN)     # the other stops while it waits
        for pid, takes in ((other.pid, False), (2 ** 22 + 1, True)):          # (no process has that pid)
            with open(where["pid"], "w") as fh:
                json.dump({"pid": pid}, fh)
            fcntl.flock(held, fcntl.LOCK_EX)
            with mock.patch.object(agent_daemon, "time", clock):
                got = agent_daemon._locked(where["lock"], where["pid"])
            self.assertEqual(got is not None, takes, pid)
            if got is not None:
                os.close(got)

    def test_a_tests_daemon_stops_once_its_last_platform_is_killed(self):
        """LIGHTHOUSE_DAEMON_STOPS_WITH_PLATFORM's daemon (the tests'): stopped once no platform has been connected for
        a moment, even one killed without saying it leaves -- as the browser tests' server is. (Its platform here: a
        process of the agent layer's client, which starts the daemon as it connects.)"""
        code = ("import sys, time; from lighthouse.agents.service import client; "
                "client.SocketAgentAPI(sys.argv[1], {}, live_updates=False); print('connected', flush=True); "
                "time.sleep(120)")
        proc = subprocess.Popen([PYTHON, "-c", code, self.home], env={**self.env, client.STOPS_WITH_PLATFORM: "1"},
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self.platforms.append(proc)
        self.assertEqual(proc.stdout.readline().strip(), "connected")
        pid = self.until(lambda: wire.running(self.home), 20, "the daemon")
        proc.kill()                                         # no atexit, no `leave`
        proc.wait(10)
        self.until(lambda: not _alive(pid), agent_daemon.ALONE_GRACE + 20, "the daemon to stop")
        self.assertIn("no platform connected for", self.daemon_log())

    def test_stop_with_none_running_says_so(self):
        got = subprocess.run([PYTHON, "-m", "lighthouse.agents.service", "--home", self.home, "--stop"], env=self.env,
                             capture_output=True, text=True, timeout=30)
        self.assertEqual((got.returncode, got.stderr.strip()), (0, f"agent daemon: none runs for {self.home}"))


class ProtocolTest(DaemonBase):
    def start_daemon(self, version=None):
        code = "import sys; from lighthouse.agents.service import process as daemon; sys.exit(daemon.main(sys.argv[1:]))"
        if version is not None:
            code = (f"from lighthouse.agents.protocols import declared; declared.interface().version = {version!r}; "
                    + code)
        proc = subprocess.Popen([PYTHON, "-c", code, "--home", self.home, "--no-live-updates"], env=self.env,
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.platforms.append(proc)
        self.until(lambda: os.path.exists(wire.paths(self.home)["socket"]) and wire.running(self.home),
                   what="the daemon")
        return proc

    def test_a_platform_refuses_a_daemon_of_another_protocol_and_says_how_to_go_on(self):
        other = f"{int(agent_api.VERSION.split('.')[0]) + 1}.0"
        self.start_daemon(version=other)
        with self.assertRaises(client.Mismatch) as refused:
            client.SocketAgentAPI(self.home, {}, live_updates=False)
        said = str(refused.exception)
        self.assertIn(f"agent_api {other}, its client speaks {agent_api.VERSION}", said)
        self.assertIn("they refuse each other", said)
        self.assertIn("--stop", said)

    def test_a_daemon_refuses_a_platform_of_another_protocol(self):
        self.start_daemon()
        newer = f"{int(agent_api.VERSION.split('.')[0]) + 1}.0"
        with mock.patch.object(agent_api, "VERSION", newer):
            with self.assertRaisesRegex(client.Mismatch, f"its client speaks {newer}: they refuse each other"):
                client.SocketAgentAPI(self.home, {}, live_updates=False)

    def test_the_platform_refuses_a_daemon_of_another_protocol_even_when_it_does_not_refuse(self):
        path = wire.paths(self.home)["socket"]
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        listener.bind(path)
        listener.listen(1)
        self.addCleanup(listener.close)

        def answer():
            sock, _ = listener.accept()
            with sock:
                header = json.loads(sock.makefile("rb").readline())
                body = json.dumps({"protocol": 1, "interface": "agent_api", "version": "1.0", "pid": 1}).encode()
                sock.sendall(json.dumps({"id": header["id"], "bytes": len(body)}).encode() + b"\n" + body)
                sock.recv(1)                            # until the platform leaves
        threading.Thread(target=answer, daemon=True).start()
        with self.assertRaisesRegex(client.Mismatch, "serves agent_api 1.0, its client speaks"):
            client.SocketAgentAPI(self.home, {}, live_updates=False, start=False)


class _Application:
    """An application's side, as the daemon calls it back: what it was told, in order."""

    def __init__(self):
        self.told, self.titles = [], {}

    def group_titles(self):
        return dict(self.titles)

    def give_title(self, group, title):
        self.told.append(("give_title", group, title))
        self.titles[group] = title

    def saved(self, group):
        return {}

    def save(self, group, agent):
        self.told.append(("save", group, agent))

    def unsave(self, group, agent):
        self.told.append(("unsave", group, agent))

    def tasks(self, group):
        return {"tasks": [], "tasked": {}}

    def runs_apps(self):
        return True

    def apps(self):
        return {"notes": App(name="notes", label="Notes", starts_agent=False)}

    def app_instances(self, group):
        return [AppInstance(id="i1", app="notes", title="", directory=None, shown="Notes i1", used_by="every agent",
                            one_per_group=True)]

    def start_app_agent(self, app, group, cwd, harness, model, name):
        raise Refused(f"{app} starts no agent")

    def groups_changed(self, change):
        self.told.append(("groups_changed", change))

    def agent_discarded(self, group, agent):
        self.told.append(("agent_discarded", group, agent))

    def agent_closed(self, group, agent):
        self.told.append(("agent_closed", group, agent))


class ModeTest(unittest.TestCase):
    def test_the_variable_over_the_default(self):
        with mock.patch.dict(os.environ, {client.ENV: ""}):
            self.assertEqual(client.mode(), client.IN_PROCESS)                 # a Server made as the tests make them
            self.assertEqual(client.mode(client.SOCKET), client.SOCKET)        # the platform's own process
        for said in (client.IN_PROCESS, client.LOOPBACK, client.SOCKET):
            with mock.patch.dict(os.environ, {client.ENV: said.upper()}):
                self.assertEqual(client.mode(client.SOCKET), said)
        with mock.patch.dict(os.environ, {client.ENV: "daemon"}), self.assertRaisesRegex(ValueError, "one of"):
            client.mode()


class _Contributions:
    def __init__(self):
        self.tell = None

    def launch(self, s):                                # its own name for the session: handed on by position
        return Contributions(tools=[ToolServer("ag-apps", f"http://x/mcp/{s['session_id']}")], instructions="hi")

    def listed(self, s, server):
        raise AssertionError("over the socket the daemon answers `listed` itself")

    def tell_through(self, tell):
        self.tell = tell


class _Hub:
    def __init__(self):
        self.rung = []

    def ring(self, group, agent=None, what=""):
        self.rung.append((group, what))


class _Local:
    """The agent side, as much of it as the daemon's connections ask here."""

    def __init__(self):
        self.parts = type("Parts", (), {"hub": _Hub()})()
        self.served_at = None

    def _version(self):
        return 7

    def serve_at(self, url):
        self.served_at = url

    def sessions(self):
        return [{"session_id": "a1"}]

    def insert(self, group, events, *, agent=None, properties=None, types=()):
        self.inserted = (group, events, types)
        return 8


class _Served(unittest.TestCase):
    """A daemon of a fake agent side, served on a socket of the test's, and applications connected to it as client.py
    connects them."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="ag-daemon-")
        self.said = []
        said = mock.patch.object(agent_daemon, "say", self.said.append)    # its log
        said.start()
        self.addCleanup(said.stop)
        self.daemon = agent_daemon.Daemon(self.tmp.name)
        self.daemon.local = _Local()
        self.application = agent_daemon.Remote(self.daemon, "application")
        self.contributions = agent_daemon.RemoteContributions(self.daemon, "contributions")
        self.path = os.path.join(self.tmp.name, "a.sock")
        self.server = rpc.serve(self.path, self.daemon._interface(), self.daemon._handlers(), check_args=False)
        self.links = []
        self.addCleanup(self._clean)

    def _clean(self):
        for link in self.links:
            link.close()
        self.server.stop(1.0)
        self.tmp.cleanup()

    def connect(self, application=None, contributions=None):
        """An application connected to the daemon, as client.py connects (its hello naming its services, then
        `attach`): its rpc client."""
        services = {**({"application": application} if application else {}),
                    **({"contributions": contributions} if contributions else {})}
        link = rpc.Client(self.path, interface=agent_api.INTERFACE, version=agent_api.VERSION, caller="platform",
                          hello={"side": "application", "services": sorted(services)},
                          handlers=client.handlers_for(services), timeout=10.0, reconnect=False, name="test-app")
        if contributions is not None:
            contributions.tell_through(lambda call, **args: getattr(agent_api.Client(link), call)(**args))
        self.links.append(link)
        attached = link.call("attach", {})
        self.assertEqual(attached["version"], 7)
        return link

    def call(self, link, op, args=None):
        """`op` over `link`, its error the agent layer's (as client.py makes it)."""
        try:
            return link.call(op, args or {})
        except rpc.Error as exc:
            raise client.agent_error(exc) from None


class CallsBackTest(_Served):
    """What the daemon calls back of the application, as it is connected, and as it is not (callbacks.py)."""

    def test_with_no_application_reads_answer_as_last_seen_writes_wait_and_a_start_is_refused(self):
        self.assertEqual(self.application.group_titles(), {})             # never seen: as with none
        self.assertEqual(self.application.tasks("g"), {"tasks": [], "tasked": {}})
        self.assertFalse(self.application.runs_apps())
        with self.assertRaisesRegex(Refused, "no application is connected"):
            self.application.start_app_agent("docwriter", "g", "/w", "claude", None, None)
        self.assertIsNone(self.application.give_title("g", "Green"))          # queued, in order
        moved = AgentsMoved(source="g", group="h", items=("a1", "app:i1"), agents=("a1",), apps=("i1",),
                            replaced={"i2": "i3"})
        self.application.groups_changed(moved)
        self.assertEqual(len(self.daemon.queued), 2)
        app = _Application()
        link = self.connect(app)                         # told before it is ready, as it was made, in order
        self.assertEqual(app.told, [("give_title", "g", "Green"), ("groups_changed", moved)])
        self.assertEqual(self.daemon.queued, [])
        self.assertIn((None, "list"), self.daemon.local.parts.hub.rung)      # its pages read their home again
        self.assertEqual(self.application.group_titles(), {"g": "Green"})     # connected: asked
        self.assertTrue(self.application.runs_apps())
        self.assertEqual(self.application.apps()["notes"].label, "Notes")
        self.assertEqual(self.application.app_instances("g")[0].one_per_group, True)
        self.application.groups_changed(GroupMade(group="h", title="Hue"))   # told at once now
        self.assertEqual(app.told[-1], ("groups_changed", GroupMade(group="h", title="Hue")))
        with self.assertRaisesRegex(Refused, "docwriter starts no agent"):  # its refusal, the agent layer's
            self.application.start_app_agent("docwriter", "g", "/w", "claude", None, None)
        link.close()                                    # the platform stopped
        self.until_gone()
        self.assertEqual(self.application.group_titles(), {"g": "Green"})     # gone: as last seen
        self.assertTrue(self.application.runs_apps())
        self.assertEqual(self.application.app_instances("g")[0].id, "i1")
        self.assertEqual(self.application.saved("other"), {})                 # never asked of it: as with none

    def until_gone(self):
        end = time.time() + 10
        while self.daemon.applications and time.time() < end:
            time.sleep(0.02)
        self.assertEqual(self.daemon.applications, [])

    def test_contributions_launch_is_asked_and_listed_is_told(self):
        self.assertEqual(self.contributions.launch({"session_id": "a1"}), Contributions())   # none: given nothing
        given = _Contributions()
        link = self.connect(_Application(), given)
        got = self.contributions.launch({"session_id": "a1"})
        self.assertEqual(got.tools, [ToolServer("ag-apps", "http://x/mcp/a1")])
        self.assertIsNone(self.contributions.listed({"session_id": "a1"}, got.tools[0]))
        given.tell("listed", url="http://x/mcp/a1", at=123.5)              # its server listed its tools
        end = time.time() + 5
        while self.contributions.listed({}, got.tools[0]) is None and time.time() < end:
            time.sleep(0.02)
        self.assertEqual(self.contributions.listed({}, got.tools[0]), 123.5)
        link.close()
        self.until_gone()
        self.assertEqual(self.contributions.listed({}, got.tools[0]), 123.5)   # kept, the application gone
        self.assertEqual(self.contributions.launch({"session_id": "a2"}), Contributions())
        self.assertIn("contributions.launch: no application connected: as with none", self.said)


    def test_agentapi_over_the_link_and_what_the_daemon_answers_itself(self):
        link = self.connect(_Application())
        self.assertEqual(self.call(link, "sessions"), [{"session_id": "a1"}])
        self.assertIsNone(self.call(link, "start_watching"))                       # watching since it started
        with self.assertRaisesRegex(Refused, "stops with SIGTERM"):
            self.call(link, "shutdown")
        with self.assertRaisesRegex(AgentAPIError, "no op 'insert'"):             # step 19: the platform writes
            self.call(link, "insert", {"group": "g", "events": [], "types": []})  # to the log service itself
        self.call(link, "serve_at", {"url": "http://127.0.0.1:4999"})
        self.assertEqual(self.daemon.local.served_at, "http://127.0.0.1:4999")
        self.assertEqual(self.call(link, "leave"), 0)                             # no other left: it is no longer
        self.assertEqual(self.daemon.applications, [])                            # called back
        with self.assertRaisesRegex(AgentAPIError, "no op 'nope'"):
            self.call(link, "nope")
        with self.assertRaisesRegex(AgentAPIError, "takes no wrong"):           # its arguments' names checked
            self.call(link, "sessions", {"wrong": 1})


class _Answers(_Local):
    """The agent side answering as the socket's tests want: errors of each kind, a feed, keys JSON would make text."""

    def __init__(self):
        super().__init__()
        self.served = {}

    def session(self, agent):
        raise NotFound("no such agent", {"agent": agent})

    def sessions(self):
        raise KeyError("rows")

    def scopes(self):
        return {1: "x"}

    def rings(self, since=None):
        def forever():
            n = 0
            while True:
                self.served["at"] = n
                yield Ring(v=n)
                n += 1
                time.sleep(0.01)
        return forever()


class SocketTest(_Served):
    """What crosses the agent service's socket, its values and errors as the agent layer's (service/process.py's
    `_call`, client.py's `agent_error`): errors by their kind, a feed item by item until it is cancelled, a lost
    connection."""

    def setUp(self):
        super().setUp()
        self.daemon.local = _Answers()

    def test_errors_come_back_as_their_kind_with_their_details(self):
        link = self.connect()
        with self.assertRaises(NotFound) as caught:
            self.call(link, "session", {"agent": "a9"})
        self.assertEqual(caught.exception.details, {"agent": "a9"})
        with self.assertRaises(AgentAPIError) as caught:
            self.call(link, "sessions")
        self.assertEqual((type(caught.exception), str(caught.exception), caught.exception.details),
                         (AgentAPIError, "'rows'", {}))
        with self.assertRaisesRegex(AgentAPIError, "not text"):
            self.call(link, "scopes")

    def test_a_feed_comes_item_by_item_and_stops_when_cancelled(self):
        link = self.connect()
        feed = link.call("rings", {"since": None})
        self.assertEqual([typed(Ring, next(feed)) for _ in range(3)], [Ring(v=0), Ring(v=1), Ring(v=2)])
        feed.close()
        time.sleep(0.2)
        at = self.daemon.local.served["at"]
        time.sleep(0.2)
        self.assertEqual(self.daemon.local.served["at"], at, "cancelled: no more served")

    def test_what_waits_is_lost_with_the_connection(self):
        link = self.connect()
        feed = link.call("rings", {"since": None})
        next(feed)
        self.server.stop(0.1)
        with self.assertRaises(client.Lost):
            try:
                for _ in feed:
                    pass
            except rpc.Error as exc:
                raise client.agent_error(exc) from None

    def test_the_group_changes_go_tagged_and_come_back_as_themselves(self):
        moved = AgentsMoved(source="g", group="h", items=("a1",), agents=("a1",), apps=(), replaced={"i": "j"})
        sent = json.loads(json.dumps(plain(moved)))
        self.assertEqual(sent["tag"], "agents_moved")
        self.assertEqual(typed(GroupChange, sent), moved)
        self.assertEqual(typed(GroupChange, plain(GroupMade(group="g", title="T"))), GroupMade(group="g", title="T"))


class _Actors(_Local):
    """The agent side's `lighthouse actors` calls, each saying whom it was asked as (callers.py's `asker`)."""

    def actors_list(self, *, all=False, actor=None):
        return {"gatherer": "g", "you": callers.asker(actor), "node": None, "actors": [], "over": [], "closed": 0}

    def actors_show(self, ref, *, actor=None):
        return {"id": ref, "channel": ref, "you": callers.asker(actor) == ref}


class CallersTest(_Served):
    """Who calls the agent service (agent_api.json's `callers`, callers.py): the platform, every call, naming whom it
    asks as; (37.3c, AgentAPI 11.0) an agent's hello -- a `lighthouse actors` of before -- refused, told to update."""

    def setUp(self):
        super().setUp()
        self.daemon.local = _Actors()
        self.server.stop(0.2)                                   # served as the agent service serves (`_server`)
        self.server = self.daemon._server(self.path)

    def as_agent(self, said="agent:a1"):
        link = rpc.Client(self.path, interface=agent_api.INTERFACE, version=agent_api.VERSION, caller=said,
                          timeout=10.0, reconnect=False, name="test-agent")
        self.links.append(link)
        return agent_api.Client(link)

    def test_an_agent_s_hello_is_refused_told_to_update(self):
        with self.assertRaisesRegex(rpc.Refused, "update Lighthouse where this command runs"):
            self.as_agent()

    def test_the_platform_names_whom_it_asks_as(self):
        link = self.connect()
        self.assertEqual(link.call("actors_list", {"actor": "a2"})["you"], "a2")
        with self.assertRaisesRegex(AgentAPIError, "which agent asks"):
            self.call(link, "actors_list", {})

    def test_a_hello_that_names_another_caller_is_refused_and_one_that_names_none_may_only_ask_if_it_answers(self):
        for said, why in (("agent:", "update Lighthouse"), ("agent:a b", "update Lighthouse"),
                          ("someone", "answers the platform, not someone")):
            with self.subTest(said), self.assertRaisesRegex(rpc.Refused, why):
                self.as_agent(said)
        anyone = self.as_agent(None)                          # (core/services' `ensure`, `lighthouse status`: a ping)
        self.assertTrue(anyone.rpc.ping()["pong"])
        with self.assertRaisesRegex(rpc.Refused, "actors_list is not for this caller to make"):
            anyone.actors_list()
        self.assertIsNotNone(rpc.ping(self.path))


class InterfacesTest(unittest.TestCase):
    def test_every_call_back_has_a_rule_with_no_application(self):
        rules = {callbacks.QUEUE, callbacks.LAST, callbacks.NOTHING, callbacks.REFUSE, callbacks.DAEMON}
        for name, service in callbacks.SERVICES.items():
            with self.subTest(name):
                self.assertEqual(sorted(service.away), sorted(callbacks.calls(name)))
                self.assertLessEqual(set(service.away.values()), rules)
        self.assertEqual(callbacks.SERVICES["contributions"].away["listed"], callbacks.DAEMON)   # of what it was told


class LaunchOwnerTest(unittest.TestCase):
    """A launch on another Lighthouse waits for the new session's owner before its first message is sent; where it is
    not seen, the refusal says which of the two it was."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.daemon = agent_daemon.Daemon(self.tmp.name)

    def refused(self, owner):
        from lighthouse.agents.execution.runtime import agents, instances
        with mock.patch.object(agents, "instance_of", return_value=owner), \
                mock.patch.object(instances, "get", return_value={"name": "vm-full"}), \
                mock.patch.object(agent_daemon, "LAUNCH_READY", 0.05):
            with self.assertRaises(rpc.Error) as caught:
                self.daemon._wait_for_launch_owner("c1", "target-id")
        self.assertEqual(caught.exception.kind, "launch_pending")
        return caught.exception.message

    def test_the_owner_seen_lets_the_first_message_go(self):
        from lighthouse.agents.execution.runtime import agents
        with mock.patch.object(agents, "instance_of", return_value="target-id"):
            self.daemon._wait_for_launch_owner("c1", "target-id")

    def test_a_record_not_uploaded_yet_is_said_so(self):
        said = self.refused(None)
        self.assertIn("vm-full created agent c1, but its record has not reached the server yet", said)

    def test_a_record_of_another_lighthouse_is_said_so(self):
        self.assertIn("the server records it as another Lighthouse's", self.refused("someone-else"))


if __name__ == "__main__":
    unittest.main()
