"""A split home's server role (DESIGN.md, step 42; lighthouse/cli/server.py, supervised.py): the services declared by a
home's role -- a server's folder the log service and db-watch, an instance the rest, a whole home all six, as before --
and, against real supervisors on a scratch split home (no platform: no Node), `lighthouse server start / status / stop`,
each refusal, `lighthouse restart --log --db-watch` on an instance made by its server's supervisor, `lighthouse status` on an
instance showing its server, and `lighthouse stop --all` on it leaving the server running. `lighthouse start` on an instance
starts its server first (its supervisor and the rest mocked: the platform's own reads of the split are part B's). Each
test's supervisors end with it, their process groups killed."""

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.cli import server, supervised  # noqa: E402
from lighthouse.core import home as homes, services  # noqa: E402
from lighthouse.core.clients import log as log_client, supervisor as sv  # noqa: E402

ENV = {k: v for k, v in os.environ.items() if not k.startswith(("LIGHTHOUSE_", "AG_")) and k != "PYTHONPATH"}
SIX = ["log", "db-watch", "machines", "agents", "context", "web"]


def until(test, wait=20.0):
    end = time.time() + wait
    while time.time() < end:
        got = test()
        if got:
            return got
        time.sleep(0.05)
    return test()



class StatusOfACopy(unittest.TestCase):
    """(step 45, R3) A copied home's status: its data folder a copy, kept by the home's own copy service (its "log")
    -- never told to start with `lighthouse server start`, which refuses a copy's folder."""

    def test_a_copy_s_folder_names_the_command_that_starts_it(self):
        folder = tempfile.mkdtemp(prefix="gx-copy-")
        self.addCleanup(shutil.rmtree, folder, True)
        with open(os.path.join(folder, homes.ROLE_FILE), "w") as fh:
            json.dump({"role": homes.COPY_ROLE, "server": "/srv/lh", "copy": "c1"}, fh)
        self.assertEqual(server.lines(folder), [f"server:        {folder}  (a copy of /srv/lh's data: its copy service "
                                                f"is the home's own log, which `lighthouse start` starts)"])
        os.remove(os.path.join(folder, homes.ROLE_FILE))                # (any other folder: as before)
        self.assertEqual(server.lines(folder)[0], f"server:        {folder}  (not running: lighthouse server start)")

class Split(unittest.TestCase):
    """A scratch home split: the instance `home` (data.json) and its server's folder `folder` (role.json)."""

    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="gx-srv-"))      # (short: the sockets are in the folders)
        self.home = os.path.join(self.tmp, "h")
        self.folder = os.path.join(self.tmp, "h-server")
        os.makedirs(self.home)
        homes.mark_server(self.folder)
        homes.point_data(self.home, self.folder)
        self.env = dict(ENV, PYTHONPATH=ROOT)
        self.supervisors = []

    def tearDown(self):
        for proc in self.supervisors:                               # (its standard input closed: it ends everything)
            try:
                proc.stdin.close()
                proc.wait(20)
            except (OSError, subprocess.TimeoutExpired):
                pass
        for folder in (self.home, self.folder):
            pid = sv.running(folder)
            if pid and pid > 0:
                try:
                    os.killpg(pid, signal.SIGKILL)                  # (each supervisor a session, a group, of its own)
                except OSError:
                    pass
        for proc in self.supervisors:
            if proc.poll() is None:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except OSError:
                    pass
                proc.wait()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def lighthouse(self, *args, home=None):
        return subprocess.run([sys.executable, "-P", "-m", "lighthouse.cli", "--home", home or self.home, *args],
                              cwd=self.tmp, capture_output=True, text=True, timeout=180, env=self.env)

    def held(self, folder):
        client = sv.connect(folder)
        try:
            return {p["name"]: p for p in client.list()}
        finally:
            client.close()


