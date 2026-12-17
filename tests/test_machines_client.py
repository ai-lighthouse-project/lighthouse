"""Clients (DESIGN.md, "Step 32", 32.1; lighthouse/core/machines/client.py, lighthouse/cli/client.py): a client's folder
and mark; its window as the platform's machines/windows.ts starts one; a machine said to be a client that dialed in
(the way back its reach); `lighthouse client connect`'s words; and the whole of it end to end on this machine -- a home
(the server) and a client of it, the client's link to the server's "machine" through a stand-in for ssh: the client's
folder made with only its supervisor and machines service, the home there joined, the client lent to it, the server
listing it as dialed in and reaching it back (its own supervisor for it started in the client's folder), then the
client stopped: the server no longer lists it, and a client it does not list is refused."""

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
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.cli import client as cli  # noqa: E402
from lighthouse.core import home as homes  # noqa: E402
from lighthouse.core.clients import supervisor as sv  # noqa: E402
from lighthouse.core.machines import client as C, machines_client, service, store  # noqa: E402
from lighthouse.utils import rpc  # noqa: E402
from test_machines import Home, until  # noqa: E402


class DirectUpgradeTest(unittest.TestCase):
    def test_selected_groups_use_a_distinct_scoped_start(self):
        with tempfile.TemporaryDirectory() as source:
            store.add(source, "vm", ["ssh", "vm", "python3"])
            target = {"machine": "vm", "home": "/remote/standby", "code": "/remote/lighthouse", "copy": "move"}
            data = "/remote/standby/data"
            machines = service.Machines(source)
            self.addCleanup(machines.close)
            with unittest.mock.patch.object(service.found, "moved_server", return_value=target):
                with self.assertRaisesRegex(rpc.Invalid, "select at least one group"):
                    machines._plan("client-copy-direct", "vm", data, "~/client", None, {"groups": []})
                plan = machines._plan("client-copy-direct", "vm", data, "~/client", None,
                                      {"groups": ["papers", "default", "papers"]})
            self.assertEqual(plan["what"], "client-copy-direct")
            self.assertEqual(plan["argv"][-2:], ["default", "papers"])
            self.assertIn("groups default, papers", plan["command"])

    def test_retires_backend_only_after_the_remote_start_succeeds(self):
        from lighthouse.core.machines import starts

        with tempfile.TemporaryDirectory() as source:
            store.add(source, "vm", ["ssh", "vm", "python3"])
            target = {"machine": "vm", "home": "/remote/standby", "code": "/remote/lighthouse", "copy": "move"}
            data, folder = "/remote/standby/data", "~/client"
            machines = service.Machines(source)
            self.addCleanup(machines.close)
            with unittest.mock.patch.object(service.found, "moved_server", return_value=target), \
                    unittest.mock.patch.object(machines.served, "_there") as run, \
                    unittest.mock.patch.object(machines.work, "_job") as launch:
                plan = machines._plan("client-direct", "vm", data, folder, None)
                machines._manage_client(plan, None, data)
                work = launch.call_args.args[-1]
                job = unittest.mock.Mock()
                run.return_value.ok = False
                run.return_value.out = b""
                run.return_value.said.return_value = "platform failed"
                with self.assertRaisesRegex(rpc.Refused, "platform failed"):
                    work(job)
                self.assertTrue(store.used(store.load(source)[0]))
                self.assertNotIn(folder, store.folders(source, "vm"))

                run.return_value.ok = True
                run.return_value.out = b"Full client running"
                work(job)
                self.assertEqual(run.call_args.args[1], starts.DIRECT_CLIENT)
                self.assertEqual(run.call_args.args[2], [target["code"], target["home"], data, "move", folder])
                self.assertFalse(store.used(store.load(source)[0]))
                self.assertIn(folder, store.folders(source, "vm"))


class FolderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="gx-cl-")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_clients_live_where_lighthouse_clients_says_each_marked(self):
        with unittest.mock.patch.dict(os.environ, {C.ENV: self.tmp}):
            self.assertEqual(C.folder_of("vm"), os.path.join(self.tmp, "vm"))
            self.assertEqual(C.clients(), [])
            os.makedirs(os.path.join(self.tmp, "vm"))
            os.makedirs(os.path.join(self.tmp, "not-a-client"))
            C.put_mark(os.path.join(self.tmp, "vm"), "vm", "mac1")
            got = C.clients()
        self.assertEqual([(c["server"], c["as"], c["running"], c["page"]) for c in got], [("vm", "mac1", False, None)])
        self.assertEqual(C.there_of("mac1"), "~/.lighthouse-node-mac1")

    def test_its_window_is_started_as_the_platform_starts_one(self):
        folder = os.path.join(self.tmp, "vm")
        spec = C.window(folder, "vm", 4381, command=["node", "platform.mjs"])
        at = os.path.join(folder, "windows", "vm")
        with open(os.path.join(at, "window.json")) as fh:
            self.assertEqual(json.load(fh), {"machine": "vm", "port": 4381,
                                             "socket": homes.machine_socket(folder, "vm")})
        self.assertEqual(spec["name"], "window-vm")
        self.assertEqual(spec["argv"], ["node", "platform.mjs", "--window", at])
        self.assertEqual((spec["cwd"], spec["restart"], spec["client"], spec["connect"]), (at, "always", True, True))
        self.assertEqual(spec["labels"], {"kind": "window", "machine": "vm"})
        self.assertIsNone(C.page_of(folder, "vm"))
        with open(os.path.join(at, "run", "address.json"), "w") as fh:
            json.dump({"url": "http://127.0.0.1:53725", "pid": 1}, fh)
        self.assertEqual(C.page_of(folder, "vm"), "http://127.0.0.1:53725")
        C.put_mark(folder, "vm", "mac1")                           # (32.4b: a client's window says its name there)
        C.window(folder, "vm", 4381, command=["node", "platform.mjs"])
        with open(os.path.join(at, "window.json")) as fh:
            self.assertEqual(json.load(fh)["as"], "mac1")


