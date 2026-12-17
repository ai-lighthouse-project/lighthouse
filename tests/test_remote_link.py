"""(DESIGN.md, step 45, R1) A server's sockets reached from a Lighthouse instance of it on another machine, over the link
the server holds -- the machine a local stand-in (its reach this Python, as tests/test_machines.py's), the instance's
home a folder of the test's own whose data.json names its data folder, relative to it. A scratch server's folder runs
its log service (the database service in its process), db-watch and router; its machines service lists the machine as
an instance. Then, through the far end's sockets in the instance's data folder (core/home.py's upstream_db_socket,
upstream_log_socket, router_socket): the database service reads and writes lighthouse.db, the write seen in the server's
file; the log service stores an event; the router joined as an instance would join it, calls passed both ways. A channel
to the server from a machine not listed as an instance is refused, and to anything but those three; with the link
killed, clients are told plainly at once (DbDown, LogDown, the router's link down), never left waiting, and the sockets
work again once the link is back. The server's supervisor runs its machines service (`server-machines`) only while an
instance is listed, `lighthouse restart --server-machines` restarts it there, and the far end's socket paths follow
core/home.py's rule, short and long. Each test's supervisors and the machine's far end end with it."""

import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.cli import server, supervised  # noqa: E402
from lighthouse.core import home as homes  # noqa: E402
from lighthouse.core.clients import log as log_client  # noqa: E402
from lighthouse.core.clients import supervisor as sv  # noqa: E402
from lighthouse.core.db import client as db_client  # noqa: E402
from lighthouse.core.db import changes, copy, server_move, write_gate  # noqa: E402
from lighthouse.core.link import attach  # noqa: E402
from lighthouse.core.machines import endpoints, machines_client, remote, service, store  # noqa: E402
from lighthouse.core.router.link import RouterLink  # noqa: E402
from lighthouse.utils import rpc  # noqa: E402

PY = sys.executable
ENV = {k: v for k, v in os.environ.items() if not k.startswith(("LIGHTHOUSE_", "AG_")) and k != "PYTHONPATH"}


def until(test, wait=30.0):
    end = time.time() + wait
    while time.time() < end:
        got = test()
        if got:
            return got
        time.sleep(0.05)
    return test()


def instance_home(root, name="i", data="d"):
    """A Lighthouse instance's home on "the machine": its data.json naming `data`, relative to it."""
    home = os.path.join(root, name)
    os.makedirs(home)
    with open(os.path.join(home, homes.DATA_FILE), "w", encoding="utf-8") as fh:
        json.dump({"folder": data}, fh)
    return home


def stop_supervisor(folder):
    pid = sv.running(folder)
    if pid is None:
        return
    try:
        if homes.is_server(folder):
            server.stop(folder, wait=20)
        else:
            client = sv.connect(folder)
            try:
                client.shutdown()
            finally:
                client.close()
            until(lambda: sv.running(folder) is None, 20)
    except Exception:  # noqa: BLE001
        pass
    if sv.running(folder) is not None and pid > 0:
        try:
            os.killpg(pid, signal.SIGKILL)                          # (each supervisor a session, a group, of its own)
        except OSError:
            pass