class ForegroundTest(Split):
    def foreground(self):
        proc = subprocess.Popen([sys.executable, "-P", "-m", "lighthouse.cli", "--home", self.home, "server", "run"],
                                cwd=self.tmp, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                text=True, env=self.env)

        def cleanup():
            if proc.poll() is None:
                proc.terminate()
            proc.communicate(timeout=30)

        self.addCleanup(cleanup)
        self.assertTrue(until(lambda: server.runs(self.folder) or proc.poll() is not None))
        self.assertIsNone(proc.poll(), f"server run exited with {proc.returncode}")
        return proc

    def test_owns_only_the_data_supervisor_until_terminated(self):
        client = sv.start(self.home, watch_stdin=True, env=dict(self.env, LIGHTHOUSE_HOME=self.home))
        self.supervisors.append(client)
        first = self.foreground()
        data_pid = sv.running(self.folder)
        self.assertIsNotNone(data_pid)
        self.assertNotEqual(data_pid, client.pid)

        duplicate = self.lighthouse("server", "run")
        self.assertEqual(duplicate.returncode, 1, duplicate.stderr)
        self.assertIn("already runs", duplicate.stderr)

        first.terminate()
        self.assertEqual(first.wait(timeout=30), 0)
        self.assertIsNone(sv.running(self.folder))
        self.assertEqual(sv.running(self.home), client.pid)

        second = self.foreground()
        self.assertNotEqual(sv.running(self.folder), data_pid)
        self.assertTrue(server.stop(self.folder, wait=15))
        self.assertEqual(second.wait(timeout=30), 1)
        self.assertEqual(sv.running(self.home), client.pid)


class DeclaredTest(Split):
    def test_the_services_by_the_homes_role(self):
        whole = os.path.join(self.tmp, "w")
        os.makedirs(whole)
        self.assertEqual([s.name for s in supervised.declared(whole)], SIX)            # (as before the split)
        self.assertEqual([s.name for s in supervised.declared(self.home)], SIX[2:])
        self.assertEqual([s.name for s in supervised.declared(self.folder)], [*SIX[:2], "router"])   # (step 43)
        self.assertEqual([s.name for s in supervised.outside(self.home)], SIX[:2])
        self.assertEqual(supervised.outside(whole), [])
        self.assertEqual(supervised.outside(self.folder), [])
        # the instance's needs met by its server's: in the order of their needs, the log service waited for elsewhere
        own = supervised.declared(self.home)
        with self.assertRaises(ValueError):
            services.in_order(own)                                  # (agents and context need log: not declared)
        self.assertEqual([s.name for s in services.in_order(own, supervised.outside(self.home))], SIX[2:])
        # the server's sockets found from the instance where the server listens; its services run --home <folder>
        log, watch = supervised.server_declared()
        self.assertEqual(services.service_socket(self.home, log), homes.log_socket(self.home))
        self.assertEqual(services.service_socket(self.home, log), homes.socket_path(self.folder, "log.sock"))
        self.assertEqual(services.service_socket(self.home, watch), homes.socket_path(self.folder, "db-watch.sock"))
        made = services.spec(log, self.folder, self.env, self.folder)
        at = made["argv"].index("--home")
        self.assertEqual(made["argv"][at:at + 4], ["--home", self.folder, "--socket", homes.log_socket(self.home)])
        self.assertEqual(made["log"], os.path.join(self.folder, "logs", "log-service.log"))
        # a whole home's, where they were
        self.assertEqual(services.service_socket(whole, log), homes.socket_path(whole, "log.sock"))

    def test_a_server_runs_its_machines_service_only_while_it_lists_an_instance_on_another_machine(self):
        """(step 45, R1) `server-machines`: the machines service's code, run by the server's supervisor while its
        machines.json lists a Lighthouse instance on another machine -- not for a machine of another kind, and nothing
        made by looking (no machines.json, no lock)."""
        from lighthouse.core.machines import store
        from lighthouse.core.restarts import ON_SERVER, ORDER
        server_three = [*SIX[:2], "router"]
        self.assertEqual([s.name for s in supervised.declared(self.folder)], server_three)
        self.assertEqual(os.listdir(self.folder), [homes.ROLE_FILE])
        store.add(self.folder, "box", ["ssh", "box", "python3"])
        self.assertEqual([s.name for s in supervised.declared(self.folder)], server_three)
        store.add(self.folder, "vm", ["ssh", "vm", "python3"], "~/.lighthouse-vm", instance=True)
        got = supervised.declared(self.folder)
        self.assertEqual([s.name for s in got], [*server_three, "server-machines"])
        made = services.spec(got[-1], self.folder, self.env, self.folder)
        at = made["argv"].index("--home")
        self.assertEqual(made["argv"][at - 1], "lighthouse.core.machines.service")
        self.assertEqual(made["argv"][at:at + 4], ["--home", self.folder, "--socket",
                                                   homes.machines_socket(self.folder)])
        self.assertEqual([s.name for s in supervised.declared(self.home)], SIX[2:])     # (the instance's: as before)
        self.assertEqual(supervised.outside(self.home), supervised.server_declared())
        self.assertIn("server-machines", ON_SERVER)
        self.assertEqual(ORDER[:5], ("log", "db-watch", "router", "server-machines", "machines"))
        store.remove(self.folder, "vm")
        self.assertEqual([s.name for s in supervised.declared(self.folder)], server_three)