class CarriedTest(unittest.TestCase):
    """(32.3c2) What a run on a client reaches its server's services by: its node folder's carried sockets."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="gx-carried-")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_endpoints_on_unless_the_user_said_off(self):
        self.assertEqual(C.carries(None, None), (True, False), "a new client: on, the default")
        self.assertEqual(C.carries({"endpoints": False}, None), (True, False),
                         "a mark from before: off was the default")
        self.assertEqual(C.carries({"endpoints": False, "endpoints_said": True}, None), (False, True), "said off: kept")
        self.assertEqual(C.carries({"endpoints": True, "endpoints_said": True}, False), (False, True))
        self.assertEqual(C.carries(None, True), (True, True))

    def test_a_node_s_carried_sockets_are_where_its_endpoints_serve_them(self):
        from lighthouse.core.machines import endpoints
        node = os.path.join(self.tmp, "node")
        self.assertEqual(homes.carried_socket(node, "context"), endpoints.endpoint_path(node, "context"))
        self.assertFalse(homes.carried(node))
        self.assertEqual(homes.agents_reached(node), homes.agents_socket(node), "not a client's node: its own")
        os.makedirs(os.path.join(node, "run", "server"))
        with open(os.path.join(node, "run", "server", "endpoints.json"), "w") as fh:
            fh.write("{}")
        self.assertTrue(homes.carried(node))
        self.assertEqual(homes.agents_reached(node), homes.carried_socket(node, "agents"))
        deep = os.path.join(self.tmp, "x" * 90, "node")
        self.assertTrue(homes.carried_socket(deep, "agents").startswith(tempfile.gettempdir()), "too long: moved")

    def test_a_relay_on_a_node_takes_its_carried_context_service(self):
        node = os.path.join(self.tmp, "node")
        carried = homes.carried_socket(node, "context")
        named = homes.context_socket_named({"LIGHTHOUSE_HOME": node, homes.CONTEXT_ENV: carried})
        self.assertEqual(named, carried)
        own = homes.context_socket(node)
        self.assertEqual(homes.context_socket_named({"LIGHTHOUSE_HOME": node, homes.CONTEXT_ENV: own}), own)
        other = homes.carried_socket(os.path.join(self.tmp, "other"), "context")
        self.assertIsNone(homes.context_socket_named({"LIGHTHOUSE_HOME": node, homes.CONTEXT_ENV: other}),
                          "never another node's")


class PythonScriptTest(unittest.TestCase):
    """(32.3c2) The script a client's server starts an agent's run there by: this client's Python, its checkout."""

    def test_it_runs_this_checkout_s_python_with_nothing_of_the_caller_s_path(self):
        tmp = tempfile.mkdtemp(prefix="gx-pyscript-")
        self.addCleanup(shutil.rmtree, tmp, True)
        path = C.write_python(tmp, "srv")
        self.assertEqual(path, os.path.join(C.node_folder(tmp, "srv"), "run", "bin", "lighthouse-python"))
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o700)
        got = subprocess.run([path, "-c", "import lighthouse, os, sys; print(os.path.dirname(os.path.dirname("
                              "os.path.abspath(lighthouse.__file__)))); print(sys.executable)"],
                             capture_output=True, text=True, env={"PATH": "/usr/bin:/bin", "PYTHONPATH": "/elsewhere"},
                             timeout=60)
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertEqual(got.stdout.split("\n")[:2], [C.CHECKOUT, sys.executable])
        for name in C.COMMANDS:
            command = os.path.join(os.path.dirname(path), name)
            self.assertEqual(os.stat(command).st_mode & 0o777, 0o755, f"`{name}` beside it, for a run here")
            got = subprocess.run([command, "--help"], capture_output=True, text=True, env={"PATH": "/usr/bin:/bin"},
                                 timeout=60)
            self.assertEqual(got.returncode, 0, got.stderr)

    def test_a_python_without_the_agent_layer_s_packages_is_said(self):
        self.assertIsNone(C.agent_layer_missing(), "this checkout's own venv has them")
        with unittest.mock.patch.object(C, "AGENT_NEEDS", ("lighthouse_no_such_module",)):
            why = C.agent_layer_missing()
        self.assertIn("lighthouse_no_such_module", why or "")
        self.assertIn("pip install -e .", why or "")