class SocketRuleTest(unittest.TestCase):
    """attach.py's copy of core/home.py's socket rule and data rule (it can't import them: it runs where Lighthouse is
    not installed): the same paths, a short folder's and one too long for a socket's."""

    def test_the_far_ends_sockets_are_where_core_home_says(self):
        tmp = os.path.realpath(tempfile.mkdtemp(prefix="gx-rs-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        short = instance_home(tmp, "i")
        long_ = instance_home(tmp, "i" * 60, data="d" * 30)
        for home in (short, long_):
            data = attach.data_folder(home)
            self.assertEqual(data, homes.data(home))
            got = dict((name, attach.socket_path(data, file)) for name, file in attach.SERVER_SOCKETS)
            self.assertEqual(got, {"db": homes.upstream_db_socket(home), "log": homes.upstream_log_socket(home),
                                   "router": homes.router_socket(home)})
            self.assertEqual([file for _, file in attach.SERVER_SOCKETS],
                             [homes.UPSTREAM_DB_SOCKET, homes.UPSTREAM_LOG_SOCKET, homes.ROUTER_SOCKET])
            for path in got.values():
                self.assertLess(len(os.fsencode(path)), homes.SOCKET_MAX)
        self.assertEqual(homes.upstream_db_socket(short), os.path.join(short, "d", "run", "upstream", "db.sock"))
        far = homes.upstream_db_socket(long_)                       # (too long: one file in the temporary folder)
        self.assertEqual(os.path.dirname(far), tempfile.gettempdir())
        self.assertRegex(os.path.basename(far), r"^lighthouse-[0-9a-f]{16}-upstream-db\.sock$")
        self.assertRegex(os.path.basename(homes.router_socket(long_)), r"^lighthouse-[0-9a-f]{16}-router\.sock$")

    def test_the_data_folder_as_core_home_reads_it(self):
        tmp = os.path.realpath(tempfile.mkdtemp(prefix="gx-rs-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        home = os.path.join(tmp, "h")
        os.makedirs(home)
        for said in (os.path.join(tmp, "abs"), "rel", "../up", "~/gx-r1-not-made"):
            with open(os.path.join(home, homes.DATA_FILE), "w", encoding="utf-8") as fh:
                json.dump({"folder": said}, fh)
            homes._data_seen.pop(home, None)
            self.assertEqual(attach.data_folder(home), homes.data(home), said)
        with open(os.path.join(home, homes.DATA_FILE), "w", encoding="utf-8") as fh:
            json.dump({"folder": " "}, fh)
        with self.assertRaisesRegex(ValueError, "names no folder"):
            attach.data_folder(home)
        os.unlink(os.path.join(home, homes.DATA_FILE))
        with self.assertRaisesRegex(ValueError, "is not there"):
            attach.data_folder(home)


class StoreTest(unittest.TestCase):
    """(machines 1.9) An instance listed: only its name, reach and home, and `instance`; never a client."""

    def test_an_instance_is_listed_as_one_and_is_never_a_client(self):
        home = tempfile.mkdtemp(prefix="gx-rst-")
        self.addCleanup(shutil.rmtree, home, True)
        self.assertEqual(store.instances(home), [])
        self.assertFalse(os.path.exists(homes.machines_file(home) + ".lock"), "nothing made by a look")
        entry = store.add(home, "vm", ["ssh", "vm", "python3"], "~/.lighthouse-vm", instance=True, used=True)
        self.assertEqual(entry, {"name": "vm", "reach": ["ssh", "vm", "python3"], "home": "~/.lighthouse-vm",
                                 "instance": True})
        store.add(home, "box", ["ssh", "box", "python3"])
        self.assertEqual([e["name"] for e in store.instances(home)], ["vm"])
        listed = {e["name"]: e for e in store.load(home)}
        self.assertEqual((store.instance(listed["vm"]), store.used(listed["vm"]), store.client(listed["vm"])),
                         (True, False, False))
        self.assertEqual((store.instance(listed["box"]), store.used(listed["box"])), (False, True))
        self.assertTrue(store.set_folders(home, "vm", ["~/x"]))
        self.assertTrue(store.instance({e["name"]: e for e in store.load(home)}["vm"]), "kept through a change")
        with self.assertRaisesRegex(ValueError, "no client"):
            store.check("vm2", ["ssh", "vm2", "python3"], "~/.g", client=True, instance=True)

    def test_only_a_servers_folder_lists_one(self):
        home = os.path.realpath(tempfile.mkdtemp(prefix="gx-rst-"))
        self.addCleanup(shutil.rmtree, home, True)
        machines = service.Machines(home)
        self.addCleanup(machines.close)
        with self.assertRaisesRegex(rpc.Refused, "only a server's folder lists its Lighthouse instances"):
            machines.add("vm", [PY, "-"], os.path.join(home, "i"), instance=True)
        self.assertEqual(store.load(home), [])


class Remote(unittest.TestCase):
    """A scratch server's folder `srv` running its log service, db-watch and router; a Lighthouse instance's home `inst`
    on "the machine", its data in `inst`/d."""

    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="gx-rl-"))     # (short: its sockets are in its folders)
        self.srv = os.path.join(self.tmp, "s")
        homes.mark_server(self.srv)
        self.inst = instance_home(self.tmp)
        self.data = os.path.join(self.inst, "d")
        self.closing = []
        self.addCleanup(self._end)
        got = server.start(self.srv)
        self.assertEqual([(e.service, e.answers) for e in got], [("log", True), ("db-watch", True), ("router", True)])

    def _end(self):
        for close in reversed(self.closing):
            try:
                close()
            except Exception:  # noqa: BLE001
                pass
        for folder in (self.srv, self.inst):
            stop_supervisor(folder)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def sockets(self):
        return {"db": homes.upstream_db_socket(self.inst), "log": homes.upstream_log_socket(self.inst),
                "router": homes.router_socket(self.inst)}

    def router_link(self, socket, instance, served):
        def serve(frm, op, args):
            served.append((frm, op, args))
            return {"by": instance, "op": op, "args": args}
        link = RouterLink(socket, instance, instance, self.tmp, serve, said=lambda text: None).start()
        self.closing.append(link.close)
        self.assertTrue(until(lambda: link.connected, 20), f"{instance} did not join the router at {socket}")
        return link


class PreparedStandbyLink(Remote):
    def test_handoff_promotes_a_linked_standby_and_reconnects_the_old_source(self):
        from test_db_copy_service import CopyBed

        self.server = self.srv
        os.makedirs(os.path.join(self.srv, "agents"))
        CopyBed.make_databases(self)
        copy.mark(self.data, self.srv, "standby1")
        role = copy.role(self.data)
        assert role is not None
        with open(os.path.join(self.data, homes.ROLE_FILE), "w") as marker:
            json.dump(dict(role, standby=True), marker)
        remote.list_copy(self.srv, "standby1", {"scope": "whole"})
        code = os.path.join(self.tmp, "code")
        os.makedirs(os.path.join(code, ".venv", "bin"))
        os.symlink(PY, os.path.join(code, ".venv", "bin", "python"))
        os.symlink(os.path.join(ROOT, "lighthouse"), os.path.join(code, "lighthouse"))
        remote._keep(self.srv, {"name": "standby", "standby": True, "link": "vm", "machine": "vm",
                                "copy": "standby1", "home": self.inst, "reach": [PY, "-"],
                                "code": code, "scope": "whole"})
        store.add(self.srv, "vm", [PY, "-"], self.inst, instance=True)
        self.assertTrue(server.ensure(self.srv))
        machines = machines_client.connect(homes.socket_path(self.srv, service.SOCKET))
        self.closing.append(machines.rpc.close)
        self.assertTrue(until(lambda: machines.state("vm")[0]["state"] == "reachable", 25), machines.state("vm"))
        path = write_gate.upstream_export_socket(self.inst)
        self.assertTrue(os.path.exists(path))
        probe_path = write_gate.upstream_probe_socket(self.inst)
        probe = write_gate.connect(self.inst, socket=probe_path)
        self.closing.append(probe.close)
        self.assertEqual(probe.call("check_standby", {"move": "standby1", "folder": self.srv}),
                         {"move": "standby1"})
        with self.assertRaisesRegex(rpc.Refused, "not registered"):
            probe.call("check_standby", {"move": "other", "folder": self.srv})
        with self.assertRaises(rpc.Error):
            write_gate.connect(self.inst, socket=path).close()

        with open(os.path.join(self.data, "log.db.copying"), "wb") as partial:
            partial.write(b"partial")
        standby = remote.Remote(self.srv)
        self.assertEqual(standby.standby_progress(standby.find("standby")),
                         {"positions": dict.fromkeys(copy.FILES), "transferring": {"log.db": 7}})
        server.start_standby(self.inst)
        self.assertTrue(until(lambda: all(copy.standby_positions(self.inst).values()), 20))
        homes.point_data(self.tmp, self.srv)
        second = os.path.join(self.tmp, "second")
        os.makedirs(second)
        homes.point_data(second, self.srv)
        local = self.router_link(homes.router_socket(self.tmp), "old-side", [])
        other = self.router_link(homes.router_socket(second), "other-side", [])
        self.closing.append(lambda: stop_supervisor(self.data))
        settings = service.Machines(self.tmp)
        self.closing.append(settings.close)
        with self.assertRaisesRegex(rpc.Invalid, "no matching pause"):
            settings.starting("abort-move", store.LOCAL, path="standby")
        gone = os.path.join(self.tmp, "handoff-away.sock")
        os.rename(probe_path, gone)
        os.symlink(homes.db_socket(self.srv), probe_path)
        try:
            with self.assertRaisesRegex(remote.RemoteError, "no handoff connection"):
                server.switch_standby(self.srv, "standby")
            self.assertEqual(write_gate.read_state(self.srv), ("open", ""))
        finally:
            os.unlink(probe_path)
            os.rename(gone, probe_path)
        with write_gate.connect(self.srv) as source:
            self.assertTrue(source.call("pause", {"move": "standby1", "wait": 1})["drained"])
        status = settings.starting("move-status", store.LOCAL, path="standby")
        self.assertTrue(status["can_resume"])
        abort = settings.starting("abort-move", store.LOCAL, path="standby")
        self.assertIn("server abort-switch", abort["command"])
        self.assertEqual(server.main(["abort-switch", "standby", "--folder", self.srv, "--home", self.tmp]), 0)
        self.assertEqual(write_gate.read_state(self.srv), ("open", ""))
        other.close()
        remote.list_copy(self.srv, "other-copy", {"scope": "whole"})
        with self.assertRaisesRegex(server.ServerError, "no staged route"):
            server.switch_standby(self.srv, "standby")
        self.assertEqual(write_gate.read_state(self.srv), ("open", ""))
        self.assertTrue(remote.unlist_copy(self.srv, "other-copy"))

        replica = instance_home(self.tmp, "remote")
        replica_data = homes.data(replica)
        copy.mark(replica_data, self.srv, "remote1")
        remote.list_copy(self.srv, "remote1", {"scope": {"groups": ["g"]}})
        offline = os.path.join(self.tmp, "replica-offline")
        reach = ["/bin/sh", "-c", f'test ! -e "{offline}" || exit 71; exec /bin/sh -c "$*"', "scratch", PY, "-"]
        remote._keep(self.srv, {"name": "remote", "link": "remote", "machine": "remote",
                                "copy": "remote1", "home": replica, "reach": reach, "code": code,
                                "scope": {"groups": ["g"]}})
        machines.add("remote", reach, replica, instance=True)
        self.assertTrue(until(lambda: machines.state("remote")[0]["state"] == "reachable", 15))
        replica_service = copy.serve(replica, threading.Event(), wait_ready=20)
        self.closing.append(replica_service.stop)
        replica_path = os.path.join(replica_data, "lighthouse.db")
        with self.assertRaisesRegex(server.ServerError, "no staged route.*remote"):
            server.switch_standby(self.srv, "standby")
        operation = server.remote(self.srv)
        operation.stage_replicas("standby")
        self.assertEqual(operation.unstaged_instances(operation.find("standby")), [])
        store.add(self.data, "remote", [PY, "-"], self.inst, instance=True)
        try:
            with self.assertRaisesRegex(remote.RemoteError, "standby already uses the link remote"):
                server.switch_standby(self.srv, "standby")
            self.assertEqual(write_gate.read_state(self.srv), ("open", ""))
        finally:
            store.remove(self.data, "remote")
        replica_writer = db_client.connect(replica_path, socket=homes.db_socket(replica), isolation_level=None)
        self.closing.append(replica_writer.close)
        replica_writer.execute("UPDATE folders SET name = 'first' WHERE id = 1")
        with open(offline, "w"):
            pass
        self.assertTrue(machines.remove("remote"))
        machines.add("remote", reach, replica, instance=True)
        self.assertTrue(until(lambda: not os.path.exists(homes.upstream_db_socket(replica)), 10))
        operation.stage_replicas("standby")  # The saved acknowledgement remains valid while offline.

        log_path = homes.log_db(self.srv)
        log = log_client.Client(homes.log_socket(self.srv))
        self.closing.append(log.close)
        refused = threading.Event()
        log_call = log.rpc.call

        def observe(op, *args, **kw):
            try:
                return log_call(op, *args, **kw)
            except rpc.Refused as exc:
                if op == "insert" and exc.details.get("server_move") is True:
                    refused.set()
                raise

        activate = remote.Remote.activate_standby
        with ThreadPoolExecutor(max_workers=1) as pool:
            writes = []

            def before_activate(operation, record, move, copy_id, source):
                with self.assertRaises(rpc.Error):
                    probe.call("checkpoints", {"move": move})
                with write_gate.connect(self.inst, socket=path) as exporter:
                    self.assertEqual(exporter.call("target", {"move": move}), "standby1")
                    with self.assertRaises(rpc.Error):
                        exporter.call("resume", {"move": move})
                pending = pool.submit(log.call, "insert", db=log_path, add_types=True,
                                      events=[{"type": "user_message", "payload": {}, "text": "held during switch"}])
                writes.append(pending)
                self.assertTrue(refused.wait(5))
                self.assertFalse(pending.done())
                activate(operation, record, move, copy_id, source)

            cli = ["switch", "standby", "--folder", self.srv, "--home", self.tmp]
            with patch.object(log.rpc, "call", observe), patch.object(remote.Remote, "activate_standby", before_activate):
                self.assertEqual(server.main(cli), 0)
            self.assertEqual(len(writes[0].result(timeout=10)["rows"]), 1)
            self.assertEqual(server.main(cli), 0)
        self.assertEqual(write_gate.read_state(self.srv), ("fenced", "standby1"))
        self.assertEqual(write_gate.read_state(self.data), ("open", "standby1"))

        self.assertEqual(copy.role(replica_data)["server"], self.srv)
        os.unlink(offline)
        self.assertTrue(until(lambda: copy.role(replica_data)["server"] == self.data, 30))
        replica_router = self.router_link(homes.router_socket(replica), "independent", [])
        self.assertEqual(replica_router.call("old-side", "probe", {}).get("by"), "old-side")
        replica_writer.execute("UPDATE folders SET name = 'replica rejoined' WHERE id = 1")
        with db_client.connect(replica_path, socket=homes.db_socket(replica), read_only=True) as reader:
            self.assertEqual(reader.execute("SELECT name FROM folders").fetchall(), [("replica rejoined",)])
        self.assertEqual(changes.copies(self.data)["remote1"]["scope"], {"groups": ["g"]})
        ready, status = server.moved_status(self.srv)
        self.assertTrue(ready, status)
        self.assertIn(f"server:        vm: {self.data}", status)
        self.assertIn(f"local replica: {self.srv}", status)
        self.assertTrue(until(lambda: "  replication:   caught up at the time of the check"
                              in server.moved_status(self.srv)[1], 10))

        local_path = os.path.join(self.srv, "lighthouse.db")
        with db_client.connect(local_path, socket=homes.db_socket(self.srv), isolation_level=None) as writer:
            writer.execute("INSERT INTO folders(group_name, name) VALUES ('g', 'after switch')")
        for folder in (self.srv, self.data):
            path = os.path.join(folder, "lighthouse.db")
            with db_client.connect(path, socket=homes.db_socket(folder), read_only=True) as reader:
                names = reader.execute("SELECT name FROM folders ORDER BY id").fetchall()
                self.assertEqual(names, [("replica rejoined",), ("after switch",)])
            with log_client.Client(homes.log_socket(folder)).rpc as reader:
                rows = reader.call("query", {"db": homes.log_db(folder)})["rows"]
                self.assertEqual([row["text"] for row in rows], ["held during switch"])

        self.assertTrue(until(lambda: local.connected, 10))
        observed = []
        self.router_link(homes.router_socket(self.data), "new-side", observed)
        self.assertEqual(local.call("new-side", "probe", {"side": "old"}).get("by"), "new-side")
        self.assertEqual(observed, [("old-side", "probe", {"side": "old"})])
        rejoined = self.router_link(homes.router_socket(second), "other-side", [])
        self.assertEqual(rejoined.call("new-side", "probe", {"side": "rejoined"}).get("by"), "new-side")
        with db_client.connect(local_path, socket=homes.db_socket(second), isolation_level=None) as writer:
            writer.execute("INSERT INTO folders(group_name, name) VALUES ('g', 'after reconnect')")
        with db_client.connect(os.path.join(self.data, "lighthouse.db"), socket=homes.db_socket(self.data),
                               read_only=True) as reader:
            self.assertEqual(reader.execute("SELECT name FROM folders ORDER BY id DESC LIMIT 1").fetchone(),
                             ("after reconnect",))

        stop_supervisor(self.srv)
        self.assertTrue(until(lambda: sv.running(self.srv) is None))
        self.assertTrue(server.moved_source(self.srv))
        ready, status = server.moved_status(self.srv)
        self.assertFalse(ready, status)
        self.assertIn("  link:          unavailable", status)
        self.assertTrue(server.ensure_moved_source(self.srv))
        self.assertTrue(until(lambda: local.connected, 10))
        self.assertEqual(local.call("new-side", "probe", {"side": "restarted"}).get("by"), "new-side")
        with db_client.connect(local_path, socket=homes.db_socket(self.srv), isolation_level=None) as writer:
            writer.execute("INSERT INTO folders(group_name, name) VALUES ('g', 'after restart')")
        with log_client.Client(homes.log_socket(self.srv)).rpc as reader:
            self.assertEqual([row["text"] for row in reader.call("query", {"db": log_path})["rows"]],
                             ["held during switch"])

        stop_supervisor(self.data)
        self.assertTrue(until(lambda: sv.running(self.data) is None))
        self.assertFalse(server.moved_status(self.srv)[0])
        start = ["start", "--folder", self.srv, "--home", self.tmp]
        with patch.object(remote.Remote, "start_moved_server", side_effect=remote.RemoteError("the VM is offline")):
            with patch.object(server, "say") as say:
                self.assertEqual(server.main(start), 1)
                say.assert_called_once_with("the VM is offline")
        self.assertEqual(write_gate.read_state(self.srv), ("fenced", "standby1"))
        self.assertEqual(server.main(start), 0)
        self.assertTrue(until(lambda: server.moved_status(self.srv)[0], 15), server.moved_status(self.srv)[1])
        self.assertEqual(write_gate.read_state(self.srv), ("fenced", "standby1"))
        self.assertTrue(until(lambda: local.connected and replica_router.connected, 15))

    def test_promotes_the_live_former_source_copy(self):
        from test_db_copy_service import CopyBed

        self.server = self.srv
        os.makedirs(os.path.join(self.srv, "agents"))
        CopyBed.make_databases(self)
        copy.mark(self.data, self.srv, "standby1")
        with open(os.path.join(self.data, homes.ROLE_FILE), "w") as marker:
            json.dump({"role": "copy", "copy": "standby1", "server": self.srv, "standby": True}, marker)
        remote.list_copy(self.srv, "standby1", {"scope": "whole"})
        code = os.path.join(self.tmp, "code")
        os.makedirs(os.path.join(code, ".venv", "bin"))
        os.symlink(PY, os.path.join(code, ".venv", "bin", "python"))
        os.symlink(os.path.join(ROOT, "lighthouse"), os.path.join(code, "lighthouse"))
        remote._keep(self.srv, {"name": "standby", "standby": True, "link": "vm", "machine": "vm",
                                "copy": "standby1", "home": self.inst, "reach": [PY, "-"],
                                "code": code, "scope": "whole"})
        store.add(self.srv, "vm", [PY, "-"], self.inst, instance=True)
        self.assertTrue(server.ensure(self.srv))
        self.closing.append(lambda: stop_supervisor(self.data))
        vm_home = instance_home(self.tmp, "vm-client", self.data)
        vm_client = sv.start(vm_home, watch_stdin=True, env=ENV)
        self.closing.append(lambda: stop_supervisor(vm_home))
        server.start_standby(self.inst)
        self.assertTrue(until(lambda: all(copy.standby_positions(self.inst).values()), 20))
        homes.point_data(self.tmp, self.srv)
        local = self.router_link(homes.router_socket(self.tmp), "old-side", [])
        activate = remote.Remote.activate_standby

        def switch_forward(name, destination):
            def activate_after_fence(operation, record, move, copy_id, folder):
                self.assertEqual(write_gate.read_state(self.srv), ("fenced", move))
                self.assertFalse(homes.is_server(destination))
                activate(operation, record, move, copy_id, folder)

            with patch.object(remote.Remote, "activate_standby", activate_after_fence):
                server.switch_standby(self.srv, name)

        switch_forward("standby", self.data)
        self.assertTrue(until(lambda: local.connected and server.moved_status(self.srv)[0], 15))
        vm = self.router_link(homes.router_socket(vm_home), "vm-client", [])
        vm_data_pid = sv.running(self.data)
        self.assertNotEqual(vm_data_pid, vm_client.pid)
        local_path = os.path.join(self.srv, "lighthouse.db")
        with db_client.connect(local_path, home=self.tmp, isolation_level=None) as writer:
            writer.execute("INSERT INTO folders(group_name, name) VALUES ('g', 'after forward move')")
        settings = service.Machines(self.tmp)
        self.addCleanup(settings.close)
        ready = settings.starting("move-status", store.LOCAL, path="this-client")
        self.assertTrue(ready["ready"], ready)
        self.assertEqual(ready["standbys"][0]["folder"], self.srv)
        switch = ["switch", "this-client", "--home", self.tmp]
        remote_return = remote.Remote.return_source
        promote = server.promote_standby

        def switch_return(destination, expected_exit):
            def promote_after_fence(home, move, copy_id, former_home, **kwargs):
                self.assertEqual(write_gate.read_state(destination), ("fenced", move))
                self.assertNotEqual(write_gate.read_state(self.srv)[0], "open")
                return promote(home, move, copy_id, former_home, **kwargs)

            with patch.object(server, "promote_standby", promote_after_fence):
                self.assertEqual(server.main(switch), expected_exit)

        def interrupt_conversion(operation, record, route, action):
            if action == "finish":
                with patch.object(server_move, "reuse_as_copy", side_effect=server.ServerError("interrupted")):
                    server.finish_return_source(route["source"], route)
            else:
                remote_return(operation, record, route, action)

        with patch.object(remote.Remote, "return_source", interrupt_conversion):
            switch_return(self.data, 1)
        self.assertTrue(settings.starting("move-status", store.LOCAL, path="this-client")["ready"])
        self.assertEqual(server.main(switch), 0)
        route = endpoints.return_route(self.srv)
        self.assertIsNotNone(route)
        returned = route["move"]
        self.assertEqual(write_gate.read_state(self.srv), ("open", returned))
        self.assertEqual(write_gate.read_state(self.data), ("fenced", returned))
        self.assertEqual(copy.role(self.data)["server"], self.srv)
        self.assertFalse(os.path.islink(homes.router_socket(self.srv)))
        self.assertEqual(sv.running(vm_home), vm_client.pid)
        self.assertEqual(sv.running(self.data), vm_data_pid)
        stop_supervisor(self.data)
        self.assertIsNone(sv.running(self.data))
        self.assertEqual(server.main(["start", "--home", vm_home]), 0)
        self.assertNotEqual(sv.running(self.data), vm_data_pid)
        self.assertEqual(sv.running(vm_home), vm_client.pid)
        self.assertTrue(until(lambda: local.connected and vm.connected, 20))
        self.assertEqual(vm.call("old-side", "probe", {"side": "vm"}).get("by"), "old-side")
        with db_client.connect(os.path.join(self.data, "lighthouse.db"), socket=homes.db_socket(vm_home),
                               isolation_level=None) as writer:
            writer.execute("INSERT INTO folders(group_name, name) VALUES ('g', 'after return')")
            self.assertEqual(writer.execute("SELECT name FROM folders ORDER BY id DESC LIMIT 2").fetchall(),
                             [("after return",), ("after forward move",)])

        # Retire the first VM replica before preparing a new standby. The
        # return path currently requires the source's only replica.
        stop_supervisor(self.data)
        self.assertTrue(remote.unlist_copy(self.srv, "standby1"))
        self.assertTrue(remote._drop(self.srv, "standby"))
        next_home = instance_home(self.tmp, "next-standby", "data")
        next_data = homes.data(next_home)
        self.closing.append(lambda: stop_supervisor(next_home))
        self.closing.append(lambda: stop_supervisor(next_data))
        copy.mark(next_data, self.srv, "standby2")
        with open(os.path.join(next_data, homes.ROLE_FILE), "w", encoding="utf-8") as marker:
            json.dump({"role": "copy", "copy": "standby2", "server": self.srv, "standby": True}, marker)
        # A reused machine may also hold the old return's routing metadata.
        for name in ("server-return.json", "server-return-positions.json"):
            shutil.copyfile(os.path.join(self.data, name), os.path.join(next_data, name))
        remote.list_copy(self.srv, "standby2", {"scope": "whole"})
        remote._keep(self.srv, {"name": "next", "standby": True, "link": "next", "machine": "next",
                                "copy": "standby2", "home": next_home, "reach": [PY, "-"],
                                "code": code, "scope": "whole"})
        machine_client = machines_client.connect(homes.socket_path(self.srv, service.SOCKET))
        try:
            self.assertTrue(machine_client.remove("vm"))
            machine_client.add("next", [PY, "-"], next_home, instance=True)
        finally:
            machine_client.rpc.close()
        server.start_standby(next_home)
        self.assertTrue(until(lambda: all(copy.standby_positions(next_home).values()), 20))

        switch_forward("next", next_data)
        self.assertEqual(write_gate.read_state(self.srv), ("fenced", "standby2"))
        self.assertEqual(write_gate.read_state(next_data), ("open", "standby2"))
        self.assertEqual(write_gate.read_state(self.data), ("fenced", returned))
        with db_client.connect(os.path.join(next_data, "lighthouse.db"), socket=homes.db_socket(next_home),
                               isolation_level=None) as writer:
            writer.execute("INSERT INTO folders(group_name, name) VALUES ('g', 'second forward')")
        self.assertTrue(settings.starting("move-status", store.LOCAL, path="this-client")["ready"])
        with patch.object(remote.Remote, "return_source", interrupt_conversion):
            switch_return(next_data, 1)
        second_return = endpoints.return_route(self.srv)
        with open(os.path.join(next_data, "server-return-positions.json"), encoding="utf-8") as saved:
            self.assertEqual(json.load(saved)["move"], second_return["move"])
        self.assertEqual(write_gate.read_state(self.srv), ("open", second_return["move"]))
        self.assertEqual(write_gate.read_state(next_data), ("fenced", second_return["move"]))
        self.assertTrue(settings.starting("move-status", store.LOCAL, path="this-client")["ready"])
        self.assertEqual(server.main(switch), 0)
        self.assertEqual(second_return["prior"], "standby2")
        self.assertNotEqual(second_return["move"], returned)
        self.assertEqual(write_gate.read_state(self.srv), ("open", second_return["move"]))
        self.assertEqual(write_gate.read_state(next_data), ("fenced", second_return["move"]))
        self.assertEqual(write_gate.read_state(self.data), ("fenced", returned))
        with db_client.connect(os.path.join(next_data, "lighthouse.db"), socket=homes.db_socket(next_home),
                               isolation_level=None) as writer:
            writer.execute("INSERT INTO folders(group_name, name) VALUES ('g', 'second return')")
            self.assertEqual(writer.execute("SELECT name FROM folders ORDER BY id DESC LIMIT 1").fetchone(),
                             ("second return",))
        with db_client.connect(local_path, socket=homes.db_socket(self.tmp), isolation_level=None) as reader:
            self.assertEqual(reader.execute("SELECT name FROM folders ORDER BY id").fetchall(), [
                ("first",), ("after forward move",), ("after return",), ("second forward",), ("second return",),
            ])



class ExistingClientMove(Remote):
    def test_moves_onward_and_back_without_restarting_clients_or_losing_peer_routes(self):
        from lighthouse.cli import server_clients
        from test_db_copy_service import CopyBed

        self.server = self.srv
        os.makedirs(os.path.join(self.srv, "agents"))
        CopyBed.make_databases(self)
        source_home = instance_home(self.tmp, "source-client", self.srv)
        peers = {"first": self.inst, "next": instance_home(self.tmp, "next-client"),
                 "scoped": instance_home(self.tmp, "scoped-client")}
        reach = [PY, "-"]
        offline = os.path.join(self.tmp, "peer-offline")
        transport = os.path.join(self.tmp, "peer-transport")
        with open(transport, "w", encoding="utf-8") as script:
            script.write(f"""#!{PY}
import os, subprocess, sys, time
offline = {offline!r}
if os.path.exists(offline):
    sys.exit(1)
child = subprocess.Popen(["/bin/sh", "-c", "exec " + " ".join(sys.argv[1:])])
while child.poll() is None and not os.path.exists(offline):
    time.sleep(0.05)
if child.poll() is None:
    child.terminate()
sys.exit(child.wait())
""")
        os.chmod(transport, 0o700)
        for name, client_home in peers.items():
            scope = {"groups": ["g"]} if name == "scoped" else "whole"
            client_data = homes.data(client_home)
            ident = homes.home_id(client_home)
            remote.list_copy(self.srv, ident, {"scope": scope, "home": client_home})
            copy.mark(client_data, self.srv, ident)
            client_reach = [transport, PY] if name == "scoped" else reach
            remote._keep(self.srv, {"name": name, "machine": name, "link": name, "copy": ident,
                                    "home": client_home, "reach": client_reach, "code": ROOT, "scope": scope})
            store.add(self.srv, name, client_reach, client_home, instance=True)
            store.add(client_home, "original-machine", reach, source_home)
            self.closing.append(lambda folder=client_data: stop_supervisor(folder))
            self.closing.append(lambda home=client_home: stop_supervisor(home))
        store.add(peers["next"], "first-machine", reach, peers["first"])
        store.add(peers["first"], "next-machine", reach, peers["next"])
        for name in ("first", "next"):
            store.add(source_home, name + "-machine", reach, peers[name])
        self.closing.append(lambda: stop_supervisor(source_home))
        supervisors = {client_home: sv.start(client_home, env=ENV, watch_stdin=True)
                       for client_home in [source_home, *peers.values()]}
        clients = {client_home: process.pid for client_home, process in supervisors.items()}
        self.assertTrue(server.ensure(self.srv))
        for client_home in supervisors:
            connection = sv.connect(client_home)
            try:
                self.assertTrue(supervised.log_service(connection, client_home, ENV, ROOT))
            finally:
                connection.close()
        full = ["first", "next"]
        for name in full:
            self.assertTrue(until(lambda: all(copy.standby_positions(peers[name]).values()), 20))

        def call(action, name, client_home):
            return server.main([action, name, "--home", client_home])

        def write(client_home, text):
            db_path = os.path.join(homes.data(client_home), "lighthouse.db")
            with db_client.connect(db_path, socket=homes.db_socket(client_home), isolation_level=None) as writer:
                writer.execute("INSERT INTO folders(group_name, name) VALUES ('g', ?)", (text,))
                self.assertEqual(writer.execute("SELECT name FROM folders ORDER BY id DESC LIMIT 1").fetchone(), (text,))

        self.assertEqual(call("prepare-client", "scoped", source_home), 1)
        with patch.object(server_clients, "build", return_value="different-revision"):
            self.assertEqual(call("prepare-client", "first", source_home), 1)
        self.assertEqual(write_gate.client_plan(self.srv), {})
        self.assertEqual(call("prepare-client", "first", source_home), 0)
        self.assertEqual(call("abort-switch", "first", source_home), 0)
        self.assertEqual(write_gate.client_plan(self.srv), {})
        with ThreadPoolExecutor() as pool:
            competing = [pool.submit(call, "prepare-client", name, source_home) for name in full]
            self.assertEqual(sorted(r.result() for r in competing), [0, 1])
        prepared = write_gate.client_plan(self.srv)
        first = prepared["target"]
        next_name = next(name for name in full if name != first)
        destination = peers[first]

        # Membership changes after readiness must invalidate the acknowledged plan.
        self.assertTrue(server_clients.status(self.srv, first)["ready"])
        target_data = homes.data(destination)
        promote = server_clients._call

        def add_peer_during_pause(target, action, plan):
            result = promote(target, action, plan)
            if action == "positions":
                self.assertEqual(write_gate.read_state(self.srv), ("paused", prepared["move"]))
                remote.list_copy(self.srv, "late-peer", {"scope": "whole"})
            return result

        with patch.object(server_clients, "_call", side_effect=add_peer_during_pause):
            self.assertEqual(call("switch", first, source_home), 1)
        self.assertEqual(write_gate.read_state(self.srv), ("open", ""))
        self.assertTrue(remote.unlist_copy(self.srv, "late-peer"))
        write(source_home, "before first move")

        def interrupt(target, action, plan):
            if action == "promote":
                self.assertEqual(write_gate.read_state(self.srv), ("fenced", plan["move"]))
                self.assertFalse(homes.is_server(target_data))
                raise server.ServerError("interrupted after fencing")
            return promote(target, action, plan)

        # The acknowledged peer is unreachable while switching. Its client stays up.
        peer_home = peers["scoped"]
        with open(offline, "w", encoding="utf-8"):
            pass
        self.assertTrue(until(lambda: not db_client.ping(homes.upstream_db_socket(peer_home), timeout=0.5), 15))
        with patch.object(server_clients, "_call", side_effect=interrupt):
            self.assertEqual(call("switch", first, source_home), 1)
        self.assertEqual(call("switch", first, source_home), 0)
        self.assertEqual(write_gate.read_state(target_data), ("open", prepared["move"]))
        self.assertEqual(write_gate.read_state(self.srv), ("fenced", prepared["move"]))
        write(source_home, "after first move")
        stop_supervisor(self.srv)
        self.assertEqual(server.main(["start", "--home", source_home]), 0)
        write(source_home, "after former data supervisor restart")
        os.unlink(offline)
        self.assertTrue(until(lambda: copy.role(homes.data(peer_home))["server"] == target_data, 20))

        self.assertEqual(call("prepare-client", next_name, destination), 0)

        def interrupt_conversion(*args, **kwargs):
            self.assertEqual(write_gate.read_state(target_data)[0], "fenced")
            self.assertEqual(write_gate.read_state(homes.data(peers[next_name]))[0], "open")
            self.assertFalse(os.path.exists(write_gate.socket_path(target_data)))
            raise server.ServerError("interrupted after stopping former data services")

        with patch.object(server_move, "reuse_as_copy", side_effect=interrupt_conversion):
            self.assertEqual(call("switch", next_name, destination), 1)
        self.assertEqual(call("switch", next_name, destination), 0)
        onward = write_gate.client_plan(target_data)
        final_data = homes.data(peers[next_name])
        self.assertEqual(write_gate.read_state(target_data), ("fenced", onward["move"]))
        self.assertEqual(write_gate.read_state(final_data), ("open", onward["move"]))
        self.assertTrue(until(lambda: copy.role(self.srv)["server"] == final_data, 20))
        self.assertEqual(changes.copies(final_data)[homes.home_id(peer_home)]["scope"], {"groups": ["g"]})
        write(source_home, "after onward move")
        # The initial source is again eligible through the same registered-client flow.
        initial = homes.home_id(source_home)
        final_home = peers[next_name]
        self.assertEqual(call("prepare-client", initial, final_home), 0)
        self.assertEqual(call("switch", initial, final_home), 0)
        returning = write_gate.client_plan(final_data)
        self.assertEqual(write_gate.read_state(self.srv), ("open", returning["move"]))
        self.assertEqual(write_gate.read_state(final_data), ("fenced", returning["move"]))
        write(final_home, "after return to initial client")
        self.assertEqual({home: sv.running(home) for home in clients}, clients)



class RegisteredOneWayMove(Remote):
    def test_only_original_authority_dials_during_registered_round_trip(self):
        from contextlib import closing, redirect_stderr
        from io import StringIO

        from lighthouse.cli import server_clients, server_link_return
        from lighthouse.core.machines import move_link
        from test_db_copy_service import CopyBed

        self.server = self.srv
        os.makedirs(os.path.join(self.srv, "agents"))
        CopyBed.make_databases(self)
        mac = instance_home(self.tmp, "mac-client", self.srv)
        vm = self.inst
        reach = [PY, "-"]
        denied = os.path.join(self.tmp, "reverse-dial-denied")
        with open(denied, "w", encoding="utf-8") as transport:
            transport.write("#!/bin/sh\nprintf '%s\\n' 'reverse dial denied' >&2\nexit 1\n")
        os.chmod(denied, 0o700)
        refused_reach = [denied, PY]
        store.add(vm, "mac", refused_reach, mac)

        def register(folder, name, home, transport, scope="whole"):
            ident = homes.home_id(home)
            remote.list_copy(folder, ident, {"scope": scope, "home": home})
            copy.mark(homes.data(home), folder, ident)
            remote._keep(folder, {"name": name, "machine": name, "link": name, "copy": ident,
                                  "home": home, "reach": transport, "code": ROOT, "scope": scope})
            store.add(folder, name, transport, home, instance=True)
            return ident

        vm_id = register(self.srv, "vm", vm, reach)
        scoped = instance_home(self.tmp, "scoped-client")
        scope = {"groups": ["g"]}
        scoped_id = register(self.srv, "scoped", scoped, reach, scope=scope)
        self.closing.append(lambda: stop_supervisor(scoped))
        self.closing.append(lambda: stop_supervisor(mac))
        self.closing.append(lambda: stop_supervisor(self.data))
        clients = {home: sv.start(home, env=ENV, watch_stdin=True).pid for home in (mac, vm, scoped)}
        self.assertTrue(server.ensure(self.srv))
        for home in (vm, scoped):
            with closing(sv.connect(home)) as supervisor:
                self.assertTrue(supervised.log_service(supervisor, home, ENV, ROOT))
        self.assertTrue(until(lambda: all(copy.standby_positions(vm).values()), 20))

        def call(action, name, home=mac):
            return server.main([action, name, "--home", home])

        def write(home, text):
            data = os.path.join(homes.data(home), "lighthouse.db")
            with closing(db_client.connect(data, socket=homes.db_socket(home), isolation_level=None)) as conn:
                conn.execute("INSERT INTO folders(group_name, name) VALUES ('g', ?)", (text,))
                self.assertEqual(conn.execute("SELECT name FROM folders ORDER BY id DESC LIMIT 1").fetchone(),
                                 (text,))

        def assert_write_fenced(home):
            data = os.path.join(homes.data(home), "lighthouse.db")
            with patch.object(db_client, "MOVE_WAIT", 0):
                with self.assertRaisesRegex(sqlite3.OperationalError, "paused for a move"):
                    with closing(db_client.connect(data, socket=homes.db_socket(home), isolation_level=None)) as conn:
                        conn.execute("INSERT INTO folders(group_name, name) VALUES ('g', 'must be refused')")

        write(vm, "before forward")
        peer = instance_home(self.tmp, "unreachable-peer")
        peer_id = register(self.srv, "unreachable", peer, refused_reach)
        self.assertEqual(call("prepare-client", "vm"), 1)
        self.assertEqual(write_gate.read_state(self.srv), ("open", ""))
        self.assertEqual(write_gate.client_plan(self.srv), {})
        store.remove(self.srv, "unreachable")
        remote._drop(self.srv, "unreachable")
        remote.unlist_copy(self.srv, peer_id)

        self.assertEqual(call("prepare-client", "vm"), 0)
        forward = write_gate.client_plan(self.srv)
        pair = forward["former"]["move_link"]
        with self.assertRaises(OSError):
            move_link.serve_channel(self.data, pair, {"pair": pair["id"], "move": forward["move"], "service": "db"})
        wrong = dict(pair, peer=dict(pair["peer"], copy="f" * 32))
        with self.assertRaises(ValueError):
            move_link.check_plan(self.data, wrong, forward)
        forward_call = server_clients._call

        def interrupted(target, action, plan):
            if action == "promote":
                self.assertEqual(write_gate.read_state(self.srv), ("fenced", forward["move"]))
                self.assertFalse(homes.is_server(self.data))
                assert_write_fenced(mac)
                raise server.ServerError("interrupted forward after fencing")
            return forward_call(target, action, plan)

        with patch.object(server_clients, "_call", side_effect=interrupted):
            self.assertEqual(call("switch", "vm"), 1)
        self.assertEqual(call("switch", "vm"), 0)
        self.assertEqual(write_gate.read_state(self.data), ("open", forward["move"]))
        self.assertEqual(write_gate.read_state(self.srv), ("fenced", forward["move"]))
        self.assertEqual(copy.role(self.srv)["copy"], homes.home_id(mac))
        self.assertTrue(until(lambda: copy.role(homes.data(scoped))["server"] == self.data, 15))
        self.assertEqual(changes.copies(self.data)[scoped_id]["scope"], scope)
        mac_router = self.router_link(homes.router_socket(mac), "mac-dialer", [])
        vm_router = self.router_link(homes.router_socket(vm), "vm-client", [])
        self.assertEqual(mac_router.call("vm-client", "ping"), {"by": "vm-client", "op": "ping", "args": {}})
        self.assertEqual(changes.copies(self.data)[homes.home_id(mac)]["scope"], "whole")
        for request in (
            {"pair": "f" * 32, "move": forward["move"], "service": "db"},
            {"pair": pair["id"], "move": "f" * 32, "service": "db"},
            {"pair": pair["id"], "move": forward["move"], "service": "supervisor"},
            {"pair": pair["id"], "move": forward["move"], "service": "db", "path": homes.db_socket(self.data)},
        ):
            with self.assertRaises(OSError):
                move_link.serve_channel(self.data, pair, request)
        write(mac, "after forward")
        with closing(sv.connect(self.srv)) as supervisor:
            job = move_link.job(self.srv, pair)
            supervisor.stop(job["name"])
            self.assertIsNotNone(supervisor.wait(job["name"], 15))
            move_link.ensure(self.srv, supervisor, pair)
        write(mac, "after link restart")
        stop_supervisor(self.data)
        self.assertEqual(server.main(["start", "--home", vm]), 0)
        write(mac, "after VM authority restart")
        stop_supervisor(self.srv)
        self.assertEqual(server.main(["start", "--home", mac]), 0)
        self.assertTrue(until(lambda: all(copy.standby_positions(mac).values()), 15))
        self.assertTrue(server.return_status(self.srv)["ready"])
        with closing(service.Machines(mac)) as machines:
            status = machines.starting("move-status", store.LOCAL, "this-client")
            self.assertTrue(status["ready"])
            self.assertEqual(status["standbys"][0]["name"], "this-client")
            job = machines.starting("switch-move", store.LOCAL, "this-client")
            self.assertIn("this-client", job["command"])

        call_authority = server_link_return._call_authority

        def drop_return_reply(operation, *, keep_link_down=False, run_operation=True):
            errors = StringIO()

            def drop(forward_plan, action, **args):
                if action == operation:
                    if run_operation:
                        call_authority(forward_plan, action, **args)
                        phase = "paused" if operation == "pause" else "fenced"
                        self.assertEqual(write_gate.read_state(self.data), (phase, args["plan"]["move"]))
                        assert_write_fenced(vm)
                    raise server.ServerError(f"lost {action} reply")
                if keep_link_down and action == "resume-if-paused":
                    raise server.ServerError("simulated return link outage")
                return call_authority(forward_plan, action, **args)

            with patch.object(server_link_return, "_call_authority", side_effect=drop), redirect_stderr(errors):
                self.assertEqual(call("switch", "this-client"), 1)
            self.assertIn(f"lost {operation} reply", errors.getvalue())
            return errors.getvalue()

        self.assertIn("Source writes resumed.", drop_return_reply("pause"))
        returning = write_gate.client_plan(self.data)
        self.assertEqual(write_gate.read_state(self.data), ("open", forward["move"]))
        self.assertTrue(returning["acknowledged"])
        write(vm, "after lost pause reply")

        drop_return_reply("pause", run_operation=False)
        self.assertEqual(write_gate.read_state(self.data), ("open", forward["move"]))
        self.assertEqual(write_gate.client_plan(self.data), returning)

        error = drop_return_reply("pause", keep_link_down=True)
        self.assertIn("lighthouse server abort-switch this-client", error)
        self.assertEqual(write_gate.read_state(self.data), ("paused", returning["move"]))
        stale = dict(returning, move="f" * 32)
        self.assertFalse(call_authority(forward, "resume-if-paused", plan=stale)["resumed"])
        wrong_epoch = dict(returning, prior="f" * 32)
        with self.assertRaisesRegex(server.ServerError, "does not match the reserved move"):
            call_authority(forward, "resume-if-paused", plan=wrong_epoch)
        self.assertEqual(write_gate.read_state(self.data), ("paused", returning["move"]))
        self.assertTrue(server.return_status(self.srv)["can_resume"])
        self.assertEqual(call("abort-switch", "this-client"), 0)
        self.assertEqual(write_gate.read_state(self.data), ("open", forward["move"]))
        self.assertEqual(write_gate.client_plan(self.data), returning)
        write(vm, "after explicitly resuming")

        drop_return_reply("fence")
        self.assertEqual(write_gate.read_state(self.data), ("fenced", returning["move"]))
        self.assertEqual(write_gate.read_state(self.srv), ("fenced", forward["move"]))
        self.assertEqual(write_gate.client_plan(self.data), returning)
        assert_write_fenced(vm)
        self.assertFalse(server.return_status(self.srv)["can_resume"])
        self.assertEqual(call("switch", "this-client"), 0)
        returned = move_link._read(self.srv, "server-client-return.json")
        self.assertEqual(returned["move"], returning["move"])
        self.assertEqual(returned["prior"], forward["move"])
        self.assertEqual(write_gate.read_state(self.srv), ("open", returned["move"]))
        self.assertEqual(write_gate.read_state(self.data), ("fenced", returned["move"]))
        self.assertEqual(copy.role(self.data)["copy"], vm_id)
        self.assertTrue(until(lambda: copy.role(homes.data(scoped))["server"] == self.srv, 15))
        self.assertEqual(changes.copies(self.srv)[scoped_id]["scope"], scope)
        self.assertTrue(until(lambda: mac_router.connected and vm_router.connected, 15))
        self.assertEqual(vm_router.call("mac-dialer", "ping"), {"by": "mac-dialer", "op": "ping", "args": {}})
        with self.assertRaises(OSError):
            move_link.serve_channel(self.data, pair, {"pair": pair["id"], "move": forward["move"], "service": "db"})
        write(vm, "after return")
        stop_supervisor(self.srv)
        self.assertEqual(server.main(["start", "--home", mac]), 0)
        self.assertTrue(until(lambda: db_client.ping(homes.upstream_db_socket(vm), timeout=0.5), 20))
        write(vm, "after Mac authority restart")
        stop_supervisor(self.data)
        self.assertEqual(server.main(["start", "--home", vm]), 0)
        write(vm, "after VM copy restart")
        self.assertEqual(call("prepare-client", vm_id), 0)
        second = write_gate.client_plan(self.srv)
        self.assertNotEqual(forward["move"], second["move"])
        self.assertEqual(second["former"]["move_link"], pair)
        self.assertEqual(call("abort-switch", vm_id), 0)
        write(vm, "after canceling second preparation")
        self.assertEqual(call("prepare-client", vm_id), 0)
        self.assertEqual(call("switch", vm_id), 0)
        write(mac, "after second forward")
        self.assertEqual(call("switch", "this-client"), 0)
        write(vm, "after second return")
        self.assertEqual({home: sv.running(home) for home in clients}, clients)


class OutgoingServerLink(Remote):
    def test_instance_dials_server_and_stages_its_endpoints(self):
        sv.start(self.inst, env=ENV)
        machines = service.Machines(self.inst)
        self.closing.append(machines.close)
        machines.add("vm", [PY, "-"], self.srv)
        self.assertTrue(until(lambda: machines.state("vm")[0]["state"] == "reachable", 20))
        remote = {"db": homes.db_socket(self.srv), "log": homes.log_socket(self.srv),
                  "router": homes.router_socket(self.srv), "control": write_gate.socket_path(self.srv)}
        paths = endpoints.data_socket_paths(self.inst)
        owner = sv.connect(self.inst)
        self.closing.append(owner.close)
        owner.start(endpoints.data_job(self.inst, homes.machine_socket(self.inst, "vm"), remote))
        self.assertTrue(until(lambda: all(os.path.exists(path) for path in paths.values()), 10))
        self.assertFalse(set(paths.values()) & set(self.sockets().values()))
        # A write or router client can use the normal paths once cutover starts.
        endpoints.activate_data(self.inst)
        endpoints.activate_data(self.inst)
        self.assertEqual(os.readlink(homes.upstream_db_socket(self.inst)), paths["db"])

        db = os.path.join(self.srv, "lighthouse.db")
        conn = db_client.connect(db, socket=homes.upstream_db_socket(self.inst))
        self.closing.append(conn.close)
        self.assertEqual(conn.execute("SELECT 42").fetchone()[0], 42)

        log = log_client.Client(homes.upstream_log_socket(self.inst))
        self.closing.append(log.close)
        log.call("open", db=homes.log_db(self.srv), create=True)
        self.assertEqual(log.call("query", db=homes.log_db(self.srv))["rows"], [])

        observed = []
        routed = self.router_link(homes.router_socket(self.inst), "outgoing", observed)
        server_side = self.router_link(homes.router_socket(self.srv), "server-side", observed)
        self.assertEqual(routed.call("server-side", "ping"), {"by": "server-side", "op": "ping", "args": {}})

        def phase():
            with rpc.Client(paths["control"], interface=write_gate.NAME, version="1.0", timeout=2) as control:
                return control.call("status")["phase"]

        self.assertEqual(phase(), "open")
        machines.remove("vm")
        with self.assertRaises((rpc.Lost, rpc.Unavailable)):
            phase()
        self.assertTrue(all(os.path.exists(path) for path in paths.values()))
        machines.add("vm", [PY, "-"], self.srv)
        self.assertTrue(until(lambda: machines.state("vm")[0]["state"] == "reachable", 20))
        self.assertEqual(phase(), "open")


class LinkTest(Remote):
    """The machines service's handlers in the test's own process (its reach's process at hand)."""

    def setUp(self):
        super().setUp()
        self.machines = service.Machines(self.srv)
        self.closing.append(self.machines.close)
        self.machines.add("vm", [PY, "-"], self.inst, instance=True)
        self.assertTrue(until(lambda: self.state()["state"] == "reachable", 60), self.state())
        self.vm = self.machines.machines["vm"]

    def state(self):
        return self.machines.state("vm")[0]

    def test_the_far_end_listens_on_the_servers_three_sockets_in_the_data_folder(self):
        state = self.state()
        self.assertEqual((state["started"], state["pid"], state["there"]), (False, None, self.inst))
        self.assertIsNone(sv.running(self.inst), "no supervisor started in the instance's home")
        self.assertEqual(self.vm.token, None)
        for name, path in self.sockets().items():
            self.assertTrue(until(lambda: os.path.exists(path), 10), name)
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600, name)
        self.assertEqual(os.stat(os.path.join(self.data, "run", "upstream")).st_mode & 0o777, 0o700)
        self.assertEqual(os.stat(os.path.join(self.data, "run")).st_mode & 0o777, 0o700)
        self.assertFalse(os.path.exists(os.path.join(self.inst, "run", attach.BACK)), "no way back")
        self.assertFalse(os.path.exists(homes.machine_socket(self.srv, "vm")), "no supervisor of it reached here")
        listed = self.machines.list()
        self.assertEqual([(e["name"], e["instance"], e["used"]) for e in listed], [("vm", True, False)])

    def test_the_database_service_through_the_link(self):
        db = os.path.join(self.srv, "lighthouse.db")
        conn = db_client.connect(db, socket=self.sockets()["db"], name="r1-test")
        self.closing.append(conn.close)
        conn.execute("CREATE TABLE IF NOT EXISTS r1_probe (k TEXT PRIMARY KEY, v TEXT)")
        with conn:
            conn.execute("INSERT INTO r1_probe VALUES (?, ?)", ("from-the-instance", "written over the link"))
        got = conn.execute("SELECT v FROM r1_probe WHERE k = ?", ("from-the-instance",)).fetchone()
        self.assertEqual(got[0], "written over the link")
        with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as direct:         # (the server's own file)
            self.assertEqual(direct.execute("SELECT v FROM r1_probe").fetchall(), [("written over the link",)])

    def test_the_log_service_through_the_link(self):
        db = os.path.join(self.srv, "log.db")
        client = log_client.Client(self.sockets()["log"])
        self.closing.append(client.close)
        client.call("open", db=db, create=True)
        eid = uuid.uuid4().hex
        rows = client.call("insert", db=db, add_types=True,
                           events=[{"type": "r1.probe", "id": eid, "payload": {"from": "the instance"}}])["rows"]
        self.assertEqual(len(rows), 1)
        with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as direct:
            self.assertEqual(direct.execute("SELECT event_id, payload_json FROM events WHERE row_id = ?",
                                            (rows[0],)).fetchone(), (eid, json.dumps({"from": "the instance"})))

    def test_the_router_through_the_link_calls_both_ways(self):
        here, there = [], []
        local = self.router_link(homes.router_socket(self.srv), "on-the-mac", here)
        remote = self.router_link(self.sockets()["router"], "on-the-vm", there)
        self.assertEqual(local.call("on-the-vm", "ping", {"n": 1}),
                         {"by": "on-the-vm", "op": "ping", "args": {"n": 1}})
        self.assertEqual(remote.call("on-the-mac", "ping", {"n": 2}),
                         {"by": "on-the-mac", "op": "ping", "args": {"n": 2}})
        self.assertEqual((here, there), ([("on-the-vm", "ping", {"n": 2})], [("on-the-mac", "ping", {"n": 1})]))
        self.assertEqual(local.up(), {"on-the-mac": True, "on-the-vm": True})

    def test_a_channel_to_the_server_only_from_an_instance_and_only_to_its_three(self):
        for to in ({"server": "anything-else"}, {"server": None}, {"server": "supervisor"}):
            with self.assertRaises(OSError) as caught:
                self.vm.back(to)
            self.assertIn("an instance reaches the server's database, log and router", caught.exception.strerror)
        with self.assertRaisesRegex(OSError, "not lent"):
            self.vm.back("back")                                        # (the way back unchanged: never lent)
        sock, _connecting = self.vm.back({"server": "db"})
        sock.close()
        other = types.SimpleNamespace(instance=False, name="box", stopped=threading.Event(), owner=self.machines)
        other.return_link = lambda: False
        other.to_server = lambda name: service.Machine.to_server(other, name)
        with self.assertRaises(OSError) as caught:
            service.Machine.back(other, {"server": "db"})
        self.assertIn("box is not listed as a Lighthouse instance of this server", caught.exception.strerror)
        for refused in ("supervisor", "use", "lend", "serve"):
            with self.assertRaisesRegex(rpc.Refused, "is a Lighthouse instance of this server"):
                {"supervisor": lambda: self.machines.starting("server", "vm"),
                 "use": lambda: self.machines.use("vm"),
                 "lend": lambda: self.machines.lend("vm"),
                 "serve": lambda: self.machines.serve("vm")}[refused]()
        # (its server's socket not answering: refused in plain words)
        with server.connected(self.srv) as (client, _env):
            from lighthouse.core.router import server as router
            from lighthouse.core import services
            services.stop(router.declared(), client)
        with self.assertRaises(OSError) as caught:
            self.vm.back({"server": "router"})
        self.assertIn("the server's router does not answer at", caught.exception.strerror)

    def test_the_link_killed_clients_told_at_once_then_it_works_again(self):
        db = os.path.join(self.srv, "lighthouse.db")
        socks = self.sockets()
        conn = db_client.connect(db, socket=socks["db"], name="r1-test")
        self.closing.append(conn.close)
        conn.execute("CREATE TABLE IF NOT EXISTS r1_probe (k TEXT PRIMARY KEY, v TEXT)")
        conn.commit()
        remote = self.router_link(socks["router"], "on-the-vm", [])
        log = log_client.Client(socks["log"])
        self.closing.append(log.close)
        log.call("stats")
        conn.execute("BEGIN")
        conn.execute("INSERT INTO r1_probe VALUES ('mid', 'never committed')")

        said = []
        self.addCleanup(setattr, service, "say", service.say)
        service.say = said.append                                       # (what machines.log would say)
        self.vm.entry["reach"] = [os.path.join(self.tmp, "no-such-python")]    # (its next tries fail: kept down)
        os.killpg(self.vm.proc.pid, signal.SIGKILL)
        self.assertTrue(until(lambda: self.state()["state"] == "unreachable", 20), self.state())

        began = time.monotonic()
        with self.assertRaises(sqlite3.OperationalError) as caught:        # (TransactionLost: its session gone)
            conn.execute("INSERT INTO r1_probe VALUES ('mid2', 'never')")
        self.assertIsInstance(caught.exception, (db_client.TransactionLost, db_client.DbDown))
        try:
            conn.rollback()
        except sqlite3.Error:
            pass
        with self.assertRaises(db_client.DbDown):
            fresh = db_client.connect(db, socket=socks["db"], name="r1-test")
            self.closing.append(fresh.close)
            fresh.execute("SELECT 1").fetchone()
        with self.assertRaises(log_client.LogDown):
            log.call("stats")
        self.assertTrue(until(lambda: not remote.connected, 10), "the router's link saw it go")
        self.assertLess(time.monotonic() - began, 20.0, "told, not left waiting")
        with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as direct:
            self.assertEqual(direct.execute("SELECT count(*) FROM r1_probe").fetchone()[0], 0)
        self.assertTrue(until(lambda: "its reach did not start" in (self.state()["why"] or ""), 20), self.state())
        self.assertTrue(any(s.startswith("vm: the link to the Lighthouse instance there is down (the pipe closed")
                            for s in said), said)

        self.vm.entry["reach"] = [PY, "-"]                                     # (back: tried at once)
        self.machines.retry("vm")
        self.assertTrue(until(lambda: self.state()["state"] == "reachable", 60), self.state())
        self.assertTrue(any(s.startswith("vm: the link to the Lighthouse instance there is up") for s in said), said)
        try:                                        # (told DbDown while down: its transaction said lost once, now)
            conn.execute("SELECT 1")
        except db_client.TransactionLost:
            pass
        self.assertEqual(conn.execute("SELECT count(*) FROM r1_probe").fetchone()[0], 0)
        self.assertTrue(log.call("stats") is not None)
        self.assertTrue(until(lambda: remote.connected, 20), "joined the router again by itself")
        here = self.router_link(homes.router_socket(self.srv), "on-the-mac", [])
        self.assertEqual(here.call("on-the-vm", "ping", {})["by"], "on-the-vm")

    def test_the_sockets_go_with_the_link(self):
        socks = self.sockets()
        self.assertTrue(all(until(lambda p=p: os.path.exists(p), 10) for p in socks.values()))
        self.assertTrue(self.machines.remove("vm"))
        self.assertTrue(until(lambda: not any(os.path.exists(p) for p in socks.values()), 20),
                        [p for p in socks.values() if os.path.exists(p)])
        self.assertFalse(db_client.ping(socks["db"]))


class FarEndRefusesTest(Remote):
    """A far end that can't serve an instance says why, and the link is kept trying."""

    def test_a_home_with_no_data_json_or_whose_data_is_a_servers_folder(self):
        machines = service.Machines(self.srv)
        self.closing.append(machines.close)
        os.unlink(os.path.join(self.inst, homes.DATA_FILE))
        machines.add("vm", [PY, "-"], self.inst, instance=True)
        self.assertTrue(until(lambda: machines.state("vm")[0]["why"], 60))
        self.assertIn("data.json is not there", machines.state("vm")[0]["why"])
        with open(os.path.join(self.inst, homes.DATA_FILE), "w", encoding="utf-8") as fh:
            json.dump({"folder": self.srv}, fh)
        machines.retry("vm")
        self.assertTrue(until(lambda: "a server's own folder" in (machines.state("vm")[0]["why"] or ""), 60),
                        machines.state("vm")[0])
        self.assertTrue(os.path.exists(homes.router_socket(self.srv)), "the server's own router untouched")
        self.assertIsNone(sv.running(self.inst))


class ServerMachinesTest(Remote):
    """The server's supervisor runs its machines service, `server-machines`, only while it lists an instance."""

    def held(self, folder):
        client = sv.connect(folder)
        try:
            return {p["name"]: p for p in client.list() if p["state"] != "exited"}
        finally:
            client.close()

    def lighthouse(self, home, *args):
        return subprocess.run([PY, "-P", "-m", "lighthouse.cli", "--home", home, *args], cwd=self.tmp,
                              capture_output=True, text=True, timeout=180, env=dict(ENV, PYTHONPATH=ROOT))

    def machines(self):
        client = machines_client.connect(homes.machines_socket(self.srv), name="r1-test")
        self.closing.append(client.rpc.close)
        return client

    def test_run_restarted_and_stopped_by_the_servers_supervisor(self):
        self.assertEqual(set(self.held(self.srv)), {"log", "db-watch", "router"})
        self.assertNotIn(service.SERVER_NAME, [s.name for s in supervised.declared(self.srv)])
        store.add(self.srv, "vm", [PY, "-"], self.inst, instance=True)
        self.assertEqual([s.name for s in supervised.declared(self.srv)],
                         ["log", "db-watch", "router", service.SERVER_NAME])
        got = server.start(self.srv)
        self.assertEqual([(e.service, e.started, e.answers) for e in got][-1], (service.SERVER_NAME, True, True))
        held = self.held(self.srv)
        argv = subprocess.run(["ps", "-o", "command=", "-p", str(held[service.SERVER_NAME]["pid"])],
                              capture_output=True, text=True).stdout.split()
        self.assertEqual(argv[argv.index("-m") + 1], "lighthouse.core.machines.service")
        self.assertEqual(argv[argv.index("--home") + 1], self.srv)
        client = self.machines()
        self.assertTrue(until(lambda: client.state("vm")[0]["state"] == "reachable", 60), client.state("vm"))
        self.assertTrue(until(lambda: db_client.ping(homes.upstream_db_socket(self.inst)), 10))
        with open(os.path.join(self.srv, "logs", "machines.log"), encoding="utf-8") as fh:
            self.assertIn("vm: the link to the Lighthouse instance there is up", fh.read())

        home = os.path.join(self.tmp, "h")                              # (an instance on this machine: its server's)
        os.makedirs(home)
        homes.point_data(home, self.srv)
        got = self.lighthouse(home, "server", "status")
        self.assertRegex(got.stdout, r"machines:\s+server-machines  pid \d+  running")
        before = held[service.SERVER_NAME]["pid"]
        got = self.lighthouse(home, "restart", "--server-machines")
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertIn("the server's machines service runs again", got.stderr)
        self.assertNotEqual(self.held(self.srv)[service.SERVER_NAME]["pid"], before)
        self.assertIsNone(sv.running(home), "the instance's supervisor not asked")
        client = self.machines()
        self.assertTrue(until(lambda: client.state("vm")[0]["state"] == "reachable", 60), client.state("vm"))
        with open(os.path.join(self.srv, "logs", "machines.log"), encoding="utf-8") as fh:
            said = fh.read()
        self.assertEqual(said.count("vm: the link to the Lighthouse instance there is up"), 2, said[-3000:])
        before = {n: p["pid"] for n, p in self.held(self.srv).items()}   # (named on the server's folder: its own)
        got = self.lighthouse(self.srv, "restart", "--server-machines", "--router")
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertIn("the server's router runs again", got.stderr)
        self.assertIn("the server's machines service runs again", got.stderr)
        now = {n: p["pid"] for n, p in self.held(self.srv).items()}
        self.assertEqual({n for n in now if now[n] != before.get(n)}, {"router", service.SERVER_NAME})
        client = self.machines()
        self.assertTrue(until(lambda: client.state("vm")[0]["state"] == "reachable", 60), client.state("vm"))

        self.assertTrue(client.remove("vm"))
        got = server.start(self.srv)
        self.assertEqual([e.service for e in got], ["log", "db-watch", "router"])
        self.assertEqual(set(self.held(self.srv)), {"log", "db-watch", "router"})
        self.assertTrue(until(lambda: not os.path.exists(homes.upstream_db_socket(self.inst)), 20))
        got = self.lighthouse(home, "restart", "--server-machines")
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertIn("lists no Lighthouse instance on another machine", got.stderr)


if __name__ == "__main__":
    unittest.main()
