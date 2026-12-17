"""A Lighthouse instance on another machine (DESIGN.md, step 45: R1's link, R2's recorded changes, R3's copy service),
the machine a local stand-in -- its reach this Python, as the machines tests' -- on a bed of the test's own (tests/
two_instances.py's Bed): a server; instance a beside it; instance vm, whose data folder is a copy's, its link held by
the server's machines service. In order: vm started -- its copies made from the server's snapshots, then its own
services on them; an agent of each, each held by its own; a message from a's page reaching vm's agent, and from vm's
page reaching a's -- through the server's router over the link; what vm's agent writes read on the server, and what a's
agent writes read on vm's copy; the link cut -- vm reads on, its writes refused plainly, a's list saying vm's agent is
not running -- and back. The stub in every harness's place; every folder the test's own, never the user's."""

import contextlib
import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
import uuid

TESTS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TESTS)
sys.path.insert(0, ROOT)
sys.path.insert(0, TESTS)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.core import home as homes  # noqa: E402
from lighthouse.core.db import changes as C  # noqa: E402
from lighthouse.core.db import copy  # noqa: E402
from lighthouse.core.machines import remote, store  # noqa: E402

from two_instances import Bed  # noqa: E402

TURN = 12.0                         # seconds the stub on vm takes a turn: long enough to cut the link inside one


def until(test, wait=30.0, every=0.25):
    end = time.monotonic() + wait
    while time.monotonic() < end:
        try:
            got = test()
        except (OSError, ValueError, sqlite3.Error):
            got = None
        if got:
            return got
        time.sleep(every)
    return test()


class RemoteInstanceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="gx-ri-")
        cls.bed = bed = Bed(cls.tmp, ("a", "vm")).make()
        try:
            vm = bed.homes["vm"]
            with open(os.path.join(vm, homes.DATA_FILE), "w", encoding="utf-8") as fh:
                json.dump({"folder": "data"}, fh)                  # (its data a copy, in a folder of its own)
            # vm's copy has an id of its own, not vm's: a full client can run over a replica made for another
            # client, such as a standby's copy, and the router finds the replica from the connection, not the
            # instance.
            cls.copy_id = copy_id = uuid.uuid4().hex
            copy.mark(os.path.join(vm, "data"), bed.server, copy_id)
            replica = {"name": "vm", "machine": "standin", "home": vm, "scope": "whole"}
            with open(os.path.join(bed.server, C.COPIES_FILE), "w", encoding="utf-8") as fh:
                json.dump({"copies": {copy_id: replica}}, fh)
            with open(os.path.join(bed.server, remote.FILE), "w", encoding="utf-8") as fh:
                json.dump({"instances": {"vm": {**replica, "copy": copy_id, "link": "standin"}}}, fh)
            store.add(bed.server, "standin", [sys.executable, "-"], vm, instance=True)
            for home in bed.homes.values():                         # (headless: a turn the stub's, its end known)
                with open(os.path.join(home, "config.toml"), "a", encoding="utf-8") as fh:
                    fh.write('\n[agents]\nchat = "headless"\n')
            plain = bed._env                                        # (vm's stub takes TURN seconds a turn)
            bed._env = lambda name: dict(plain(name), **({"LIGHTHOUSE_STUB_DELAY": str(TURN)} if name == "vm" else {}))
            bed.start("a")                                          # (the server first: its machines service too)
            group = bed.call("a", "tree.make", {"kind": "group", "name": "g"})
            if "value" not in group:
                raise RuntimeError(f"shared group could not be created: {group}")
            up = homes.upstream_db_socket(vm)
            if not until(lambda: os.path.exists(up), 90):
                raise RuntimeError(f"the link's far end never listened at {up}: "
                                   + cls.said(os.path.join(bed.server, "logs", "server-machines.log")))
            bed.start("vm", wait=240)
        except Exception:
            cls.bed.close()
            shutil.rmtree(cls.tmp, ignore_errors=True)
            raise
        cls.made = {}

    @classmethod
    def tearDownClass(cls):
        cls.bed.close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @staticmethod
    def said(path):
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                return fh.read()[-3000:]
        except OSError:
            return f"(no {path})"

    def agent(self, name, group="g"):
        st, got = self.bed.post(name, "/api/sessions", {"gatherer": group, "cwd": os.path.join(self.bed.homes[name], "work"),
                                                       "harness": "claude"})
        self.assertEqual(st, 200, got)
        return got["session_id"]

    def send(self, name, channel, text):
        return self.bed.call(name, "agents.send", {"channel": channel, "text": text})

    def owners(self):
        """The server's sessions table: each session's instance, by name."""
        with contextlib.closing(self.bed.db("agents")) as c:
            instances = dict(c.execute("SELECT id, name FROM instances").fetchall())
            return {sid: instances.get(i) for sid, i in c.execute("SELECT session_id, instance FROM sessions")}

    def heard(self, name, text):
        return any(s.get("message") == text or text in str(s.get("typed", "")) for s in self.bed.stub(name))

    def test_1_vm_runs_on_its_copies_and_holds_its_own_agent(self):
        vm = self.bed.homes["vm"]
        data = os.path.join(vm, "data")
        for rel in copy.FILES:
            c = sqlite3.connect(f"file:{os.path.join(data, rel)}?mode=ro", uri=True)
            try:
                self.assertIsNotNone(C.held(c), rel)
            finally:
                c.close()
        self.made["a"] = self.agent("a")
        self.made["vm"] = self.agent("vm")
        for name in ("a", "vm"):
            sent = self.bed.call(name, "agents.send", {"channel": self.made[name], "group": "g",
                                                    "text": f"hello from {name}'s own page"})
            self.assertNotIn("error", sent, sent)
        # vm's session is a pending row on its copy until its session sync uploads it (session_sync.run, every
        # 0.5 s): on the server's table some time after it was made, not at once -- waited for
        def both():
            o = self.owners()
            return o if self.made["vm"] in o and self.made["a"] in o else None
        owner = until(both)
        self.assertTrue(owner, "a's or vm's session not on the server's table")
        self.assertEqual(owner[self.made["vm"]], "vm")
        self.assertEqual(owner[self.made["a"]], "a")

    def test_1b_create_on_vm_from_a(self):
        peer = until(lambda: next((p for p in self.bed.get("a", "/api/home").get("launch_instances", [])
                                   if p["name"] == "vm" and p["up"]), None))
        self.assertTrue(peer)
        machine = "lighthouse:" + peer["id"]
        folder = os.path.join(self.bed.homes["vm"], "work")
        for harness in ("claude", "codex"):
            with self.subTest(harness=harness):
                group = f"launch-{harness}"
                made = self.bed.call("a", "tree.make", {"kind": "group", "name": group})
                self.assertIn("value", made, made)
                got = self.bed.call("a", "agents.create", {"group": group, "machine": machine,
                                                           "cwd": folder, "harness": harness})
                self.assertIn("value", got, got)
                session = got["value"]
                channel = session["session_id"]
                prompt = f"Hello from the other client via {harness}"
                # The Launcher passes the returned group on the first send, without waiting for a list refresh.
                sent = self.bed.call("a", "agents.send", {"channel": channel, "group": session["gatherer"],
                                                        "text": prompt})
                self.assertNotIn("error", sent, sent)
                self.assertTrue(until(lambda: self.heard("vm", prompt), 30))
                self.assertFalse(self.heard("a", prompt))
                with contextlib.closing(self.bed.db("agents")) as db:
                    self.assertEqual(db.execute("SELECT instance, cwd FROM sessions WHERE session_id = ?",
                                                (channel,)).fetchall(), [(peer["id"], folder)])

    def test_1c_filtered_peer_can_launch_and_browse_only_in_shared_groups(self):
        a = self.bed.homes["a"]
        vm = self.bed.homes["vm"]
        copies = C.copies(self.bed.server)
        scoped = {**copies, self.copy_id: {**copies[self.copy_id], "scope": {"groups": ["g"]}}}
        remote.replace_copies(self.bed.server, scoped)
        self.addCleanup(remote.replace_copies, self.bed.server, copies)
        a_id = homes.home_id(a)
        launch = {"machine": f"lighthouse:{a_id}", "cwd": os.path.join(a, "work"), "harness": "claude"}
        permitted = self.bed.call("vm", "agents.create", {**launch, "group": "g"})
        self.assertIn("value", permitted, permitted)
        from lighthouse.agents.protocols import agent_api
        from lighthouse.utils import rpc

        with contextlib.closing(self.bed.db("agents")) as db, rpc.Client(
            homes.agents_socket(vm), interface=agent_api.INTERFACE, caller="platform", timeout=10
        ) as link:
            before = db.execute("SELECT count(*) FROM sessions").fetchone()[0]
            with self.assertRaises(rpc.Error) as denied:
                link.call("route", {"to": a_id, "op": "agents.stageImages",
                                    "args": {"gatherer": "launch-claude", "images": []}})
            self.assertEqual(denied.exception.kind, "launch_forbidden")
            denied_create = self.bed.call("vm", "agents.create", {**launch, "group": "launch-claude"})
            self.assertEqual(denied_create.get("error"), "launch_forbidden", denied_create)
            self.assertEqual(db.execute("SELECT count(*) FROM sessions").fetchone()[0], before)
        # (router 1.4) a start box's Browse… of the other's folders, checked as a launch in the start's group: each way
        # for a group the replica holds; refused for one it does not, and for a start on its own -- before either lists
        vm_id = homes.home_id(vm)
        for frm, to, folder in (("vm", a_id, os.path.join(a, "work")), ("a", vm_id, os.path.join(vm, "work"))):
            with self.subTest(frm=frm):
                asked = {"name": f"lighthouse:{to}", "dir": folder}
                listed = self.bed.call(frm, "machines.listing", {**asked, "group": "g"})
                self.assertIn("value", listed, listed)
                self.assertEqual(os.path.realpath(listed["value"]["dir"]), os.path.realpath(folder))
                for scope in ({"group": "launch-claude"}, {"group": "g", "alone": True}, {}):
                    refused = self.bed.call(frm, "machines.listing", {**asked, **scope})
                    self.assertEqual(refused.get("error"), "launch_forbidden", (scope, refused))

    def test_2_messages_both_ways_through_the_router_over_the_link(self):
        self.assertNotIn("error", self.send("a", self.made["vm"], "from a's page"))
        self.assertTrue(until(lambda: self.heard("vm", "from a's page"), 60), self.bed.stub("vm")[-5:])
        self.assertNotIn("error", self.send("vm", self.made["a"], "from vm's page"))
        self.assertTrue(until(lambda: self.heard("a", "from vm's page"), 60), self.bed.stub("a")[-5:])

    def test_3_each_reads_what_the_other_wrote(self):
        vm_data = os.path.join(self.bed.homes["vm"], "data")
        # vm's agent's session row, written on vm, is on the server; a's, written beside the server, is in vm's copy
        on_server = {r[0] for r in self.bed.db("agents").execute("SELECT session_id FROM sessions")}
        self.assertIn(self.made["vm"], on_server)

        def in_copy():
            c = sqlite3.connect(f"file:{os.path.join(vm_data, 'agents', 'agents.db')}?mode=ro", uri=True)
            try:
                return self.made["a"] in {r[0] for r in c.execute("SELECT session_id FROM sessions")}
            finally:
                c.close()
        self.assertTrue(until(in_copy, 20))

    def test_4_the_link_cut_vm_reads_on_its_copy_and_both_come_back(self):
        """The link's reach killed (its pipe closed: the link down at once, tried again within seconds): vm's reads
        go on, on its copy, meanwhile; once it is back, a message from a's page reaches vm's agent again, and a write
        on vm is on the server."""
        from lighthouse.core.db import client as db
        from unittest import mock
        env = mock.patch.dict(os.environ)                       # (vm's own database socket, not the suite's: the
        env.start()                                             # one LIGHTHOUSE_DB_SOCKET names for the rest of it)
        self.addCleanup(env.stop)
        os.environ.pop(db.ENV, None)
        service = subprocess.run(["pgrep", "-f", f"lighthouse.core.machines.service --home {self.bed.server}"],
                                 capture_output=True, text=True).stdout.split()
        self.assertTrue(service, "the server's machines service is not running")
        reaches = [int(p) for s_ in service for p in subprocess.run(["pgrep", "-P", s_], capture_output=True,
                                                                   text=True).stdout.split()]
        self.assertTrue(reaches, "no reach under the server's machines service")
        vm_db = os.path.join(self.bed.homes["vm"], "data", "agents", "agents.db")
        r = db.connect(vm_db, home=self.bed.homes["vm"], read_only=True)
        self.addCleanup(r.close)
        before = r.execute("SELECT count(*) FROM sessions").fetchone()[0]
        for p in reaches:
            os.kill(p, signal.SIGKILL)
        self.assertEqual(r.execute("SELECT count(*) FROM sessions").fetchone()[0], before)   # (its copy, read on)
        log = os.path.join(self.bed.server, "logs", "machines", "standin.log")    # (its far end's words, each link's)
        self.assertTrue(until(lambda: self.said(log).count("serving the server's database, log and router") >= 2, 60),
                        self.said(log))
        self.assertTrue(until(lambda: "error" not in self.send("a", self.made["vm"], "after the link is back"), 60))
        self.assertTrue(until(lambda: self.heard("vm", "after the link is back"), 60))
        w = db.connect(os.path.join(self.bed.homes["vm"], "data", "lighthouse.db"), home=self.bed.homes["vm"],
                       isolation_level=None)
        self.addCleanup(w.close)
        w.execute("CREATE TABLE IF NOT EXISTS _remote_probe (x TEXT)")
        w.execute("INSERT INTO _remote_probe VALUES ('written on vm after the cut')")
        g = sqlite3.connect(f"file:{os.path.join(self.bed.server, 'lighthouse.db')}?mode=ro", uri=True)
        self.addCleanup(g.close)
        self.assertEqual(g.execute("SELECT x FROM _remote_probe").fetchall(), [("written on vm after the cut",)])

    def test_5_a_turn_across_a_link_cut_ends_with_its_reply_and_idle_on_both_lists(self):
        """A message from a's page to vm's agent, its turn TURN seconds long; the link's reach killed inside it: the
        turn ends with its reply recorded on the server, and the agent idle on a's list and on vm's."""
        ch = self.made["vm"]

        def over(name):
            rec = self.bed.listed(name, ch) or {}
            return rec.get("status") == "idle" and rec.get("running") is False
        self.assertTrue(until(lambda: over("a") and over("vm"), TURN * 5), "the earlier messages' turns never ended")
        turns = self.turns(ch)
        self.assertNotIn("error", self.send("a", ch, "a turn across the cut"))
        self.assertTrue(until(lambda: (self.bed.listed("a", ch) or {}).get("running") is True, 30),
                        self.bed.listed("a", ch))
        started = time.monotonic()
        service = subprocess.run(["pgrep", "-f", f"lighthouse.core.machines.service --home {self.bed.server}"],
                                 capture_output=True, text=True).stdout.split()
        reaches = [int(p) for s_ in service for p in subprocess.run(["pgrep", "-P", s_], capture_output=True,
                                                                   text=True).stdout.split()]
        self.assertTrue(reaches, "no reach under the server's machines service")
        for p in reaches:
            os.kill(p, signal.SIGKILL)
        self.assertLess(time.monotonic() - started, TURN - 2, "the cut came after the turn")
        self.assertTrue(until(lambda: over("a") and over("vm"), TURN + 60),
                        (self.bed.listed("a", ch), self.bed.listed("vm", ch)))
        # its turn ended as a turn ends -- counted, no error -- its reply the stub's (it heard the message)
        self.assertEqual(self.turns(ch), (turns[0] + 1, None), "the turn across the cut: not ended as a turn ends")
        self.assertTrue(self.heard("vm", "a turn across the cut"))

    def test_6_vm_removed_a_is_its_servers_one_instance_again(self):
        """As `lighthouse server remove` takes vm off: its row in the server's instances dropped (the CLI's Instances,
        through the server's database service), then vm stopped -- a's agent service then says one instance, a's
        platform reads it again as vm's going is told it, and follows nothing (I5b: only while there are several)."""
        from lighthouse.agents.protocols import agent_api
        from lighthouse.cli import server as server_cli
        from lighthouse.utils import rpc
        vm = homes.home_id(self.bed.homes["vm"])
        a = homes.home_id(self.bed.homes["a"])
        link = rpc.Client(homes.agents_socket(self.bed.homes["a"]), interface=agent_api.INTERFACE,
                          version=agent_api.VERSION, caller="platform", timeout=10.0, name="test")
        self.addCleanup(link.close)
        ids = lambda: sorted(i["id"] for i in link.call("lighthouse_instances", {})["instances"])   # noqa: E731
        self.assertEqual(ids(), sorted([a, vm]))
        self.bed.stop("vm")
        with contextlib.closing(self.bed.db("agents")) as db:
            before = db.execute("SELECT count(*) FROM sessions").fetchone()[0]
            refused = self.bed.call("a", "agents.create", {"group": "g", "machine": f"lighthouse:{vm}",
                                                          "cwd": os.path.join(self.bed.homes["vm"], "work"),
                                                          "harness": "claude"})
            self.assertIn("error", refused, refused)
            self.assertEqual(db.execute("SELECT count(*) FROM sessions").fetchone()[0], before)
        row = server_cli.Instances(self.bed.server).drop(vm)
        self.assertEqual((row or {}).get("id"), vm)
        self.assertGreaterEqual(server_cli.Instances(self.bed.server).left(vm)[0], 1, "vm's agent, left in the list")
        self.assertEqual(ids(), [a])
        self.assertIsNone(server_cli.Instances(self.bed.server).drop(vm), "dropped once")

    def turns(self, channel):
        """The server's record of `channel`'s turns ended, and its last error."""
        db = self.bed.db("agents")
        try:
            row = db.execute("SELECT turns, last_error FROM sessions WHERE session_id = ?", (channel,)).fetchone()
        finally:
            db.close()
        return (row[0] or 0, row[1]) if row else (0, None)

if __name__ == "__main__":
    unittest.main()
