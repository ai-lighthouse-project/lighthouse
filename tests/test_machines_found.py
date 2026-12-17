"""Lighthouse instances found on machines, and machines this home uses as clients (DESIGN.md, "Step 34"; machines 1.7;
lighthouse/core/machines/probe.py, found.py, store.py): a machine listed before 1.7 is a client, and a reader before 1.7
reads a 1.7 file as it did; looking through a machine's Lighthouse folders finds each kind of instance, says what it
couldn't read, and only reads; adding a machine makes no instance (the user's, 2026-12-07) -- its folder there marked
as this home's and no client -- and `use` / `unuse` mark it so. A split home (step 42) is found as the server it is, at
its home, its data folder (its server's) no instance of its own; a folder holding either is refused as one holding a
home."""

import contextlib
import io
import json
import os
import queue
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
import machines_store_1_6 as older  # noqa: E402
from lighthouse.cli import machines as cli  # noqa: E402
from lighthouse.core import home as homes  # noqa: E402
from lighthouse.core.machines import found, probe, service, store  # noqa: E402
from test_machines import PY, Home, until  # noqa: E402


def _write(path, said):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(said, fh)


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="gx-st-")
        self.addCleanup(shutil.rmtree, self.home, True)

    def test_a_machine_listed_before_1_7_is_a_client_with_the_default_folders(self):
        _write(homes.machines_file(self.home), {"machines": [{"name": "vm", "reach": ["ssh", "vm", "python3"],
                                                             "home": "~/.lighthouse-node"}]})
        (vm,) = store.load(self.home)
        self.assertNotIn("used", vm)
        self.assertTrue(store.used(vm))
        self.assertEqual(store.folders(self.home, "vm"), store.FOLDERS)
        self.assertEqual(store.folders(self.home), store.FOLDERS)

    def test_a_reader_before_1_7_reads_a_1_7_file_as_it_did(self):
        store.add(self.home, "vm", ["ssh", "vm", "python3"], used=False, folders=["~/g"])
        store.add(self.home, "c1", ["ssh", "c1", "python3"], client=True)
        store.set_folders(self.home, store.LOCAL, ["~/here"])
        with open(homes.machines_file(self.home), encoding="utf-8") as fh:
            said = json.load(fh)
        self.assertEqual(said["local"], {"folders": ["~/here"]})
        self.assertEqual(said["machines"][0]["used"], False)
        got = older.load(self.home)
        self.assertEqual([(e["name"], e["reach"], e["home"], older.client(e)) for e in got],
                         [("vm", ["ssh", "vm", "python3"], "~/.lighthouse-node", False),
                          ("c1", ["ssh", "c1", "python3"], "~/.lighthouse-node", True)])

    def test_used_and_folders_said_and_kept(self):
        store.add(self.home, "vm", ["ssh", "vm", "python3"], used=False)
        self.assertFalse(store.used(store.load(self.home)[0]))
        self.assertTrue(store.used(store.set_used(self.home, "vm", True)))
        self.assertEqual(store.set_folders(self.home, "vm", [" ~/a ", "", "/b*"]), ["~/a", "/b*"])
        self.assertEqual(store.folders(self.home, "vm"), ["~/a", "/b*"])
        self.assertEqual(store.set_folders(self.home, "vm", []), store.FOLDERS)       # (none: the defaults again)
        self.assertTrue(store.used(store.load(self.home)[0]), "its folders said, it is still used")
        with self.assertRaises(KeyError):
            store.set_used(self.home, "nope", True)
        lent = store.add(self.home, "mac1", ["py", "-m", store.WAY_BACK, "/s", "python3"], used=False)
        self.assertTrue(store.used(lent), "one lent is a client however said")

    def test_a_client_with_no_window_is_kept_so(self):
        """(1.8, step 34c) `window` False kept on a client that joined with no window; absent otherwise -- and a reader
        before 1.8 reads the entry as it did."""
        store.add(self.home, "mac", ["ssh", "mac", "python3"], client=True, window=False)
        store.add(self.home, "mac2", ["ssh", "mac2", "python3"], client=True)
        got = {e["name"]: e for e in store.load(self.home)}
        self.assertEqual((got["mac"].get("window"), store.window(got["mac"])), (False, False))
        self.assertEqual(("window" in got["mac2"], store.window(got["mac2"])), (False, True))
        self.assertEqual([e["name"] for e in older.load(self.home)], ["mac", "mac2"])

    def test_lighthouse_machines_add_is_no_client_until_use(self):
        self.assertEqual(cli.add(self.home, "vm", ["ssh", "vm", "python3"], store.DEFAULT_HOME), 0)
        self.assertEqual(cli.add(self.home, "c2", ["ssh", "c2", "python3"], store.DEFAULT_HOME, use=True), 0)
        self.assertEqual([(e["name"], store.used(e)) for e in store.load(self.home)], [("vm", False), ("c2", True)])
        self.assertEqual(cli.used(self.home, "vm", True), 0)
        self.assertTrue(store.used(store.load(self.home)[0]))


