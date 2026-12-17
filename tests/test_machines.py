"""Machines (lighthouse/core/machines, lighthouse/core/link: step 23.1) against a local stand-in for another machine -- its
reach `[python, "-"]`, its Lighthouse folder one of the test's own: the loader and the bundle sent and its supervisor
started there; a process started through run/machines/<name>/supervisor.sock runs there, under that folder; `stream`
carries a process's stdio both ways and `connect` reaches a port there, through the link; the link's pipe killed, what
runs there runs on, and once the link is made again its output is all kept; a client of the home reaches there what it
started there and no more (`whois`, hello `as`); the service run by the supervisor and `lighthouse machines`;
`lighthouse attach --link`. Each test's supervisors (the home's, the machine's) ended with it."""

import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.core import home as homes  # noqa: E402
from lighthouse.core import services  # noqa: E402
from lighthouse.core.clients import supervisor as sv  # noqa: E402
from lighthouse.core.link import channels  # noqa: E402
from lighthouse.core.link import link as near  # noqa: E402
from lighthouse.core.machines import bundle, machines_client, service, store  # noqa: E402

PY = sys.executable
ENV = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LANG": "C.UTF-8"}


def until(test, wait=20.0):
    end = time.time() + wait
    while time.time() < end:
        got = test()
        if got:
            return got
        time.sleep(0.05)
    return test()


def read_exactly(sock, n, wait=20.0):
    sock.settimeout(wait)
    got = bytearray()
    while len(got) < n:
        chunk = sock.recv(min(65536, n - len(got)))
        if not chunk:
            break
        got += chunk
    return bytes(got)


def free_port():
    for port in range(47000, 47100):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise unittest.SkipTest("no free port in 47000-47099")


def files_past_select_limit(test):
    """Files held open till `test` ends, so the next file opened is numbered past 1024 -- select()'s limit -- as late in
    a whole run of the suite (raising this process's limit for it, where it may)."""
    import resource
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    if soft < 1200:
        if hard != resource.RLIM_INFINITY and hard < 1200:
            test.skipTest(f"no more than {hard} files may be open")
        resource.setrlimit(resource.RLIMIT_NOFILE, (1200, hard))
        test.addCleanup(resource.setrlimit, resource.RLIMIT_NOFILE, (soft, hard))
    held = []
    test.addCleanup(lambda: [os.close(fd) for fd in held])
    while not held or held[-1] < 1030:
        held.append(os.open(os.devnull, os.O_RDONLY))


class ClientMarkTest(unittest.TestCase):
    """(machines 1.6, step 32.3d1) A client of this home -- one that joined it -- listed so (`client`), kept through a
    read: a machine lent to it (27.3) is dialed too, but no client. `lighthouse machines add --client` lists one so."""

    def test_kept_as_listed_and_read_back_only_as_true(self):
        home = tempfile.mkdtemp(prefix="gx-mclient-")
        self.addCleanup(shutil.rmtree, home, True)
        back = ["/srv/py", "-m", store.WAY_BACK, "/r/back.sock", "python3"]
        store.add(home, "mac-client", back, "/n/client", client=True)
        store.add(home, "lent", back, "/n/lent")
        got = {e["name"]: e for e in store.load(home)}
        self.assertEqual([(n, store.dialed(e), store.client(e)) for n, e in sorted(got.items())],
                         [("lent", True, False), ("mac-client", True, True)])
        self.assertNotIn("client", got["lent"], "none written for one that isn't")
        with open(homes.machines_file(home)) as fh:
            said = json.load(fh)
        said["machines"][1]["client"] = "yes"                     # (only `true` counts)
        with open(homes.machines_file(home), "w") as fh:
            json.dump(said, fh)
        self.assertFalse(store.client({e["name"]: e for e in store.load(home)}["lent"]))

    def test_lighthouse_machines_add_takes_client_before_its_reach(self):
        from lighthouse.cli import machines as cli
        self.assertEqual(cli._add_args(["m1", "--home", "/n", "--client", "--", "ssh", "m1", "python3"]),
                         ("m1", "/n", ["ssh", "m1", "python3"], True, False, True))
        self.assertEqual(cli._add_args(["m1", "ssh", "m1", "--client"]),
                         ("m1", store.DEFAULT_HOME, ["ssh", "m1", "--client"], False, False, True),
                         "a reach's own words are its own")
        self.assertEqual(cli._add_args(["m1", "--use", "ssh", "m1", "python3"])[4], True, "(1.7) used at once")
        self.assertEqual(cli._add_args(["m1", "--client", "--no-window", "ssh", "m1", "python3"])[3:],
                         (True, False, False), "(1.8) a client with no window")