class ServerCommandTest(Split):
    def test_start_status_and_stop(self):
        got = self.lighthouse("server", "start")
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertIn(f"the server at {self.folder}: started log, db-watch, router", got.stderr)
        pid = sv.running(self.folder)
        self.assertTrue(pid and pid > 0)
        self.assertIsNone(sv.running(self.home))                    # (the instance's supervisor: not the server's)
        held = self.held(self.folder)
        self.assertEqual({n for n in held}, {"log", "db-watch", "router"})
        for name in ("log", "db-watch", "router"):
            argv = subprocess.run(["ps", "-o", "command=", "-p", str(held[name]["pid"])], capture_output=True,
                                  text=True).stdout.split()
            self.assertEqual(argv[argv.index("--home") + 1], self.folder)
        self.assertTrue(log_client.ping(homes.log_socket(self.home)))      # (the instance finds it in its data folder)
        self.assertTrue(os.path.exists(homes.db_socket(self.home)))
        self.assertTrue(server.runs(self.folder))

        got = self.lighthouse("server", "status")
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertIn(f"server:        {self.folder}  (supervisor pid {pid})", got.stdout)
        self.assertRegex(got.stdout, r"log service:\s+log  pid \d+  running")
        self.assertRegex(got.stdout, r"db-watch:\s+db-watch  pid \d+  running")
        self.assertRegex(got.stdout, r"router:\s+router  pid \d+  running")

        got = self.lighthouse("server", "start")                       # (it runs: nothing started again)
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertIn("the server runs at", got.stderr)
        self.assertEqual(self.held(self.folder)["log"]["pid"], held["log"]["pid"])

        got = self.lighthouse("server", "stop")
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertIn(f"stopped the server at {self.folder}", got.stderr)
        self.assertIsNone(sv.running(self.folder))
        got = self.lighthouse("server", "status")
        self.assertEqual(got.returncode, 1)
        self.assertIn("not running: lighthouse server start", got.stdout)
        got = self.lighthouse("server", "stop")
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertIn("no server runs at", got.stderr)

    def test_a_folder_named_is_the_one_and_part_ds_functions(self):
        other = os.path.join(self.tmp, "o")
        homes.mark_server(other)
        got = self.lighthouse("server", "start", "--folder", other, home=os.path.join(self.tmp, "w"))
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertTrue(server.runs(other))
        self.assertFalse(server.runs(self.folder))
        self.assertTrue(server.stop(other))
        self.assertFalse(server.runs(other))
        got = server.start(self.folder)                             # (what `lighthouse server split` calls)
        self.assertEqual([(e.service, e.started, e.answers) for e in got],
                         [("log", True, True), ("db-watch", True, True), ("router", True, True)])
        self.assertTrue(server.runs(self.folder))
        self.assertTrue(server.stop(self.folder))
        self.assertTrue(server.stop(self.folder))                   # (none runs: stopped already)

    def test_a_restart_starts_what_the_server_runs_now_and_did_not(self):
        """(step 43) The first update that brings a service of the server's -- the router -- names it nowhere (the code of
        before names the restarts): the instance's restart starts it all the same."""
        self.assertTrue(server.ensure(self.folder))
        with server.connected(self.folder) as (client, _env):
            services.stop(supervised.router_declared(), client)
        self.assertNotIn("router", {n for n, p in self.held(self.folder).items() if p["state"] == "running"})
        got = self.lighthouse("restart", "--log")
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertIn("started router, new in this code", got.stderr)
        self.assertEqual(self.held(self.folder)["router"]["state"], "running")

    def test_restart_of_the_servers_services_alone_needs_no_supervisor_of_the_instances(self):
        self.assertTrue(server.ensure(self.folder))
        before = self.held(self.folder)["log"]["pid"]
        got = self.lighthouse("restart", "--log")
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertNotEqual(self.held(self.folder)["log"]["pid"], before)
        self.assertIsNone(sv.running(self.home))
        got = self.lighthouse("restart", "--agents")                   # (the instance's: its supervisor, which runs not)
        self.assertEqual(got.returncode, 1)
        self.assertIn("no supervisor runs for", got.stderr)

    def test_a_whole_home_an_unmarked_folder_and_a_servers_folder_as_a_home_are_refused(self):
        whole = os.path.join(self.tmp, "w")
        os.makedirs(whole)
        got = self.lighthouse("server", "start", home=whole)
        self.assertEqual(got.returncode, 1)
        self.assertIn("is whole (no data.json)", got.stderr)
        got = self.lighthouse("server", "stop", "--folder", whole, home=whole)    # (never a home's supervisor stopped)
        self.assertEqual(got.returncode, 1)
        self.assertIn("is no server's folder", got.stderr)
        for command in (["start", "--no-open"], ["stop", "--all"], ["restart", "--web"]):
            got = self.lighthouse(*command, home=self.folder)
            self.assertEqual(got.returncode, 1, command)
            self.assertIn("is a server's folder (role.json)", got.stderr)
        self.assertIsNone(sv.running(self.folder))

    def test_start_on_an_instance_whose_server_is_no_servers_folder_starts_nothing(self):
        os.unlink(os.path.join(self.folder, homes.ROLE_FILE))
        got = self.lighthouse("start", "--no-open", "--port", "1", "--no-build")
        self.assertEqual(got.returncode, 1)
        self.assertIn("is no server's folder", got.stderr)
        self.assertIsNone(sv.running(self.home))
        self.assertIsNone(sv.running(self.folder))