def _tree(folder):
    """What is in `folder`, each file and folder's time, size and mode: changed if anything in it is."""
    out = {}
    for top, dirs, files in os.walk(folder):
        for n in dirs + files:
            p = os.path.join(top, n)
            st = os.lstat(p)
            out[p] = (st.st_mtime_ns, st.st_size, st.st_mode)
    out[folder] = os.lstat(folder).st_mtime_ns
    return out


class ProbeTest(unittest.TestCase):
    """A machine's Lighthouse folders as probe.py finds them: each kind, what it couldn't read, and nothing changed."""

    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="gx-pr-"))
        self.addCleanup(self._clean)
        t = self.tmp
        pid = {"pid": os.getpid()}
        # a home: this test's process its platform
        os.makedirs(os.path.join(t, "home"))
        open(os.path.join(t, "home", "log.db"), "w").close()   # (a home as it starts: its log, no machines.json yet)
        _write(os.path.join(t, "home", "id.json"), {"id": "h1"})
        _write(os.path.join(t, "home", "run", "address.json"), {"url": "http://127.0.0.1:4999", **pid})
        # a clients' folder: one client of srv, its window up, lent a node of its own
        cl = os.path.join(t, "clients", "srv")
        _write(os.path.join(cl, "client.json"), {"server": "srv", "as": "mac1", "started": 1.0})
        _write(os.path.join(cl, "run", "supervisor.pid"), pid)
        _write(os.path.join(cl, "windows", "srv", "run", "address.json"), {"url": "http://127.0.0.1:5000"})
        _write(os.path.join(cl, "servers.json"), {"servers": {"srv": {"home": "/srv/.lighthouse", "id": "s1",
                                                                       "joined": True}}})
        os.makedirs(os.path.join(cl, "windows", "srv", "node", "bundle"))           # (the client's own)
        os.makedirs(os.path.join(t, "home", "windows", "srv", "node", "bundle"))     # (the home's machine lent)
        # nodes: one marked by its server, one from before node.json (stopped)
        os.makedirs(os.path.join(t, "node-a", "bundle"))
        _write(os.path.join(t, "node-a", "node.json"), {"server": {"id": "h1"}, "as": "vm", "client": True})
        _write(os.path.join(t, "node-a", "run", "supervisor.pid"), pid)
        os.makedirs(os.path.join(t, "node-b", "bundle"))
        _write(os.path.join(t, "node-b", "run", "supervisor.pid"), {"pid": 2 ** 22 + 12345})
        os.makedirs(os.path.join(t, "empty"))
        os.makedirs(os.path.join(t, "shut", "inner"))
        os.chmod(os.path.join(t, "shut"), 0)
        self.folders = [os.path.join(t, "home"), os.path.join(t, "clients"), os.path.join(t, "node-*"),
                        os.path.join(t, "empty"), os.path.join(t, "shut"), os.path.join(t, "gone")]

    def _clean(self):
        os.chmod(os.path.join(self.tmp, "shut"), stat.S_IRWXU)
        shutil.rmtree(self.tmp, True)

    def _tree(self):
        return _tree(self.tmp)

    def test_each_kind_found_and_what_it_couldn_t_read_said(self):
        got = probe.look(self.folders)
        by = {(f["kind"], os.path.relpath(f["path"], self.tmp)): f for f in got["found"]}
        self.assertEqual(sorted(by), [("client", "clients/srv"), ("node", "home/windows/srv/node"), ("node", "node-a"),
                                      ("node", "node-b"), ("server", "home")],
                         "a client's own node part of it; a home's, its machine lent: an instance")
        server = by[("server", "home")]
        self.assertEqual((server["id"], server["running"], server["address"]), ("h1", True, "http://127.0.0.1:4999"))
        client = by[("client", "clients/srv")]
        self.assertEqual((client["server"], client["as"], client["running"], client["page"], client["server_id"],
                          client["server_home"]), ("srv", "mac1", True, "http://127.0.0.1:5000", "s1", "/srv/.lighthouse"))
        self.assertEqual(by[("node", "node-a")]["mark"]["server"], {"id": "h1"})
        self.assertTrue(by[("node", "node-a")]["running"])
        older_node = by[("node", "node-b")]
        self.assertIsNone(older_node["mark"], "a node from before node.json: its server not known, never guessed")
        self.assertFalse(older_node["running"])
        said = {os.path.relpath(s["folder"], self.tmp): s["why"] for s in got["said"]}
        self.assertEqual(said["empty"], "no Lighthouse found here")
        self.assertEqual(said["gone"], "not there")
        if os.getuid() != 0:
            self.assertTrue(said["shut"].startswith("couldn't be read"), said)

    def test_looking_only_reads(self):
        before = self._tree()
        probe.look(self.folders)
        self.assertEqual(self._tree(), before)

    def test_it_runs_on_a_machine_with_python_alone(self):
        with open(probe.__file__, encoding="utf-8") as fh:
            source = fh.read()
        got = subprocess.run([PY, "-I", "-c", source, json.dumps({"folders": self.folders})], capture_output=True,
                             text=True, timeout=60, cwd="/", env={"PATH": "/usr/bin:/bin"})
        self.assertEqual(got.returncode, 0, got.stderr)
        said = json.loads(got.stdout)
        self.assertEqual(sorted(f["kind"] for f in said["found"]), ["client", "node", "node", "node", "server"])