class DialedTest(unittest.TestCase):
    def test_a_machine_reached_the_way_back_is_a_client_that_dialed_in(self):
        back = {"name": "mac1", "reach": ["/g/.venv/bin/python", "-m", "lighthouse.core.link.back", "/s", "python3"],
                "home": "/n"}
        ssh = {"name": "vm", "reach": ["ssh", "vm", "python3"], "home": "~/.lighthouse-node"}
        self.assertEqual([store.dialed(back), store.dialed(ssh)], [True, False])
        tmp = tempfile.mkdtemp(prefix="gx-cl-")
        self.addCleanup(shutil.rmtree, tmp, True)
        for e in (ssh, back):
            store.add(tmp, e["name"], e["reach"], e["home"])
        got = service.Machines.list(unittest.mock.Mock(home=tmp))
        self.assertEqual([(m["name"], m["dialed"]) for m in got], [("vm", False), ("mac1", True)])


class WordsTest(unittest.TestCase):
    def test_connect_s_own_options_then_the_reach_its_own_words(self):
        self.assertEqual(cli._split(["vm", "--as", "mac1", "--home=~/.g", "--no-window", "gcloud", "compute", "ssh",
                                     "--zone", "z", "vm", "--", "python3"]),
                         (["vm", "--as", "mac1", "--home=~/.g", "--no-window"],
                          ["gcloud", "compute", "ssh", "--zone", "z", "vm", "--", "python3"]))
        self.assertEqual(cli._split(["vm", "--", "ssh", "vm", "python3"]), (["vm"], ["ssh", "vm", "python3"]))
        self.assertEqual(cli._split(["vm"]), (["vm"], []))


class OtherCodeTest(unittest.TestCase):
    """A client's (or a home's) machines service on other code than the command -- after an update, before it starts
    it again: said in plain words, with what starts it again, never rpc's Mismatch and its traceback."""

    def test_a_mismatch_is_said_plainly_with_what_starts_it_again(self):
        from lighthouse.cli import machines as cli_machines
        said = ("the server at /c/srv/run/machines.sock (pid 98006) serves machines 1.5, its client speaks "
                f"{machines_client.VERSION}: they refuse each other")
        with unittest.mock.patch.object(sv, "running", return_value={"pid": 1}), \
                unittest.mock.patch.object(rpc, "ping", return_value={}), \
                unittest.mock.patch.object(machines_client, "connect", side_effect=rpc.Mismatch(said)):
            with self.assertRaises(cli_machines.OtherCode) as got:
                cli_machines.service("/c/srv", start=False, **cli._ours("srv"))
            self.assertEqual(str(got.exception),
                             f"the client of srv runs other code than this command (its machines service speaks "
                             f"machines 1.5, this command {machines_client.VERSION}): `lighthouse client restart srv` "
                             f"starts it again on this code -- an update starts it again too")
            with self.assertRaises(cli_machines.OtherCode) as got:              # (a home's: its own restart)
                cli_machines.service("/h", start=False)
            self.assertIn("the home /h runs other code", str(got.exception))
            self.assertIn("`lighthouse restart --machines`", str(got.exception))

    def test_lighthouse_client_says_it_in_one_line(self):
        from lighthouse.cli import machines as cli_machines
        lines = []
        with unittest.mock.patch.object(cli, "stop", side_effect=cli_machines.OtherCode("the client of srv runs other "
                                                                                       "code than this command")), \
                unittest.mock.patch.object(cli, "say", side_effect=lines.append):
            self.assertEqual(cli.main(["stop", "srv"]), 1)
        self.assertEqual(lines, ["the client of srv runs other code than this command"])