class SeveralInstancesTest(Split):
    """(step 43, I6) `lighthouse server stop` refused while other instances use the server, unless forced; `lighthouse
    server add` makes another instance of it."""

    def test_a_stop_is_refused_while_another_instance_uses_the_server(self):
        b = {"id": "ib", "name": "b", "home": "/h/b"}
        said = []
        with unittest.mock.patch.object(sv, "running", lambda f: 4242 if f == self.folder else None), \
                unittest.mock.patch.object(server, "serving", lambda folder, but=None: [b]), \
                unittest.mock.patch.object(server, "stop", lambda folder: said.append("stopped") or True), \
                unittest.mock.patch.object(server, "say", said.append):
            self.assertEqual(server.main(["stop", "--home", self.home]), 1)
            self.assertIn("not stopped: the server at", said[0])
            self.assertIn("b (at /h/b)", said[0])
            self.assertNotIn("stopped", said)
            self.assertEqual(server.main(["stop", "--home", self.home, "--force"]), 0)
            self.assertIn("stopped", said)

    def test_serving_leaves_out_the_asking_instance_and_is_empty_with_no_router(self):
        self.assertEqual(server.serving(self.folder), [])                      # (no router there)

        class Client:
            def __init__(self, *a, **k):
                pass

            def call(self, op, args, timeout=None):
                return {"instances": [{"id": "ia", "name": "a", "home": "/h/a", "connected": True},
                                      {"id": "ib", "name": "b", "home": "/h/b", "connected": True},
                                      {"id": "ic", "name": "c", "home": "/h/c", "connected": False}]}

            def close(self):
                pass

        from lighthouse.utils import rpc
        sock = homes.router_socket(self.folder)
        os.makedirs(os.path.dirname(sock), exist_ok=True)
        open(sock, "w").close()
        with unittest.mock.patch.object(rpc, "Client", Client):
            self.assertEqual([i["name"] for i in server.serving(self.folder, "ia")], ["b"])

    def test_add_makes_another_instance_of_the_server(self):
        made = server.add(os.path.join(self.tmp, "b"), self.folder, start=False)
        self.assertTrue(homes.is_instance(made))
        self.assertEqual(os.path.realpath(homes.data(made)), os.path.realpath(self.folder))
        with self.assertRaisesRegex(server.ServerError, "not empty"):
            server.add(self.home, self.folder, start=False)                    # (a home there already)
        with self.assertRaisesRegex(server.ServerError, "not a server's folder"):
            server.add(os.path.join(self.tmp, "c"), self.home, start=False)