def _split(top, name="split", data=None):
    """A split home at top/NAME (step 42): its data.json naming its server's folder -- top/NAME-server, marked by
    role.json, the databases in it and its supervisor's pid and socket files -- or `data` (a folder, as said). Its page
    runs: this test's process."""
    home, server = os.path.join(top, name), os.path.join(top, f"{name}-server")
    homes.mark_server(server)
    for n in ("lighthouse.db", "log.db", os.path.join("run", "supervisor.sock")):
        os.makedirs(os.path.dirname(os.path.join(server, n)), exist_ok=True)
        open(os.path.join(server, n), "w").close()
    _write(os.path.join(server, "run", "supervisor.pid"), {"pid": os.getpid()})
    _write(os.path.join(home, "data.json"), {"folder": server if data is None else data})
    _write(os.path.join(home, "id.json"), {"id": f"{name}-id"})
    _write(os.path.join(home, "run", "address.json"), {"url": "http://127.0.0.1:4998", "pid": os.getpid()})
    return home, server


class SplitHomeProbeTest(unittest.TestCase):
    """(step 42) A split home as probe.py finds it: its home the server it is, `data` its server's folder; that folder
    no instance -- said where it is looked at alone, nothing where its home is found too; and a data.json that names no
    folder there, or none at all, said."""

    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="gx-sp-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home, self.server = _split(self.tmp)

    def test_its_home_found_as_the_server_it_is_and_its_data_folder_on_its_card(self):
        got = probe.look([os.path.join(self.tmp, "split*")])
        (one,) = got["found"]
        self.assertEqual((one["kind"], one["path"], one["id"], one["running"], one["port"], one["data"]),
                         ("server", self.home, "split-id", True, 4998, self.server))
        self.assertEqual(got["said"], [], "its data folder on its home's card: nothing more said of it")

    def test_a_moved_home_points_to_the_remote_server_and_does_not_list_its_replica_as_a_server(self):
        _write(os.path.join(self.server, "role.json"), {"role": "copy", "server": "/vm/data", "copy": "former"})
        got = probe.look([self.home, self.server])
        (one,) = got["found"]
        self.assertEqual((one["path"], one["data"], one["replica_of"]), (self.home, self.server, "/vm/data"))
        self.assertEqual(got["said"], [])

    def test_former_server_names_the_standby_that_now_serves_its_data(self):
        _write(os.path.join(self.server, "role.json"),
               {"role": "copy", "server": "/vm/standby/data", "copy": "former-promoted"})
        _write(os.path.join(self.server, "instances.json"), {"instances": {
            "unused": {"standby": True, "machine": "another", "copy": "other"},
            "promoted": {"standby": True, "machine": "vm", "copy": "promoted"},
        }})

        _write(os.path.join(self.server, "server-move.json"), {"phase": "fenced", "move": "promoted"})
        (one,) = found.look_here(self.home, [self.home])["found"]
        self.assertEqual((one["replica_machine"], one["replica_of"]), ("vm", "/vm/standby/data"))

        _write(os.path.join(self.server, "role.json"),
               {"role": "copy", "server": "/remote/data", "copy": "ordinary-replica"})
        (one,) = found.look_here(self.home, [self.home])["found"]
        self.assertEqual(one["replica_of"], "/remote/data")
        self.assertNotIn("replica_machine", one)

    def test_its_data_folder_looked_at_alone_is_no_instance_said_so(self):
        got = probe.look([self.server])
        self.assertEqual(got["found"], [], "no server, and no node for its supervisor's files")
        self.assertEqual(got["said"], [{"folder": self.server, "why": probe.DATA_SAID}])

    def test_a_whole_home_has_no_data_folder(self):
        os.makedirs(os.path.join(self.tmp, "whole"))
        open(os.path.join(self.tmp, "whole", "log.db"), "w").close()
        (one,) = probe.look([os.path.join(self.tmp, "whole")])["found"]
        self.assertEqual((one["kind"], one["data"]), ("server", None))

    def test_a_data_json_relative_to_its_home_and_one_that_names_no_folder_there(self):
        rel, _ = _split(self.tmp, "rel", data="../rel-server")
        gone, _ = _split(self.tmp, "gone", data=os.path.join(self.tmp, "nowhere"))
        bad, _ = _split(self.tmp, "bad")
        with open(os.path.join(bad, "data.json"), "w") as fh:
            fh.write("{not json")
        got = probe.look([rel, gone, bad])
        self.assertEqual({os.path.basename(f["path"]): (f["kind"], f["data"]) for f in got["found"]},
                         {"rel": ("server", os.path.join(self.tmp, "rel-server")),
                          "gone": ("server", os.path.join(self.tmp, "nowhere")), "bad": ("server", None)})
        said = {os.path.basename(s["folder"]): s["why"] for s in got["said"]}
        self.assertEqual(said["gone"], f"its data folder, {os.path.join(self.tmp, 'nowhere')}, is not there")
        self.assertTrue(said["bad"].startswith("couldn't read its data.json"), said)

    def test_it_runs_on_a_machine_with_python_alone_and_only_reads(self):
        with open(probe.__file__, encoding="utf-8") as fh:
            source = fh.read()
        before = _tree(self.tmp)
        got = subprocess.run([PY, "-I", "-c", source, json.dumps({"folders": [os.path.join(self.tmp, "split*")]})],
                             capture_output=True, text=True, timeout=60, cwd="/", env={"PATH": "/usr/bin:/bin"})
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertEqual([(f["kind"], f["data"]) for f in json.loads(got.stdout)["found"]], [("server", self.server)])
        self.assertEqual(_tree(self.tmp), before)