class StaleTest(unittest.TestCase):
    """(32.2c) What an update restarts in a client (core's `stale`), by the same map of parts as a home's services:
    the machines service and the endpoints where their code changed, the window whatever changed, the whole client
    where the supervisor's own code did or its commit is not known -- a log service there left alone."""

    def setUp(self):
        from lighthouse.core import restarts as R
        self.target = C.commit_of(ROOT)
        self.parts = R.parts_at(ROOT, self.target)
        self.got = {"server": "vm", "as": "mac1", "commit": "a" * 40}
        self.ran = os.path.realpath(ROOT)
        self.files = ["lighthouse/core/machines/service.py"]

        class Owner:
            def list(self):
                return [{"name": n} for n in ("window-vm", "log", "endpoints-vm", "machines")]

            def close(self):
                pass
        for patched in (unittest.mock.patch.object(C, "mark", lambda folder: dict(self.got)),
                        unittest.mock.patch.object(C, "checkout_of", lambda folder: self.ran),
                        unittest.mock.patch.object(C, "_changed", lambda repo, a, b: self.files),
                        unittest.mock.patch.object(sv, "connect", lambda folder: Owner())):
            patched.start()
            self.addCleanup(patched.stop)

    def stale(self):
        return C.stale("/c/vm", ROOT, self.target, self.parts)

    def test_the_machines_service_s_code_restarts_it_its_endpoints_and_its_window(self):
        got = self.stale()
        self.assertEqual((got["server"], got["restarts"], got["full"], got["why"]),
                         ("vm", ["machines", "endpoints-vm", "window-vm"], "", "lighthouse/core/machines/service.py"))
        self.assertIn("its link to vm reconnects", got["closes"])
        self.assertIn("vm keeps listing this machine", got["closes"])

    def test_any_other_change_its_window_alone(self):
        self.files = ["frontend/compositor/src/app/Update.tsx"]
        got = self.stale()
        self.assertEqual((got["restarts"], got["full"]), (["window-vm"], ""))
        self.assertNotIn("link", got["closes"])

    def test_the_supervisor_s_code_restarts_the_whole_client(self):
        self.files = ["lighthouse/core/supervisor/supervisor.py"]
        got = self.stale()
        self.assertEqual((got["restarts"], got["full"]), (["machines", "endpoints-vm", "window-vm"], self.files[0]))
        self.assertTrue(got["closes"].startswith("Its supervisor starts again"))

    def test_a_commit_not_known_restarts_the_whole_client(self):
        del self.got["commit"]
        got = self.stale()
        self.assertIn("is not known", got["full"])
        self.assertEqual(got["restarts"], ["machines", "endpoints-vm", "window-vm"])
        self.got["commit"] = "b" * 40
        self.files = None                                   # (a commit this checkout doesn't have)
        self.assertIn("is not in", self.stale()["full"])

    def test_nothing_where_it_runs_the_target_changed_nothing_or_runs_from_elsewhere(self):
        self.got["commit"] = self.target
        self.assertIsNone(self.stale())
        self.got["commit"] = "a" * 40
        self.files = []
        self.assertIsNone(self.stale())
        self.files = ["lighthouse/core/machines/service.py"]
        self.ran = "/another/checkout"
        self.assertIsNone(self.stale())
        self.ran = None                                      # (its supervisor doesn't run)
        self.assertIsNone(self.stale())


#: ssh as it is to the other machine: its words but the host's joined, and run by a shell there (here)
def descendants(pid: int) -> list:
    """Every process under `pid`, its children's children too (pgrep -P, again for each found)."""
    found, todo = [], [pid]
    while todo:
        got = subprocess.run(["pgrep", "-P", str(todo.pop())], capture_output=True, text=True).stdout.split()
        found += [int(p) for p in got]
        todo += [int(p) for p in got]
    return found


FAKE_SSH = "#!/bin/sh\nshift\nexec /bin/sh -c \"$*\"\n"