class InstanceTest(Split):
    """The instance's own supervisor beside its server's."""

    def setUp(self):
        super().setUp()
        self.assertTrue(server.ensure(self.folder))
        self.supervisors.append(sv.start(self.home, watch_stdin=True, env=dict(self.env, LIGHTHOUSE_HOME=self.home)))

    def test_restart_of_the_log_service_and_db_watch_is_the_servers(self):
        before = self.held(self.folder)
        got = self.lighthouse("restart", "--log", "--db-watch")
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertIn(f"the log service runs again: writes waited for it (the server's, at {self.folder})", got.stderr)
        self.assertIn(f"the database service's watch runs again (the server's, at {self.folder})", got.stderr)
        after = self.held(self.folder)
        for name in ("log", "db-watch"):
            self.assertNotEqual(after[name]["pid"], before[name]["pid"])
            self.assertEqual(after[name]["state"], "running")
        self.assertEqual(self.held(self.home), {})                  # (nothing of the server's in the instance's)
        self.assertTrue(log_client.ping(homes.log_socket(self.home)))

    def test_a_restart_ensures_the_server_first_where_it_does_not_run(self):
        self.assertTrue(server.stop(self.folder))
        with unittest.mock.patch.object(supervised, "_restart_web", lambda *a: True):     # (no platform: no Node)
            code = supervised.restart(self.home, ["web"], None, None, False)
        self.assertEqual(code, 0)
        self.assertTrue(server.runs(self.folder))                   # (its log service, ensured first: on the server)
        self.assertEqual(self.held(self.home), {})

    def test_status_shows_the_server_and_stop_all_leaves_it_running(self):
        got = self.lighthouse("status")
        self.assertIn(f"supervisor:    pid {sv.running(self.home)}", got.stdout)
        self.assertRegex(got.stdout, r"machines:\s+machines  absent")
        self.assertNotRegex(got.stdout, r"log service:\s+log  absent")       # (not the instance's to run)
        self.assertIn(f"server:        {self.folder}  (supervisor pid {sv.running(self.folder)})", got.stdout)
        self.assertRegex(got.stdout, r"log service:\s+log  pid \d+  running")
        got = self.lighthouse("stop", "--all")
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertIn(f"its server goes on running at {self.folder} (lighthouse server stop ends it)", got.stderr)
        self.assertTrue(until(lambda: sv.running(self.home) is None))
        self.assertTrue(server.runs(self.folder))
        got = self.lighthouse("server", "stop")
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertIsNone(sv.running(self.folder))