class FoundTest(Home):
    """The machines service's handlers here, a machine `vm` whose reach is this Python, added as the user adds one."""

    def setUp(self):
        super().setUp()
        # (the stand-in machine is this one: every folder looked through is the test's own, never the user's)
        patched = unittest.mock.patch.dict(os.environ, {"LIGHTHOUSE_CLIENTS": os.path.join(self.tmp, "c")})
        patched.start()
        self.closing.append(patched.stop)
        store.set_folders(self.home, store.LOCAL, [os.path.join(self.tmp, "nothing-here")])
        self.machines = service.Machines(self.home)
        self.closing.append(self.machines.close)
        self.machines.add("vm", [PY, "-"], self.there, used=False, folders=[self.there, os.path.join(self.tmp, "x*")])
        self.assertTrue(until(lambda: self.machines.state("vm")[0]["state"] == "reachable", 60))

    def mark(self):
        try:
            with open(os.path.join(self.there, found.NODE_MARK), encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, ValueError):
            return None

    def test_adding_a_machine_makes_no_instance(self):
        self.assertEqual([(e["name"], e["used"]) for e in self.machines.list()], [("vm", False)])
        self.assertTrue(until(lambda: self.mark() is not None, 30), "its folder there marked as this home's")
        self.assertEqual((self.mark()["client"], self.mark()["as"], self.mark()["server"]["id"]),
                         (False, "vm", found.home_id(self.home)))
        vm = next(f for f in self.machines.instances() if f["machine"] == "vm")
        self.assertIsNone(vm["error"], vm)
        self.assertEqual(vm["folders"], [self.there, os.path.join(self.tmp, "x*")])
        self.assertEqual([f for f in vm["found"] if f.get("kind") != "node" or (f.get("mark") or {}).get("client")],
                         [], "no server, no client, no node used as a client: no instance made")
        (node,) = vm["found"]
        self.assertEqual((os.path.realpath(node["path"]), node["mine"]), (os.path.realpath(self.there), True))
        self.assertEqual(vm["said"], [{"folder": os.path.join(self.tmp, "x*"), "why": "not there"}])

    def test_use_marks_its_folder_a_client_and_unuse_no_longer(self):
        self.assertTrue(until(lambda: self.mark() is not None, 30))
        told = queue.Queue()
        with self.machines.lock:
            self.machines.watchers.append(told)
        self.assertTrue(self.machines.use("vm")["used"])
        seen = told.get(timeout=5)
        self.assertEqual((seen["name"], seen["relisted"]), ("vm", True), "its watchers told: the list read again")
        self.assertTrue(until(lambda: (self.mark() or {}).get("client") is True, 30), self.mark())
        self.assertEqual(self.machines.folders("vm"), [self.there, os.path.join(self.tmp, "x*")])
        self.assertEqual(self.machines.folders(store.LOCAL), [os.path.join(self.tmp, "nothing-here")])
        vm = next(f for f in self.machines.instances() if f["machine"] == "vm")
        node = next(f for f in vm["found"] if f["kind"] == "node")
        self.assertEqual((node["mine"], node["running"], node["mark"]["client"]), (True, True, True))
        self.assertFalse(self.machines.unuse("vm")["used"])
        self.assertTrue(until(lambda: (self.mark() or {}).get("client") is False, 30), self.mark())
        from lighthouse.utils import rpc
        with self.assertRaises(rpc.NotFound):
            self.machines.use("nope")
        with self.assertRaises(rpc.NotFound):
            self.machines.folders("nope")

    def test_a_found_client_s_server_is_found_wherever_its_home_is(self):
        """(the user's) a client found whose server's home is in no folder searched: that home, as its join names it,
        looked through too -- the server found there, marked `followed`, the folder said; nothing else it holds."""
        far = os.path.join(self.tmp, "far", "srvhome")
        os.makedirs(os.path.join(far, "run"))
        open(os.path.join(far, "lighthouse.db"), "w").close()
        joined = os.path.join(self.tmp, "c", "srvX")
        os.makedirs(joined)
        with open(os.path.join(joined, "client.json"), "w") as fh:
            json.dump({"server": "srvX", "as": "mac"}, fh)
        with open(os.path.join(joined, "servers.json"), "w") as fh:
            json.dump({"servers": {"srvX": {"home": far, "port": 4999, "joined": True}}}, fh)
        here = next(f for f in self.machines.instances() if f["machine"] == store.LOCAL)
        client = next(o for o in here["found"] if o["kind"] == "client")
        self.assertEqual((client["server_home"], client["server_port"]), (far, 4999))
        server = next(o for o in here["found"] if o["kind"] == "server" and o["path"] == far)
        self.assertEqual((server["followed"], server["running"]), (True, False))
        self.assertEqual(here["followed"], [far])
        self.assertNotIn(far, here["folders"], "the machine's own folders as said: the followed one apart")
        # (its server found, nothing more to follow: one look)
        self.assertEqual(found.followed([here], found.home_id(self.home)), [])

    def test_a_split_home_found_here_and_followed_from_its_client_s_join(self):
        """(step 42) Through the service: a split home in a folder looked through, the server it is, with its data
        folder; one only a client's join names, found by following it all the same."""
        split, server = _split(self.tmp, "sp")
        far, far_server = _split(os.path.join(self.tmp, "far"), "fh")
        joined = os.path.join(self.tmp, "c", "fhsrv")
        _write(os.path.join(joined, "client.json"), {"server": "fhsrv", "as": "mac"})
        _write(os.path.join(joined, "servers.json"), {"servers": {"fhsrv": {"home": far, "id": "fh-id", "joined": True}}})
        store.set_folders(self.home, store.LOCAL, [os.path.join(self.tmp, "sp*")])
        here = next(f for f in self.machines.instances() if f["machine"] == store.LOCAL)
        servers = {o["path"]: o for o in here["found"] if o["kind"] == "server"}
        self.assertEqual((servers[split]["data"], servers[split]["id"]), (server, "sp-id"))
        self.assertEqual((servers[far]["data"], servers[far]["followed"]), (far_server, True))
        self.assertNotIn(server, servers, "its data folder no server of its own")
        self.assertEqual([s for s in here["said"] if s["folder"] in (server, far_server)], [])

    def test_one_not_reachable_says_so(self):
        self.machines.add("down", [PY, "-c", "import sys; sys.exit(3)"], os.path.join(self.tmp, "d"), used=False)
        down = next(f for f in self.machines.instances() if f["machine"] == "down")
        self.assertTrue(down["error"].startswith("down is "), down)
        self.assertEqual(down["found"], [])
        here = next(f for f in self.machines.instances() if f["machine"] == store.LOCAL)
        self.assertEqual(here["folders"], [os.path.join(self.tmp, "nothing-here"), self.home,
                                           os.path.join(self.tmp, "c")])