class BundlePipesTest(unittest.TestCase):
    """The bundle's sending and its answer's lines over pipes numbered past 1024 (a process of many files: the machines
    service with many connections, a whole run of the suite), which select() refuses."""

    def test_its_pipes_numbered_past_select_s_limit(self):
        files_past_select_limit(self)
        r, w = os.pipe()
        self.addCleanup(os.close, r)
        self.addCleanup(os.close, w)
        self.assertGreater(r, 1024)
        bundle._write(w, b"one\ntwo\n")
        lines = bundle._Lines(r, time.monotonic() + 10)
        self.assertEqual((lines.line(), lines.line()), (b"one", b"two"))


class Home(unittest.TestCase):
    """A home (its supervisor) and a machine's Lighthouse folder, both the test's own; each test's ended with it."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="gx-m-")              # (short: its sockets are in its folders)
        self.home = os.path.join(self.tmp, "h")
        self.there = os.path.join(self.tmp, "m")
        os.makedirs(self.home)
        self.proc = sv.start(self.home, watch_stdin=True, env=dict(os.environ))
        self.client = sv.connect(self.home)
        self.closing = []

    def tearDown(self):
        for close in reversed(self.closing):
            try:
                close()
            except Exception:  # noqa: BLE001
                pass
        if sv.running(self.there):                                  # the machine's supervisor, and all it runs
            try:
                sv.connect(self.there).shutdown()
                until(lambda: sv.running(self.there) is None, 15)
            except Exception:  # noqa: BLE001
                pass
        try:
            self.client.close()
        except Exception:  # noqa: BLE001
            pass
        if self.proc.poll() is None:
            try:
                self.proc.stdin.close()
                self.proc.wait(15)
            except (OSError, subprocess.TimeoutExpired):
                os.killpg(self.proc.pid, signal.SIGKILL)
                self.proc.wait()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def owner_token(self):
        with open(homes.supervisor_token(self.home)) as fh:
            return fh.read().strip()


class StandInTest(Home):
    """The machines service's handlers in the test's own process (its reach's process at hand), a machine `vm` whose
    reach is this Python."""

    def setUp(self):
        super().setUp()
        self.machines = service.Machines(self.home)
        self.closing.append(self.machines.close)
        self.machines.add("vm", [PY, "-"], self.there)
        self.assertTrue(until(lambda: self.state()["state"] == "reachable", 60), self.state())
        self.vm = self.reach()

    def state(self):
        return self.machines.state("vm")[0]

    def reach(self, token=None, **options):
        client = sv.Client(homes.machine_socket(self.home, "vm"), token or self.owner_token(), **options)
        self.closing.append(client.close)
        return client

    def read_until(self, client, name, needle, after=0, wait=20.0):
        got, end = b"", time.time() + wait
        while needle not in got and time.time() < end:
            data, start, after, reset, code = client.output(name, after, wait=1.0)
            got += data
            if code is not None:
                break
        return got, after

    def test_browse_lists_a_nested_folder_on_the_machine_through_its_link(self):
        """(1.11, step 35) The machines service's listing of machine `vm`: the program run once by its supervisor over the
        link, the folders in a nested folder there -- folders only, hidden ones left out -- and the machine's home folder
        by default; not listed, and a folder that is not there, each said as its own kind."""
        from lighthouse.utils import rpc
        nested = os.path.join(self.there, "work", "proj")
        for d in (os.path.join(nested, "build"), os.path.join(nested, ".cache")):
            os.makedirs(d)
        with open(os.path.join(nested, "README.md"), "w", encoding="utf-8") as fh:
            fh.write("x")
        got = self.machines.listing("vm", nested)
        self.assertEqual(got["folders"], ["build"])
        self.assertEqual(got["dir"], os.path.abspath(nested))   # (the folder as asked, a full path: never resolved)
        # the default: the machine's own user home folder (here, this runner's own, read only), as the machine says it
        home = self.machines.listing("vm")
        self.assertEqual(home["dir"], os.path.realpath(os.path.expanduser("~")))
        self.assertEqual(home["home"], os.path.realpath(os.path.expanduser("~")))
        with self.assertRaises(rpc.Invalid):
            self.machines.listing("vm", os.path.join(nested, "README.md"))
        with self.assertRaises(rpc.NotFound):
            self.machines.listing("nowhere", None)

    def test_the_bundle_is_sent_and_starts_the_machine_s_supervisor(self):
        state = self.state()
        self.assertEqual((state["started"], state["sent"], state["version"], state["tries"]),
                         (True, True, bundle.version(), 1))
        version_folder = os.path.join(self.there, "bundle", bundle.version())
        self.assertTrue(os.path.isfile(os.path.join(version_folder, "complete")))
        with open(os.path.join(self.there, "run", "supervisor.pid")) as fh:
            said = json.load(fh)
        self.assertEqual(said["pid"], state["pid"])
        self.assertTrue(said["script"].startswith(os.path.realpath(version_folder) + os.sep)
                        or said["script"].startswith(version_folder + os.sep), said["script"])
        self.assertEqual(sv.running(self.there), state["pid"])
        self.assertEqual(self.vm.hello["client"], "owner")
        self.assertEqual(os.path.realpath(self.vm.hello["home"]), os.path.realpath(self.there))
        self.assertEqual(oct(os.stat(homes.machines_file(self.home)).st_mode & 0o777), "0o600")
        self.assertEqual(oct(os.stat(homes.machine_run(self.home, "vm")).st_mode & 0o777), "0o700")
        self.assertEqual(store.load(self.home), [{"name": "vm", "reach": [PY, "-"], "home": self.there}])

    def way_back(self, *words, wait=False):
        """(27.3) back.py's client, as the home on that machine runs it, through its far end's run/back.sock."""
        argv = [PY, "-m", "lighthouse.core.link.back", os.path.join(self.there, "run", "back.sock"), *words]
        env = dict(ENV, PYTHONPATH=ROOT)
        if wait:
            return subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    cwd=ROOT, env=env)
        return subprocess.run(argv, input=b"", capture_output=True, cwd=ROOT, env=env, timeout=30)

    def test_the_way_back_runs_here_only_while_this_machine_is_lent_and_ends_when_taken_back(self):
        refused = self.way_back("echo", "here")
        self.assertEqual((refused.stdout, refused.returncode), (b"", 255))
        self.assertIn(b"not lent to the Lighthouse home on vm", refused.stderr)
        self.machines.served.kept.put("vm", {"code": "/g", "home": "~/.g", "lent": {"as": "mac1", "node": "/n"}})
        os.environ["LIGHTHOUSE_TEST_WHOSE"] = "this home's"
        try:
            ran = self.way_back("echo", "${LIGHTHOUSE_TEST_WHOSE:-none}", "${PATH:+path}")
        finally:
            del os.environ["LIGHTHOUSE_TEST_WHOSE"]
        self.assertEqual((ran.stdout, ran.returncode), (b"none path\n", 0), ran.stderr)
        long = self.way_back("sleep", "30", wait=True)
        vm = self.machines.machines["vm"]
        self.assertTrue(until(lambda: vm.backs, 10))
        self.machines.served._drop_lent("vm")
        self.assertEqual(long.wait(10), 255)
        self.assertEqual(vm.backs, set())
        self.assertIn(b"not lent", self.way_back("echo", "again").stderr)

    def test_a_process_started_through_its_socket_runs_there_under_its_home(self):
        code = "import os\nprint(os.getcwd()); print(os.environ.get('LIGHTHOUSE_SUPERVISOR'))"
        self.vm.start({"name": "where", "argv": [PY, "-c", code], "env": ENV, "output": "ring", "client": True})
        self.assertEqual(self.vm.wait("where", 20), 0)
        cwd, socket_there = self.vm.output("where", 0)[0].decode().split()
        self.assertEqual(os.path.realpath(cwd), os.path.realpath(self.there))
        with open(os.path.join(self.there, "run", "supervisor.pid")) as fh:
            self.assertEqual(socket_there, json.load(fh)["socket"])
        self.assertNotIn("where", [p["name"] for p in self.client.list()])      # not the home's

    def test_what_runs_there_uses_the_supervisor_s_client_from_the_bundle(self):
        folder = os.path.join(self.there, "bundle", bundle.version())
        code = ("import json, sys\nsys.path.insert(0, sys.argv[1])\nfrom lighthouse.core.clients import supervisor as sv\n"
                "sock, token = sv.supervised()\nc = sv.Client(sock, token)\n"
                "c.start({'name': 'mine', 'argv': ['sleep', '30'], 'env': {}})\n"
                "print(json.dumps({'file': sv.__file__, 'seen': [p['name'] for p in c.list()],\n"
                "                  'lighthouse': sorted(m for m in sys.modules if m.startswith('lighthouse'))}), flush=True)\n"
                "import time; time.sleep(30)")
        self.vm.start({"name": "client", "argv": [PY, "-I", "-S", "-c", code, folder], "env": ENV,
                       "output": "ring", "client": True})
        out, _ = self.read_until(self.vm, "client", b"}")
        said = json.loads(out)
        self.assertTrue(said["file"].startswith(folder), said["file"])
        self.assertEqual(said["seen"], ["mine"])
        self.assertEqual(said["lighthouse"], ["lighthouse", "lighthouse.core", "lighthouse.core.clients",
                                           "lighthouse.core.clients.supervisor"])

    def test_a_stream_carries_a_process_s_stdio_both_ways(self):
        self.vm.start({"name": "cat", "argv": ["cat"], "env": ENV, "output": "stream"})
        s = self.vm.stream("cat")
        self.closing.append(s.close)
        s.sendall(b"hello there\n")
        self.assertEqual(read_exactly(s, 12), b"hello there\n")
        big = os.urandom(3 * channels.WINDOW)                    # many of the link's windows, both ways
        threading.Thread(target=s.sendall, args=(big,), daemon=True).start()
        self.assertEqual(read_exactly(s, len(big), wait=60), big)

    def test_connect_reaches_a_port_there(self):
        listener = socket.socket()
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        port = free_port()
        listener.bind(("127.0.0.1", port))
        listener.listen(1)
        self.closing.append(listener.close)
        s = self.vm.connect(port=port)
        self.closing.append(s.close)
        conn, _ = listener.accept()
        self.closing.append(conn.close)
        s.sendall(b"over the link")
        self.assertEqual(read_exactly(conn, 13), b"over the link")
        conn.sendall(b"and back")
        self.assertEqual(read_exactly(s, 8), b"and back")

    def test_a_killed_link_leaves_what_runs_there_running_and_comes_back(self):
        count = "import time\nn = 0\nwhile True:\n    print(n, flush=True); n += 1; time.sleep(0.05)"
        got = self.vm.start({"name": "count", "argv": [PY, "-c", count], "env": ENV, "output": "ring"})
        self.vm.start({"name": "cat", "argv": ["cat"], "env": ENV, "output": "stream"})
        out, seq = self.read_until(self.vm, "count", b"\n20\n")
        machine = self.machines.machines["vm"]
        machine.proc.kill()                                        # the link's pipe: its reach killed
        self.assertTrue(until(lambda: self.state()["state"] == "unreachable", 20))
        self.assertIn("pipe", self.state()["why"])
        with self.assertRaises(sv.Gone):
            self.vm.call("ping", _wait=5)
        with self.assertRaises(sv.Refused) as refused:                 # (tried again after a second)
            sv.Client(homes.machine_socket(self.home, "vm"), self.owner_token())
        self.assertIn("unreachable since", str(refused.exception))
        os.kill(got["pid"], 0)                                         # it runs on
        self.assertTrue(until(lambda: self.state()["state"] == "reachable", 60), self.state())
        state = self.state()
        self.assertEqual((state["tries"], state["started"], state["sent"], state["pid"]),
                         (2, False, False, sv.running(self.there)))
        again = self.reach()
        more, _ = self.read_until(again, "count", b"\n%d\n" % (int(out.split()[-1]) + 40), after=seq)
        numbers = [int(n) for n in (out + more).split()]
        self.assertEqual(numbers, list(range(len(numbers))))          # nothing printed meanwhile lost
        s = again.stream("cat")
        self.closing.append(s.close)
        s.sendall(b"still there\n")
        self.assertEqual(read_exactly(s, 12), b"still there\n")

    def test_a_client_of_the_home_reaches_there_only_what_it_started(self):
        listener = socket.socket()
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        port = free_port()
        listener.bind(("127.0.0.1", port))
        listener.listen(4)
        self.closing.append(listener.close)
        code = ("import json, os, sys\nsys.path.insert(0, sys.argv[1])\n"
                "from lighthouse.core.clients import supervisor as sv\n"
                "me, other, port = sys.argv[2], sys.argv[3], int(sys.argv[4])\n"
                "c = sv.Client(sys.argv[5], os.environ['LIGHTHOUSE_SUPERVISOR_TOKEN'])\n"
                "c.start({'name': me + '-job', 'argv': ['sleep', '60'], 'env': {}})\n"
                "said = {'client': c.hello['client'], 'seen': sorted(p['name'] for p in c.list())}\n"
                "try:\n    c.stop(other + '-job'); said['stopped_other'] = True\n"
                "except sv.Refused:\n    said['stopped_other'] = False\n"
                "try:\n    c.connect(port=port).close(); said['connected'] = True\n"
                "except sv.Refused:\n    said['connected'] = False\n"
                "try:\n    sv.Client(sys.argv[5], os.environ['LIGHTHOUSE_SUPERVISOR_TOKEN'], acting=other); said['acted'] = True\n"
                "except sv.Refused:\n    said['acted'] = False\n"
                "print(json.dumps(said), flush=True)\nimport time; time.sleep(60)\n")
        said = {}
        for me, other, connect in (("a", "b", False), ("b", "a", True)):
            self.client.start({"name": me, "argv": [PY, "-c", code, ROOT, me, other, str(port),
                                                     homes.machine_socket(self.home, "vm")],
                               "env": ENV, "cwd": self.home, "client": True, "connect": connect, "output": "ring"})
            out = until(lambda: self.client.output(me, 0)[0].strip().endswith(b"}") and self.client.output(me, 0)[0])
            said[me] = json.loads(out)
        self.assertEqual(said["a"], {"client": "a", "seen": ["a-job"], "stopped_other": False, "connected": False,
                                     "acted": False})
        self.assertEqual(said["b"], {"client": "b", "seen": ["b-job"], "stopped_other": False, "connected": True,
                                     "acted": False})
        self.assertEqual({p["name"]: p["owner"] for p in self.vm.list()}, {"a-job": "a", "b-job": "b"})
        with self.assertRaises(sv.Refused) as refused:
            sv.Client(homes.machine_socket(self.home, "vm"), "not a token of anyone's")
        self.assertIn("not a token of the home's supervisor's", str(refused.exception))
        with self.assertRaises(sv.Refused):
            sv.Client(homes.machine_socket(self.home, "vm"), self.owner_token(), acting="owner")
        acting = self.reach(acting="b")                                # the home's owner may act as a client there
        self.assertEqual([p["name"] for p in acting.list()], ["b-job"])

    def test_a_machine_removed_is_no_longer_reached(self):
        self.vm.start({"name": "stays", "argv": ["sleep", "60"], "env": ENV})
        self.assertTrue(self.machines.remove("vm"))
        self.assertEqual(store.load(self.home), [])
        self.assertFalse(os.path.exists(homes.machine_socket(self.home, "vm")))
        self.assertEqual([p["state"] for p in sv.connect(self.there).list() if p["name"] == "stays"], ["running"])
        self.assertFalse(self.machines.remove("vm"))


def other_python():
    """A Python 3.9 or newer other than this one (the system's), to stand in for a machine's own, or None."""
    for path in ("/usr/bin/python3",):
        if os.access(path, os.X_OK) and os.path.realpath(path) != os.path.realpath(PY):
            said = subprocess.run([path, "-I", "-c", "import sys; print(sys.version_info >= (3, 9))"],
                                  capture_output=True, text=True, timeout=30)
            if said.stdout.strip() == "True":
                return path
    return None


class OtherPythonTest(Home):
    def test_the_bundle_runs_on_the_machine_s_own_python(self):
        other = other_python()
        if other is None:
            self.skipTest("no other Python 3.9 or newer here")
        machines = service.Machines(self.home)
        self.closing.append(machines.close)
        machines.add("old", [other, "-"], self.there)
        self.assertTrue(until(lambda: machines.state("old")[0]["state"] == "reachable", 60), machines.state("old"))
        said = subprocess.run([other, "-c", "import sys; print(list(sys.version_info[:3]))"], capture_output=True,
                              text=True, timeout=30).stdout.strip()
        self.assertEqual(json.loads(said), machines.state("old")[0]["python"])
        old = sv.Client(homes.machine_socket(self.home, "old"), self.owner_token())
        self.closing.append(old.close)
        old.start({"name": "cat", "argv": ["cat"], "env": ENV, "output": "stream"})
        s = old.stream("cat")
        self.closing.append(s.close)
        s.sendall(b"on its own Python\n")
        self.assertEqual(read_exactly(s, 18), b"on its own Python\n")


class ServiceTest(Home):
    """The machines service as `lighthouse start` runs it, and `lighthouse machines` through it."""

    def lighthouse(self, *args, wait=90):
        env = dict(os.environ, LIGHTHOUSE_HOME=self.home, PYTHONPATH=ROOT)
        return subprocess.run([PY, "-m", "lighthouse.cli", *args], cwd=self.tmp, env=env, capture_output=True,
                              text=True, timeout=wait)

    def test_lighthouse_machines_through_the_service(self):
        got = self.lighthouse("machines", "list")
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertIn("no machine but this one", got.stdout)
        got = self.lighthouse("machines", "add", "vm", "--home", self.there, PY, "-")
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertIn("vm added: reachable", got.stderr)
        listed = next(p for p in self.client.list() if p["name"] == service.NAME)    # started through the supervisor
        self.assertEqual((listed["state"], listed["labels"].get("kind")), ("running", "machines"))
        client = machines_client.connect(homes.machines_socket(self.home))
        try:
            feed = client.watch()
            first = next(iter(feed))
            self.assertEqual((first["name"], first["state"]), ("vm", "reachable"))
            feed.close()
        finally:
            client.rpc.close()
        got = self.lighthouse("machines", "list", "--json")
        self.assertEqual(json.loads(got.stdout)[0]["link"]["state"], "reachable")
        vm = sv.Client(homes.machine_socket(self.home, "vm"), self.owner_token())
        self.assertEqual(os.path.realpath(vm.hello["home"]), os.path.realpath(self.there))
        vm.close()
        self.assertNotEqual(self.lighthouse("machines", "add", "vm", PY).returncode, 0)          # its name taken
        self.assertNotEqual(self.lighthouse("machines", "add", "local", PY).returncode, 0)
        got = self.lighthouse("machines", "remove", "vm")
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertEqual(store.load(self.home), [])

    def test_the_service_keeps_the_machines_listed_as_it_starts(self):
        store.add(self.home, "vm", [PY, "-"], self.there)
        got = services.ensure(service.declared(), self.home, self.client, services.environment(self.home))
        self.assertTrue(got.answers, got.said)
        client = machines_client.connect(homes.machines_socket(self.home))
        try:
            self.assertTrue(until(lambda: client.state("vm")[0]["state"] == "reachable", 60))
        finally:
            client.rpc.close()
        services.stop(service.declared(), self.client)                 # its links closed: what runs there runs on
        self.assertTrue(sv.running(self.there))


class StopTest(Home):
    """The service stopped as the supervisor stops it (SIGTERM: an update's restart) ends within a few seconds -- not
    after its STOP_WAIT, when the supervisor would kill it: with a watch open on it (the platform's, always), and with a
    machine's link still starting (its reach not answering)."""

    def serve(self):
        sock = os.path.join(self.tmp, "m.sock")
        proc = subprocess.Popen([PY, "-P", "-m", "lighthouse.core.machines.service", "--home", self.home, "--socket",
                                 sock], cwd=self.tmp, env=dict(os.environ, PYTHONPATH=ROOT), stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True)
        self.closing.append(proc.kill)
        self.assertTrue(until(lambda: os.path.exists(sock) or proc.poll() is not None, 30))
        if proc.poll() is not None:
            self.fail(proc.communicate()[0])
        client = machines_client.connect(sock)
        self.closing.append(client.rpc.close)
        return proc, client

    def stop(self, proc):
        began = time.monotonic()
        proc.send_signal(signal.SIGTERM)
        out, _ = proc.communicate(timeout=60)
        return time.monotonic() - began, out

    def test_a_watch_open_on_it_ends_as_it_stops(self):
        proc, client = self.serve()
        feed = client.watch()
        ended = threading.Event()

        def read():
            try:
                for _ in feed:
                    pass
            except Exception:  # noqa: BLE001 - (its connection's end, before the fix)
                pass
            ended.set()
        threading.Thread(target=read, daemon=True).start()
        time.sleep(0.5)
        took, out = self.stop(proc)
        self.assertLess(took, 4.0, out)
        self.assertIn("stopped", out)
        self.assertTrue(ended.wait(5))

    def test_a_link_still_starting_has_its_reach_ended_as_it_stops(self):
        store.add(self.home, "vm", [PY, "-c", "import time; time.sleep(300)"], self.there)    # (never answers)
        proc, client = self.serve()
        self.assertTrue(until(lambda: client.state("vm")[0].get("tries", 0) >= 1, 30))
        time.sleep(1.0)                                                 # (its start reading the reach's pipe)
        took, out = self.stop(proc)
        self.assertLess(took, 8.0, out)


#: a reach that fails at once, as gcloud does when its login has lapsed -- its words on its standard error
LAPSED = [PY, "-c", "import sys; sys.stderr.write('ERROR: (gcloud.compute.ssh) There was a problem refreshing your "
          "current auth tokens: Reauthentication failed. cannot prompt during non-interactive execution.\\n"
          "Please run:\\n\\n  $ gcloud auth login\\n\\nto obtain new credentials.\\n'); sys.exit(1)"]


class TroubleTest(Home):
    """(1.4, "Step 25", 1, "Trouble") A machine whose reach fails: its state says what the reach wrote during the try
    and its cause in plain words, and when it is tried next; `retry` tries it at once, its backoff from the first again;
    a stop during the backoff's wait ends at once. (The service run as StopTest runs it.)"""

    serve = StopTest.serve
    stop = StopTest.stop

    def failing(self):
        store.add(self.home, "vm", LAPSED, self.there)
        proc, client = self.serve()
        # (its fourth try failed: its backoff now 8 s -- long enough that a wake is told from the wait's end)
        self.assertTrue(until(lambda: (client.state("vm")[0].get("next") or 0) - time.time() > 5, 30),
                        client.state("vm"))
        return proc, client

    def test_its_state_says_what_the_reach_wrote_and_the_cause(self):
        proc, client = self.failing()
        s = client.state("vm")[0]
        self.assertEqual(s["state"], "unreachable")
        self.assertTrue(s["said"].startswith("ERROR: (gcloud.compute.ssh)"), s["said"])
        self.assertIn("$ gcloud auth login", s["said"])
        self.assertNotIn("machines: ", s["said"])             # (the service's own line before it: not the reach's)
        self.assertIn("gcloud auth login", s["hint"])
        self.assertIn("its reach ended: 1", s["why"])

    def test_retry_tries_at_once_its_backoff_from_the_first_again(self):
        proc, client = self.failing()
        tries = client.state("vm")[0]["tries"]
        asked = time.time()
        client.retry("vm")
        self.assertTrue(until(lambda: client.state("vm")[0]["tries"] > tries, 3), client.state("vm"))
        s = until(lambda: (lambda s: s if s["next"] else None)(client.state("vm")[0]), 5)
        self.assertLess(time.time() - asked, 3.0)
        self.assertLess(s["next"] - time.time(), 2.0, s)      # (its backoff 1 s again, not 16)
        with self.assertRaises(Exception) as said:
            client.retry("nowhere")
        self.assertIn("no machine nowhere", str(said.exception))

    def test_a_stop_during_the_backoff_ends_at_once(self):
        proc, client = self.failing()
        took, out = self.stop(proc)
        self.assertLess(took, 4.0, out)


class FarPythonTest(unittest.TestCase):
    """What runs on another machine runs on its python3, 3.9 or later (DESIGN.md, step 23, section 5): the bundle, and
    what apps.place sends -- an app's folder (the executor's) and Lighthouse's SDK beside it. Python 3.11's tomllib is
    not there before 3.11: reading a manifest (a TOML file) is the home's alone, and says what it needs."""

    SDK = os.path.join(ROOT, "lighthouse", "sdk")
    EXECUTOR = os.path.join(ROOT, "apps", "executor")

    def far_files(self):
        out = [os.path.join(ROOT, f) for f in bundle.FILES]
        for top in (os.path.join(self.SDK, "lighthouse_app"), os.path.join(self.SDK, "lighthouse_interface"),
                    os.path.join(self.EXECUTOR, "executor")):
            for folder, _, names in os.walk(top):
                out += [os.path.join(folder, n) for n in names if n.endswith(".py")]
        return out

    def test_each_file_there_is_python_3_9(self):
        import ast
        files = self.far_files()
        self.assertGreater(len(files), 20)
        for path in files:
            with self.subTest(os.path.relpath(path, ROOT)), open(path, encoding="utf-8") as fh:
                ast.parse(fh.read(), path, feature_version=(3, 9))

    def test_the_executor_imports_with_no_tomllib_and_reading_a_manifest_says_what_it_needs(self):
        project = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, project, True)
        with open(os.path.join(project, "pyproject.toml"), "w") as fh:
            fh.write('[project]\nname = "x"\ndependencies = ["requests"]\n')
        code = ("import sys; sys.modules['tomllib'] = None; sys.path[:0] = sys.argv[1:3]\n"
                "import executor.commands, executor.backend\n"
                "from lighthouse_app import environment\n"
                "from lighthouse_interface.manifest import ManifestError, load\n"
                "try:\n    load(sys.argv[2])\nexcept ManifestError as exc:\n    print('manifest:', exc)\n"
                "try:\n    environment.dependencies(sys.argv[3])\nexcept environment.VenvError as exc:\n"
                "    print('environment:', exc)\n"
                "print('package:', environment.package(sys.argv[3]))\n")
        beside = os.path.join(project, "beside")                     # Lighthouse's own files beside the SDK, as placed
        for path in ("lighthouse/core/clients/supervisor.py",):            # (on_machine.ts's SDK_FILES)
            os.makedirs(os.path.dirname(os.path.join(beside, path)), exist_ok=True)
            shutil.copy(os.path.join(ROOT, path), os.path.join(beside, path))
        code = code.replace("sys.path[:0] = sys.argv[1:3]", "sys.path[:0] = sys.argv[1:3] + sys.argv[4:5]")
        ran = subprocess.run([PY, "-S", "-c", code, self.SDK, self.EXECUTOR, project, beside], capture_output=True,
                             text=True, env={"PATH": ENV["PATH"]}, timeout=60)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        said = dict(line.split(": ", 1) for line in ran.stdout.splitlines())
        self.assertIn("needs Python 3.11 or later (tomllib)", said["manifest"])
        self.assertIn("a requirements.txt beside it is read instead", said["environment"])
        self.assertEqual(said["package"], "None")


class ReachEndTest(unittest.TestCase):
    """A reach ended is ended whole: a wrapper's child -- `gcloud compute ssh` runs `ssh`, which holds the pipes --
    does not outlive it, as it would keep the link up."""

    def test_a_reach_s_whole_process_group_is_ended(self):
        wrapper = "import subprocess, sys; p = subprocess.Popen(['sleep', '300']); print(p.pid, flush=True); p.wait()"
        proc = subprocess.Popen([PY, "-c", wrapper], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                start_new_session=True)                 # as Machine.once starts a reach
        child = int(proc.stdout.readline())

        def gone():
            try:
                os.kill(child, 0)
            except ProcessLookupError:
                return True
            return False

        service.Machine._end(None, proc)  # type: ignore[arg-type]
        self.assertTrue(until(gone, 10))


if __name__ == "__main__":
    unittest.main()