class LiveTest(Split):
    """What `lighthouse server split | join` (split.py's Live) asks of what runs, through real supervisors."""

    def test_a_servers_data_stopped_and_started_by_its_own_supervisor(self):
        live = server.Live()
        self.assertFalse(live.runs(self.home))
        live.start_data(self.folder)
        self.assertTrue(server.runs(self.folder))
        self.assertTrue(live.runs(self.folder))
        live.stop_data(self.folder)
        self.assertIsNone(sv.running(self.folder))
        live.restart_instance(self.home)                            # (no supervisor runs there: nothing to restart)

    def test_a_whole_homes_on_its_own_supervisor_the_rest_going_on(self):
        whole = os.path.join(self.tmp, "w")
        os.makedirs(whole)
        self.supervisors.append(sv.start(whole, watch_stdin=True, env=dict(self.env, LIGHTHOUSE_HOME=whole)))
        live = server.Live()
        self.assertTrue(live.runs(whole))
        live.start_data(whole)
        self.assertEqual(set(self.held(whole)), {"log", "db-watch"})
        self.assertTrue(log_client.ping(homes.log_socket(whole)))
        live.stop_data(whole)
        self.assertEqual(self.held(whole), {})
        self.assertTrue(live.runs(whole))                           # (the supervisor, and its agents, go on)
        live.restart_instance(whole)                                # (none of agents, context, web runs: nothing)


class StartTest(Split):
    """`lighthouse start` on an instance: its server ensured first, then the instance's services, the log service waited
    for at the server's socket -- the supervisor and the platform mocked."""

    def test_the_server_first_then_the_instances_services(self):
        calls = []

        class Client:
            def list(self):
                return []

            def close(self):
                pass

        def start_all(listed, home, client, env, cwd, outside=()):
            calls.append(("start_all", [s.name for s in listed], [s.name for s in outside]))
            return [services.Ensured(s.name, "", 1, True, True, "") for s in [*outside, *listed]]

        with unittest.mock.patch.object(server, "ensure", lambda folder: calls.append(("ensure", folder)) or True), \
                unittest.mock.patch.object(sv, "running", lambda home: 4242), \
                unittest.mock.patch("lighthouse.agents.service.files.running", lambda home: None), \
                unittest.mock.patch.object(supervised, "_client", lambda home: Client()), \
                unittest.mock.patch.object(supervised, "ts_problem", lambda build=True: None), \
                unittest.mock.patch.object(supervised, "_answers", lambda *a, **k: True), \
                unittest.mock.patch.object(services, "start_all", start_all):
            self.assertEqual(supervised.start(self.home, ["--no-open"]), 0)
            self.assertEqual(calls, [("ensure", self.folder), ("start_all", SIX[2:], SIX[:2])])
            calls.clear()
            failing = lambda folder: calls.append(("ensure", folder)) and False         # noqa: E731
            with unittest.mock.patch.object(server, "ensure", failing):
                self.assertEqual(supervised.start(self.home, ["--no-open"]), 1)
            self.assertEqual(calls, [("ensure", self.folder)])      # (no server: nothing of the instance started)

    def test_the_harnesss_log_service_ensure_is_the_servers_on_an_instance(self):
        asked = []
        with unittest.mock.patch.object(server, "ensure", lambda folder: asked.append(folder) or True):
            self.assertTrue(supervised.log_service(None, self.home, {}, self.tmp))        # (the instance's client
        self.assertEqual(asked, [self.folder])                                             # never asked)


if __name__ == "__main__":
    unittest.main()