class StartsTest(unittest.TestCase):
    """(step 34) The starts the user asks for on the Lighthouses page (starts.py): what each would run, said first -- the
    folder and the exact command -- and refused, saying why, where it can't: a folder holding another Lighthouse, a port in
    use here; `lighthouse client connect --folder` the same, its client linked where every `lighthouse client` finds it; a
    start here run with none of this home's LIGHTHOUSE_* variables."""

    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="gx-sa-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = os.path.join(self.tmp, "home")
        os.makedirs(self.home)
        _write(os.path.join(self.home, "machines.json"), {"machines": []})
        open(os.path.join(self.home, "lighthouse.db"), "w").close()
        self.client = os.path.join(self.tmp, "cl")
        _write(os.path.join(self.client, "client.json"), {"server": "srv", "as": "mac1"})

    def free_port(self):
        import socket
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        return port

    def test_a_new_server_here_said_first_and_refused_where_it_can_t(self):
        from lighthouse.core.machines import starts
        port = self.free_port()
        new = os.path.join(self.tmp, "new")
        plan = starts.server_here(new, port)
        self.assertEqual(plan["command"], f"lighthouse --home {new} start --port {port} --no-open")
        self.assertEqual((plan["machine"], plan["folder"], plan["port"]), (store.LOCAL, new, port))
        self.assertEqual(plan["argv"][-7:], ["lighthouse.cli", "--home", new, "start", "--port", str(port), "--no-open"])
        self.assertFalse(os.path.exists(new), "said, nothing made")
        for folder, why in ((self.home, "holds a Lighthouse home already"),
                            (self.client, "holds the client of srv already")):
            with self.assertRaises(ValueError) as said:
                starts.server_here(folder, port)
            self.assertIn(why, str(said.exception))
        import socket
        held = socket.socket()
        held.bind(("127.0.0.1", 0))
        held.listen(1)
        self.addCleanup(held.close)
        with self.assertRaises(ValueError) as said:
            starts.server_here(new, held.getsockname()[1])
        self.assertIn("is in use here", str(said.exception))
        with self.assertRaises(ValueError):
            starts.server_here(new, 80)

    def test_a_client_of_a_server_elsewhere_starts_here_never_there(self):
        """The client of a server on machine vm runs `lighthouse client connect` here (its plan's machine), never a script
        over vm's reach."""
        from lighthouse.core.machines import starts
        machines = service.Machines.__new__(service.Machines)
        machines.home = self.home
        store.add(self.home, "vm", ["ssh", "vm", "python3"], used=False)
        ran = []
        machines.served = unittest.mock.Mock()
        machines.served._there.side_effect = lambda *a, **k: ran.append(("there", a)) or None
        machines.work = unittest.mock.Mock()
        machines.work._job.side_effect = lambda what, on, title, work: (ran.append(("job", on)), work(job))[0]
        job = unittest.mock.Mock()
        with unittest.mock.patch.object(starts, "run_here", side_effect=lambda argv, home, wait: (ran.append(
                ("here", argv[argv.index("connect") - 1:argv.index("connect") + 2])) or (0, "ok"))):
            machines.start("client", "vm", "/home/u/.lighthouse", os.path.join(self.tmp, "c"))
        self.assertEqual(ran, [("job", store.LOCAL), ("here", ["client", "connect", "vm"])])

    def test_a_client_of_a_server_on_this_machine_refused_saying_why(self):
        from lighthouse.utils import rpc
        machines = service.Machines.__new__(service.Machines)
        machines.home = self.home
        with self.assertRaises(rpc.Invalid) as said:
            machines.starting("client", store.LOCAL, self.home, os.path.join(self.tmp, "c"))
        self.assertIn("a client joins a server on another machine", str(said.exception))

    def test_a_found_server_started_by_its_own_lighthouse(self):
        from lighthouse.core.machines import starts
        plan = starts.found_server("vm", "/home/u/.lighthouse", 4200)
        self.assertEqual(plan["command"], "/home/u/.lighthouse/agents/bin/lighthouse --home /home/u/.lighthouse start "
                                          "--port 4200 --no-open")
        self.assertIn('"$h/agents/bin/lighthouse" --home "$h" start --port "$2"', starts.FOUND)

    def test_a_client_here_in_a_folder_said_first_and_refused_where_it_holds_another(self):
        from lighthouse.core.machines import starts
        f = os.path.join(self.tmp, "mine")
        plan = starts.client_here("gcpt", ["ssh", "vm", "python3"], "~/.lighthouse-livetest", f)
        self.assertEqual(plan["command"], f"lighthouse client connect gcpt --home '~/.lighthouse-livetest' --folder {f} "
                                          "ssh vm python3")
        with self.assertRaises(ValueError) as said:
            starts.client_here("gcpt", ["ssh", "vm", "python3"], "~/.lighthouse", self.home)
        self.assertIn("holds a Lighthouse home already", str(said.exception))
        with self.assertRaises(ValueError) as said:
            starts.client_here("gcpt", ["ssh", "vm", "python3"], "~/.lighthouse", self.client)
        self.assertIn("holds the client of srv already", str(said.exception))
        starts.client_here("srv", ["ssh", "srv", "python3"], "~/.lighthouse", self.client)   # (its own: connected again)

    def test_client_connect_folder_linked_where_lighthouse_client_finds_it_and_refused_where_held(self):
        from lighthouse.core.machines import client as C
        root = os.path.join(self.tmp, "root")
        mine = os.path.join(self.tmp, "elsewhere", "gcpt-client")
        link = C.placed("gcpt", mine, root)
        self.assertEqual(link, os.path.join(root, "gcpt"))
        self.assertTrue(os.path.islink(link) and os.path.realpath(link) == os.path.realpath(mine))
        self.assertEqual(C.placed("gcpt", mine, root), link, "the same folder again: kept")
        with self.assertRaises(ValueError) as said:
            C.placed("gcpt", os.path.join(self.tmp, "other"), root)
        self.assertIn("a client of gcpt is here already", str(said.exception))
        for folder, why in ((self.home, "a Lighthouse home"), (self.client, "the client of srv")):
            with self.assertRaises(ValueError) as said:
                C.placed("other", folder, root)
            self.assertIn(f"holds {why} already", str(said.exception))
        node = os.path.join(self.tmp, "node")
        os.makedirs(os.path.join(node, "bundle"))
        with self.assertRaises(ValueError) as said:
            C.placed("other", node, root)
        self.assertIn("holds a Lighthouse node", str(said.exception))

    def test_a_split_home_s_folders_refused_as_a_home_s(self):
        """(step 42) Its home -- data.json, no database of its own -- and its data folder -- role.json, the databases
        -- each refused as holding a home, by a new server's start, a client's, `--folder` and `lighthouse client connect`."""
        from lighthouse.cli import client as cli
        from lighthouse.core.machines import client as C
        from lighthouse.core.machines import starts
        split, server = _split(self.tmp)
        root = os.path.join(self.tmp, "root")
        for folder, what in ((split, "a Lighthouse home"), (server, "a Lighthouse home's data folder (its server's)")):
            self.assertEqual(C.held(folder), what)
            for refused in (lambda: starts.server_here(folder, self.free_port()),
                            lambda: starts.client_here("gcpt", ["ssh", "vm", "python3"], "~/.lighthouse", folder),
                            lambda: C.placed("gcpt", folder, root)):
                with self.assertRaises(ValueError) as said:
                    refused()
                self.assertIn(f"holds {what} already", str(said.exception))
        os.makedirs(root)
        for name, folder in (("srv1", split), ("srv2", server)):
            os.symlink(folder, os.path.join(root, name))
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(cli.connect(name, ["python3"], None, None, None, None, under=root), 1)
            self.assertIn("not a client's folder", err.getvalue())
        self.assertFalse(os.path.exists(os.path.join(split, "client.json")), "nothing written in it")

    def test_client_connect_takes_folder_as_its_own_not_the_reach_s(self):
        from lighthouse.cli import client as cli
        self.assertEqual(cli._split(["srv", "--home", "/h", "--folder", "/f", "ssh", "vm", "python3"]),
                         (["srv", "--home", "/h", "--folder", "/f"], ["ssh", "vm", "python3"]))
        self.assertEqual(cli._split(["srv", "--folder=/f", "python3"]), (["srv", "--folder=/f"], ["python3"]))

    def test_move_steps_arrive_while_the_subprocess_is_still_running(self):
        from lighthouse.core.machines import starts

        with tempfile.TemporaryDirectory() as tmp:
            ack = os.path.join(tmp, "ack")
            script = f"""
import os, sys, time
sys.path.insert(0, {ROOT!r})
from lighthouse.core.machines.starts import move_step

move_step("Preparing the destination")
deadline = time.monotonic() + 5
while not os.path.exists(sys.argv[1]) and time.monotonic() < deadline:
    time.sleep(0.01)
if not os.path.exists(sys.argv[1]):
    sys.exit("progress was not delivered before exit")
move_step("Starting replication")
sys.exit("could not reach the standby")
"""
            received = []

            def step(text):
                received.append(text)
                with open(ack, "w", encoding="utf-8"):
                    pass

            argv = [PY, "-c", starts.LOGIN_ENV, PY, "-c", script, ack]
            code, tail = starts.run_here(argv, None, 10, on_step=step)
        self.assertEqual(code, 1)
        self.assertEqual(received, ["Preparing the destination", "Starting replication"])
        self.assertEqual(tail, "could not reach the standby")

    def test_a_start_here_runs_with_none_of_this_home_s_variables(self):
        from lighthouse.core.machines import starts
        env = {"LIGHTHOUSE_HOME": "/mine", "LIGHTHOUSE_SUPERVISOR": "/s.sock", "LIGHTHOUSE_CLIENTS": "/clients",
               "AG_HOME": "/ag", "PYTHONPATH": "/p"}
        show = "import json, os; print(json.dumps({k: os.environ.get(k) for k in %r}))" % sorted(env)
        with unittest.mock.patch.dict(os.environ, env):
            code, tail = starts.run_here([PY, "-c", show], "/new-home", 30)
        self.assertEqual(code, 0, tail)
        self.assertEqual(json.loads(tail.splitlines()[-1]),
                         {"AG_HOME": None, "LIGHTHOUSE_CLIENTS": "/clients", "LIGHTHOUSE_HOME": "/new-home",
                          "LIGHTHOUSE_SUPERVISOR": None, "PYTHONPATH": None})


if __name__ == "__main__":
    unittest.main()