class EndToEndTest(Home):
    """A home here (the server: its supervisor, its machines service started by the `lighthouse machines` it is told
    through) and a client of it, its link to the server's "machine" through FAKE_SSH -- no window (no platform). Each
    `lighthouse client` call names the test's own home and clients' folder; and the user's home (HOME) is a folder of the
    test's own, checked untouched as it ends: a home some process falls back to (`~/.lighthouse` there: the join's, where
    none is said; `~/.lighthouse-clients`) is never the user's own."""

    def setUp(self):
        super().setUp()
        self.user = os.path.join(self.tmp, "user")          # (HOME, for this process and every one it starts)
        os.makedirs(self.user)
        home_patched = unittest.mock.patch.dict(os.environ, {"HOME": self.user})
        home_patched.start()
        self.addCleanup(home_patched.stop)
        bin_ = os.path.join(self.tmp, "bin")
        os.makedirs(bin_)
        self.ssh = os.path.join(bin_, "ssh")
        with open(self.ssh, "w") as fh:
            fh.write(FAKE_SSH)
        os.chmod(self.ssh, 0o755)
        self.clients = os.path.join(self.tmp, "c")
        self.far = os.path.join(self.tmp, "far")            # (the client's Lighthouse folder on the server's machine)
        os.makedirs(os.path.join(self.home, "run"), exist_ok=True)
        os.makedirs(os.path.join(self.home, "agents", "bin"))
        with open(os.path.join(self.home, "run", "address.json"), "w") as fh:
            json.dump({"url": "http://127.0.0.1:4999", "pid": os.getpid()}, fh)
        python = self.code_there()
        with open(os.path.join(self.home, "agents", "bin", "lighthouse"), "w") as fh:
            fh.write(f"#!/bin/sh\nexec {python} -P -m lighthouse.cli \"$@\"\n")
        patched = unittest.mock.patch.dict(os.environ, {C.ENV: self.clients})
        patched.start()
        self.addCleanup(patched.stop)
        self.closing.append(self.stop_all)

    def tearDown(self):
        # (before what runs stops: no Lighthouse folder in it, whatever ran -- the system's own, Library/, may be)
        fell_back = sorted(n for n in os.listdir(self.user) if n.startswith(".lighthouse"))
        super().tearDown()
        self.assertEqual(fell_back, [], "a process of the test fell back to a home under HOME (~/.lighthouse, "
                         "~/.lighthouse-clients): it would have been the user's own")

    def code_there(self) -> str:
        """The server's Lighthouse, as the join finds it from its home's agents/bin/lighthouse (<code>/.venv/bin/python,
        <code>/.venv/bin/lighthouse): a folder of this test's own standing in -- each running this test's Python, with
        Lighthouse as it imports here (a checkout's .venv on a Mac; on CI, the runner's own Python, which has no .venv) ->
        its python."""
        code = os.path.join(self.tmp, "code")
        bin_ = os.path.join(code, ".venv", "bin")
        os.makedirs(bin_, exist_ok=True)
        for name, run in (("python", ""), ("lighthouse", " -P -m lighthouse.cli")):
            with open(os.path.join(bin_, name), "w") as fh:
                fh.write(f"#!/bin/sh\nexec {sys.executable}{run} \"$@\"\n")
            os.chmod(os.path.join(bin_, name), 0o755)
        return os.path.join(bin_, "python")

    def stop_all(self):
        for folder in (os.path.join(self.clients, "srv", "windows", "srv", "node"), os.path.join(self.clients, "srv"),
                       self.far):
            if sv.running(folder):
                try:
                    sv.connect(folder).shutdown()
                    until(lambda: sv.running(folder) is None, 15)
                except Exception:  # noqa: BLE001
                    pass

    def server(self):
        """The server's machines service, started as its own `lighthouse machines` starts it where it does not run."""
        from lighthouse.cli import machines
        client = machines.service(self.home)
        self.assertIsNotNone(client)
        self.closing.append(client.rpc.close)
        return client

    def test_a_client_joins_is_listed_as_dialed_in_reached_back_and_leaves(self):
        code = cli.connect("srv", [self.ssh, "srv", "python3"], "mac1", self.home, None, self.far, window=False)
        self.assertEqual(code, 0)
        folder = os.path.join(self.clients, "srv")
        self.assertEqual(C.mark(folder)["as"], "mac1")
        self.assertFalse(os.path.exists(os.path.join(folder, "log.db")), "no home in a client's folder")
        names = [p["name"] for p in sv.connect(folder).list()]
        self.assertEqual(names, ["machines", "endpoints-srv"], "its supervisor runs its machines service and, by "
                         "default since 32.3c2, its server's services at endpoints: nothing else")
        here = machines_client.connect(homes.machines_socket(folder))
        self.closing.append(here.rpc.close)
        kept = next(dict(s) for s in here.servers() if s["machine"] == "srv")
        self.assertEqual((kept["joined"], kept["lent"], kept["home"]), (True, "mac1", self.home))
        # the server lists it as a client that dialed in, and reaches it back: its own supervisor for it, here
        srv = self.server()
        entry = next(dict(e) for e in srv.list() if e["name"] == "mac1")
        self.assertTrue(entry["dialed"])
        node = os.path.join(folder, "windows", "srv", "node")
        self.assertEqual(entry["home"], node)
        self.assertTrue(until(lambda: srv.state("mac1")[0]["state"] == "reachable", 60), srv.state("mac1"))
        self.assertIsNotNone(sv.running(node))
        there = sv.Client(homes.machine_socket(self.home, "mac1"), self.owner_token())
        self.closing.append(there.close)
        self.assertEqual(os.path.realpath(there.hello["home"]), os.path.realpath(node))
        # it leaves: the server lists it no more, what it ran here ends, its supervisor stops
        self.assertEqual(cli.stop("srv"), 0)
        self.assertTrue(until(lambda: all(e["name"] != "mac1" for e in srv.list()), 30), srv.list())
        self.assertIsNone(sv.running(folder))
        self.assertTrue(until(lambda: sv.running(node) is None, 15))
        # one it does not list is refused: nothing reached, nothing started there
        with self.assertRaises(rpc.NotFound):
            srv.state("mac1")
        self.assertFalse(os.path.exists(homes.machine_socket(self.home, "mac1")))
        self.assertEqual(C.mark(folder)["server"], "srv", "its folder kept, marked")

    def test_verified_connection_disconnects_from_the_server_and_keeps_its_folder(self):
        identity = homes.home_id(self.home)
        reach = [self.ssh, "srv", "python3"]
        folder = os.path.join(self.clients, "srv")
        self.assertEqual(cli.connect("srv", reach, "mac1", self.home, None, self.far,
                                     window=False, folder_at=folder, server_id="wrong-home"), 1)
        self.assertFalse(os.path.lexists(folder))
        self.assertEqual(cli.connect("srv", reach, "mac1", self.home, None, self.far,
                                     window=False, folder_at=folder, server_id=identity), 0)
        self.assertEqual(cli.manage_folder("srv", folder + "-other", "stop"), 1)
        self.assertIsNotNone(sv.running(folder))
        self.assertEqual(cli.manage_folder("srv", os.path.realpath(folder), "stop"), 0)
        self.assertTrue(os.path.isdir(folder))
        self.assertTrue(all(e["name"] != "mac1" for e in self.server().list()))

    def test_disconnect_reports_when_server_cleanup_cannot_be_confirmed(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from lighthouse.cli import machines

        self.assertEqual(cli.connect("srv", [self.ssh, "srv", "python3"], "mac1", self.home, None, self.far,
                                     window=False), 0)
        folder = os.path.join(self.clients, "srv")
        output = StringIO()
        with unittest.mock.patch.object(machines, "job", side_effect=rpc.Refused("synthetic server unavailable")), \
                redirect_stdout(output):
            self.assertEqual(cli.manage_folder("srv", os.path.realpath(folder), "stop"), 1)
        self.assertIsNone(sv.running(folder))
        self.assertTrue(os.path.isdir(folder))
        self.assertIn("Client stopped; files kept at", output.getvalue())
        self.assertIn("Could not confirm removal of its server registration", output.getvalue())
        self.assertTrue(any(e["name"] == "mac1" for e in self.server().list()))

    def run_upgrade(self, client_command):
        server = self.server()
        transport = os.path.join(self.tmp, 'upgrade-transport')
        with open(transport, 'w', encoding='utf-8') as fh:
            fh.write(f'#!{sys.executable}\nimport os, shlex, sys\n'
                     'words = shlex.split(" ".join(sys.argv[2:]))\n'
                     'if words[:2] == ["sh", "-c"] and "managing a full client" in words[2]:\n'
                     f' os.environ["HOME"] = {self.user!r}\n'
                     f' os.environ["LIGHTHOUSE_CLIENTS"] = {self.clients!r}\n'
                     f' os.execv("/bin/sh", ["sh", "-c", {client_command!r}, "sh", *words[4:]])\n'
                     'os.execv("/bin/sh", ["sh", "-c", " ".join(sys.argv[2:])])\n')
        os.chmod(transport, 0o755)
        # Use the test's synthetic SSH transport for both the old backend and the new client's connection.
        reach = [self.ssh, "srv", "python3"]
        server.add("backend", [transport, "client", "python3"], self.there, used=True)
        self.assertTrue(until(lambda: server.state("backend")[0]["state"] == "reachable", 30))
        waiting, release, done = (os.path.join(self.tmp, part) for part in ("waiting", "release", "done"))
        worker = sv.Client(homes.machine_socket(self.home, "backend"), self.owner_token())
        self.closing.append(worker.close)
        worker.start({"name": "existing-work", "argv": [sys.executable, "-c",
                     "from pathlib import Path; import sys, time\n"
                     "waiting, release, done = map(Path, sys.argv[1:])\n"
                     "waiting.touch()\n"
                     "while not release.exists(): time.sleep(0.05)\n"
                     "done.touch()\n", waiting, release, done], "env": {}})
        self.assertTrue(until(lambda: os.path.exists(waiting), 10))
        folder = os.path.join(self.clients, "srv")
        args = {"what": "client-connect", "machine": "backend", "path": self.home, "folder": folder,
                "client": {"id": homes.home_id(self.home), "server": "srv", "name": "mac1",
                           "reach": " ".join(reach), "replace": True}}
        preview = server.starting(**args)
        self.assertEqual(preview["folder"], folder)
        self.assertTrue(next(e for e in server.list() if e["name"] == "backend")["used"])
        job = server.start(**args)

        def finished():
            return next((j for j in server.jobs() if j["id"] == job["id"] and j["state"] != "running"), None)

        self.assertTrue(until(lambda: finished() is not None, 70), server.jobs())
        old = next(e for e in server.list() if e["name"] == "backend")
        self.assertEqual([p["state"] for p in worker.list() if p["name"] == "existing-work"], ["running"])
        open(release, "w").close()
        self.assertEqual(worker.wait("existing-work", 15), 0)
        self.assertTrue(os.path.isfile(done))
        return server, old, folder, finished()

    def test_upgrade_keeps_running_backend_work_until_it_finishes(self):
        from lighthouse.core.machines import starts

        # Use the real connect CLI and link. A synthetic window process writes its own address.
        shim = os.path.join(self.tmp, "window_fixture.py")
        with open(shim, "w", encoding="utf-8") as fh:
            fh.write("from pathlib import Path\nimport sys, time\n"
                     "Path(sys.argv[-1], 'run', 'address.json').write_text("
                     "'{\"url\":\"http://127.0.0.1:4399\"}')\n"
                     "time.sleep(120)\n")
        wrapper = os.path.join(self.tmp, "connect_fixture.py")
        with open(wrapper, "w", encoding="utf-8") as fh:
            fh.write("import sys\nfrom lighthouse.cli import client\nfrom lighthouse.core.machines import client as C\n"
                     "window = C.window\n"
                     "C.window = lambda folder, server, port: window(folder, server, port, [sys.executable, "
                     + repr(shim) + "])\n"
                     "sys.exit(client.main(sys.argv[2:]))\n")
        # The client and server share a test filesystem, so the link's normally remote path is explicit.
        # The transport invokes POSIX sh, which has shift in place of array slicing.
        command = ('action="$2"; alias="$3"; shift 3; exec ' + starts.said([sys.executable, wrapper, "client"])
                   + ' "$action" "$alias" ' + starts.said(["--there", self.far, "--code", os.path.join(self.tmp, "code")])
                   + ' "$@"')
        server, old, folder, job = self.run_upgrade(command)
        self.assertEqual(job["state"], "done", job)
        self.assertFalse(old["used"])
        full = next(e for e in server.list() if e["name"] == "mac1")
        self.assertTrue(full["client"] and full["dialed"] and full.get("window") is not False)
        self.assertEqual(C.page_of(folder, "srv"), "http://127.0.0.1:4399")

    def test_failed_upgrade_keeps_backend_enabled_and_running_work(self):
        server, old, folder, job = self.run_upgrade("echo synthetic connection failure >&2; exit 1")
        self.assertEqual(job["state"], "failed", job)
        self.assertIn("synthetic connection failure", job["error"])
        self.assertTrue(old["used"])
        self.assertFalse(os.path.exists(folder))
        self.assertTrue(all(e["name"] != "mac1" for e in server.list()))

    def echo(self, path):
        """A stand-in for one of the server's services: what it is sent, sent back, at `path` there."""
        import socket
        import threading
        os.makedirs(os.path.dirname(path), exist_ok=True)
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(path)
        srv.listen(8)
        self.closing.append(srv.close)

        def one(conn):
            with conn:
                while True:
                    data = conn.recv(4096)
                    if not data:
                        return
                    conn.sendall(data)

        def serve():
            while True:
                try:
                    conn, _ = srv.accept()
                except OSError:
                    return
                threading.Thread(target=one, args=(conn,), daemon=True).start()
        threading.Thread(target=serve, daemon=True).start()

    def ask(self, path, data=b"ping", wait=10.0):
        import socket
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(wait)
        s.connect(path)
        s.sendall(data)
        return s, s.recv(4096)

    def test_endpoints_carry_the_server_s_services_end_with_the_link_and_come_back_with_it(self):
        import stat
        from lighthouse.core.machines import endpoints
        self.echo(homes.context_socket(self.home))
        self.echo(homes.agents_socket(self.home))
        code = cli.connect("srv", [self.ssh, "srv", "python3"], "mac1", self.home, None, self.far, window=False,
                           endpoints=True)
        self.assertEqual(code, 0)
        folder = os.path.join(self.clients, "srv")
        node = os.path.join(folder, "windows", "srv", "node")
        self.assertTrue(C.mark(folder)["endpoints"])
        log = os.path.join(folder, "logs", "endpoints.log")
        self.assertTrue(until(lambda: set(endpoints.said(node)) == {"context", "agents"}, 20),
                        open(log).read()[-2000:] if os.path.exists(log) else f"no {log}")
        here = endpoints.said(node)
        for path in here.values():
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600, path)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.dirname(here["agents"])).st_mode), 0o700)
        # carried: through the link to the server's own socket
        held, got = self.ask(here["agents"])
        self.assertEqual(got, b"ping", open(log).read()[-1500:])
        self.assertEqual(self.ask(here["context"], b"context?")[1], b"context?")
        # the link's end ends what it carried
        here_sv = sv.connect(folder)
        self.closing.append(here_sv.close)
        machines_pid = next(p["pid"] for p in here_sv.list() if p["name"] == "machines")
        reach = descendants(machines_pid)
        self.assertTrue(reach, "the link's reach runs under the client's machines service")
        for pid in reach:                   # (all of it: Linux's /bin/sh keeps the reach's shell as its far end's parent)
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        held.settimeout(15)
        self.assertEqual(held.recv(4096), b"", "the carried connection closed with the link")
        held.close()
        # the endpoint stays, and carries again once the link is back
        mc = machines_client.connect(homes.machines_socket(folder))
        self.closing.append(mc.rpc.close)
        self.assertTrue(until(lambda: mc.state("srv")[0]["state"] == "reachable"
                              and mc.state("srv")[0]["tries"] >= 2, 60), mc.state("srv"))
        again, got = self.ask(here["agents"], b"again")
        self.assertEqual(got, b"again")
        again.close()
        # turned off: its sockets and what it said gone
        self.assertEqual(cli.connect("srv", [], None, self.home, None, None, window=False, endpoints=False), 0)
        self.assertTrue(until(lambda: endpoints.said(node) == {}, 15))
        self.assertFalse(any(os.path.exists(p) for p in here.values()))
        self.assertFalse(C.mark(folder)["endpoints"])

    def test_endpoints_by_default_and_none_once_the_user_says_none(self):
        """(32.3c2) The link is trusted (the user's decision): a client serves its server's services at endpoints
        unless the user says none, which is kept -- a connect again with neither flag leaves them off."""
        from lighthouse.core.machines import endpoints
        self.echo(homes.context_socket(self.home))
        self.echo(homes.agents_socket(self.home))
        code = cli.connect("srv", [self.ssh, "srv", "python3"], "mac1", self.home, None, self.far, window=False)
        self.assertEqual(code, 0)
        folder = os.path.join(self.clients, "srv")
        node = os.path.join(folder, "windows", "srv", "node")
        self.assertTrue(C.mark(folder)["endpoints"])
        self.assertTrue(until(lambda: set(endpoints.said(node)) == {"context", "agents"}, 20))
        self.assertTrue(homes.carried(node))
        self.assertEqual(cli.connect("srv", [], None, self.home, None, None, window=False, endpoints=False), 0)
        self.assertTrue(until(lambda: endpoints.said(node) == {}, 15))
        self.assertEqual(cli.connect("srv", [], None, self.home, None, None, window=False), 0)
        self.assertFalse(C.mark(folder)["endpoints"], "the user's none kept")
        self.assertEqual(endpoints.said(node), {})
        self.assertEqual([p["name"] for p in sv.connect(folder).list()], ["machines"])

    def test_a_client_restarted_stays_listed_by_its_server_and_its_links_come_back(self):
        # (32.2c) `lighthouse client restart`, as an update runs it: what changed alone, then the whole client -- never
        # left nor taken back: the server lists this machine throughout; both links reconnect; the endpoints carry
        # again; what the server runs here (its supervisor for it) keeps running
        import threading
        from lighthouse.core.machines import endpoints
        self.echo(homes.context_socket(self.home))
        self.echo(homes.agents_socket(self.home))
        code = cli.connect("srv", [self.ssh, "srv", "python3"], "mac1", self.home, None, self.far, window=False,
                           endpoints=True)
        self.assertEqual(code, 0)
        folder = os.path.join(self.clients, "srv")
        node = os.path.join(folder, "windows", "srv", "node")
        head = C.commit_of(ROOT)
        self.assertEqual(C.mark(folder)["commit"], head, "its commit kept as it started")
        self.assertEqual(C.checkout_of(folder), os.path.realpath(ROOT))
        srv = self.server()
        self.assertTrue(until(lambda: srv.state("mac1")[0]["state"] == "reachable", 60), srv.state("mac1"))
        self.assertTrue(until(lambda: set(endpoints.said(node)) == {"context", "agents"}, 20))
        node_pid = sv.running(node)
        self.assertIsNotNone(node_pid)
        listed, watching = [], threading.Event()

        def watch():
            seen = machines_client.connect(homes.machines_socket(self.home))
            try:
                while not watching.is_set():
                    listed.append(any(e["name"] == "mac1" for e in seen.list()))
                    time.sleep(0.05)
            finally:
                seen.rpc.close()
        watcher = threading.Thread(target=watch, daemon=True)
        watcher.start()
        self.addCleanup(watching.set)

        def pids():
            owner = sv.connect(folder)
            try:
                return {p["name"]: p["pid"] for p in owner.list()}
            finally:
                owner.close()

        def reconnected():
            self.assertTrue(until(lambda: srv.state("mac1")[0]["state"] == "reachable", 60), srv.state("mac1"))
            here = machines_client.connect(homes.machines_socket(folder))
            try:
                self.assertEqual(here.state("srv")[0]["state"], "reachable")
                self.assertEqual(next(dict(s) for s in here.servers() if s["machine"] == "srv")["lent"], "mac1",
                                 "still lent")
            finally:
                here.rpc.close()
            self.assertTrue(until(lambda: set(endpoints.said(node)) == {"context", "agents"}, 20))
            again, got = self.ask(endpoints.said(node)["agents"], b"again")
            again.close()
            self.assertEqual(got, b"again", "its endpoints carry again")
            self.assertEqual(C.mark(folder)["commit"], head)
            self.assertEqual(sv.running(node), node_pid, "what the server runs here kept running")

        # what changed alone: a change of the machines service's code -- it and the endpoints, its supervisor kept
        before, sup = pids(), sv.running(folder)
        C.mark_commit(folder, "0" * 40)
        with unittest.mock.patch.object(C, "_changed", lambda repo, a, b: ["lighthouse/core/machines/service.py"]):
            self.assertEqual(cli.restart(["srv"], True), 0)
        after = pids()
        self.assertEqual(sv.running(folder), sup)
        self.assertNotEqual(after["machines"], before["machines"])
        self.assertNotEqual(after["endpoints-srv"], before["endpoints-srv"])
        reconnected()
        self.assertEqual(cli.restart(["srv"], True), 0, "nothing changed since: nothing restarts")
        self.assertEqual(pids(), after)
        # a client connected before its commit was kept: started again whole, its supervisor too
        C.mark_commit(folder, None)
        self.assertEqual(cli.restart([], True), 0)
        self.assertNotEqual(sv.running(folder), sup)
        reconnected()
        watching.set()
        watcher.join(5)
        self.assertGreater(len(listed), 20)
        self.assertTrue(all(listed), "the server listed this machine throughout")

    def test_a_name_the_server_lists_for_another_machine_is_refused(self):
        self.server().add("mac1", ["ssh", "mac1", "python3"], "~/.lighthouse-node")
        code = cli.connect("srv", [self.ssh, "srv", "python3"], "mac1", self.home, None, self.far, window=False)
        self.assertEqual(code, 1)
        here = machines_client.connect(homes.machines_socket(os.path.join(self.clients, "srv")))
        self.closing.append(here.rpc.close)
        self.assertFalse(any(s.get("lent") for s in here.servers()), "not lent")
        self.assertEqual(next(dict(e) for e in self.server().list() if e["name"] == "mac1")["reach"],
                         ["ssh", "mac1", "python3"], "the other machine left as it was")


if __name__ == "__main__":
    unittest.main()
