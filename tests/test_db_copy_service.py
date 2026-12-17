"""The copy service (DESIGN.md, step 45, R3; lighthouse/core/db/copy.py): an instance whose data is a copy of a server's
databases reads them here and writes them there -- its first copy made from the server's snapshot; a write's answer
given once the copy has it, so what is read next has it, from any process here; the server's own writes followed;
the log's writes passed on the same way; the server gone, reads go on and writes are refused plainly, and both are
back once it is; a copy the server says is fresh made again. The server's sockets reached here by links in the
instance's run/upstream/ (R1's link stands in by them: test_remote_link.py has the link itself)."""

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.cli import server, server_clients  # noqa: E402
from lighthouse.core import home as homes  # noqa: E402
from lighthouse.core.clients import log as log_client  # noqa: E402
from lighthouse.core.db import changes as C  # noqa: E402
from lighthouse.core.db import client as db  # noqa: E402
from lighthouse.core.db import copy  # noqa: E402
from lighthouse.core.machines import remote, service  # noqa: E402
from lighthouse.utils import rpc  # noqa: E402

from test_db_service import own_service, start_service  # noqa: E402


def _wait(cond, seconds=10.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            if cond():
                return True
        except sqlite3.Error:
            pass
        time.sleep(0.05)
    return cond()


class CopySettle(unittest.TestCase):
    def test_failed_pull_does_not_settle_a_write(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        svc = SimpleNamespace(
            stopping=threading.Event(),
            data=tmp.name,
            up=SimpleNamespace(there=lambda path: path),
        )
        replica = copy.Copy(svc, "unused-replica.db")
        failed = threading.Event()
        recovered = threading.Event()

        def pull():
            if not recovered.is_set():
                failed.set()
                raise copy.Unreached("test connection dropped")

        with mock.patch.object(replica, "pull", side_effect=pull), mock.patch.object(copy, "RETRY", 0.01):
            thread = threading.Thread(target=replica.run)
            thread.start()
            try:
                self.assertFalse(replica.settle(wait=0.2))
                self.assertTrue(failed.is_set())
                recovered.set()
                self.assertTrue(replica.settle(wait=2.0))
            finally:
                svc.stopping.set()
                replica.want()
                thread.join(2.0)
                self.assertFalse(thread.is_alive())


class CopyBed(unittest.TestCase):
    """A server's databases served, and an instance's copy of them made and kept (`SCOPE`): no test of its own."""
    SCOPE = "whole"

    def setUp(self):
        own_service(self)
        for k in (log_client.ENV,):
            p = mock.patch.dict(os.environ)
            p.start()
            self.addCleanup(p.stop)
            os.environ.pop(k, None)
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="gx-cp-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.server = os.path.join(self.tmp, "srv")
        os.makedirs(os.path.join(self.server, "agents"))
        homes.mark_server(self.server)
        self.make_databases()
        with open(os.path.join(self.server, C.COPIES_FILE), "w") as f:
            json.dump({"copies": {"vm1": {"name": "vm", "machine": "vm", "scope": self.SCOPE}}}, f)
        self.proc = start_service(self.server)
        self.addCleanup(self.stop_server)
        self.assertTrue(_wait(lambda: self.recorded(os.path.join(self.server, "lighthouse.db"))))
        self.home = os.path.join(self.tmp, "vm")                      # the instance, on "another machine"
        os.makedirs(self.home)
        with open(os.path.join(self.home, homes.DATA_FILE), "w") as f:
            json.dump({"folder": "data"}, f)
        self.data = os.path.join(self.home, "data")
        copy.mark(self.data, self.server, "vm1")
        self.link_upstream()
        self.stopping = threading.Event()
        self.start_copy()

    def start_copy(self):
        self.running = copy.serve(self.home, self.stopping, wait_ready=30.0)
        self.addCleanup(self.running.stop)

    def make_databases(self):
        g = sqlite3.connect(os.path.join(self.server, "lighthouse.db"))
        g.execute("PRAGMA journal_mode=WAL")
        g.execute("CREATE TABLE folders (id INTEGER PRIMARY KEY, group_name TEXT, name TEXT)")
        g.execute("INSERT INTO folders(group_name, name) VALUES ('g', 'first')")
        g.commit()
        g.close()
        for rel, sql in (("agents/agents.db", "CREATE TABLE sessions (session_id TEXT PRIMARY KEY, group_name TEXT)"),
                         ("agents/context.db", "CREATE TABLE _builds (build_id INTEGER PRIMARY KEY, channel_key TEXT)")):
            c = sqlite3.connect(os.path.join(self.server, rel))
            c.execute("PRAGMA journal_mode=WAL")
            c.execute(sql)
            c.commit()
            c.close()
        from lighthouse.core.log import schema
        c = sqlite3.connect(os.path.join(self.server, "log.db"), isolation_level=None)
        c.execute("PRAGMA journal_mode=WAL")
        schema.create(c)
        c.close()

    def link_upstream(self):
        for there, here in ((homes.db_socket(self.server), homes.upstream_db_socket(self.home)),
                            (homes.log_socket(self.server), homes.upstream_log_socket(self.home))):
            os.makedirs(os.path.dirname(here), exist_ok=True)
            if os.path.lexists(here):
                os.unlink(here)
            os.symlink(there, here)

    def stop_server(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()

    def recorded(self, path):
        c = sqlite3.connect(path)
        try:
            return C.recorded(c)
        finally:
            c.close()

    def here(self, rel="lighthouse.db", **kw):
        c = db.connect(os.path.join(self.data, rel), home=self.home, isolation_level=None, **kw)
        self.addCleanup(c.close)
        return c

    def there(self, rel="lighthouse.db"):
        c = sqlite3.connect(os.path.join(self.server, rel), isolation_level=None)
        self.addCleanup(c.close)
        return c

    def names(self, conn):
        return [r[0] for r in conn.execute("SELECT name FROM folders ORDER BY id")]


class StandbyBed(CopyBed):
    def start_copy(self):
        self.standby = copy.standby(self.home, self.stopping)
        self.replica = self.standby.__enter__()
        self.addCleanup(self.standby.__exit__, None, None, None)


class Standby(StandbyBed):
    def test_keeps_all_databases_without_serving_requests(self):
        self.assertTrue(_wait(lambda: all(c.ready.is_set() for c in self.replica.copies.values())))
        positions = copy.standby_positions(self.home)
        self.assertEqual(set(positions), set(copy.FILES))
        for rel, pos in positions.items():
            with self.subTest(database=rel):
                self.assertEqual(pos["scope"], "whole")
        self.assertFalse(os.path.lexists(homes.db_socket(self.home)))
        self.assertFalse(os.path.lexists(homes.log_socket(self.home)))
        self.there().execute("INSERT INTO folders(group_name, name) VALUES ('another-group', 'from server')")
        reader = sqlite3.connect(os.path.join(self.data, "lighthouse.db"))
        self.addCleanup(reader.close)
        self.assertTrue(_wait(lambda: self.names(reader) == ["first", "from server"]))
        latest = copy.standby_positions(self.home)["lighthouse.db"]
        self.assertGreater(latest["seq"], positions["lighthouse.db"]["seq"])
        with self.assertRaisesRegex(RuntimeError, "already has a log or copy service"):
            with copy.standby(self.home, threading.Event()):
                self.fail("a second set of replication workers started")


class SupervisedStandby(CopyBed):
    def start_copy(self):
        from lighthouse.cli.server import start_standby
        from lighthouse.core.clients import supervisor as sv

        def stop():
            if sv.running(self.home) is not None:
                client = sv.connect(self.home)
                try:
                    client.shutdown()
                finally:
                    client.close()
                self.assertTrue(_wait(lambda: sv.running(self.home) is None))

        self.addCleanup(stop)
        start_standby(self.home)
        start_standby(self.home)

    def test_service_advances_replication_without_listening_for_writes(self):
        self.assertTrue(_wait(lambda: all(copy.standby_positions(self.home).values())))
        with sqlite3.connect(os.path.join(self.data, "lighthouse.db")) as reader:
            self.there().execute("INSERT INTO folders(group_name, name) VALUES ('g', 'after startup')")
            self.assertTrue(_wait(lambda: self.names(reader) == ["first", "after startup"]))
        self.assertFalse(os.path.lexists(homes.db_socket(self.home)))
        self.assertFalse(os.path.lexists(homes.log_socket(self.home)))


class FilteredStandby(StandbyBed):
    SCOPE = {"groups": ["g"]}

    def test_refuses_filtered_snapshot(self):
        self.assertTrue(_wait(lambda: all(c.error for c in self.replica.copies.values())))
        for rel, c in self.replica.copies.items():
            with self.subTest(database=rel):
                self.assertIn("requires a whole copy", c.error)
                self.assertFalse(c.ready.is_set())
                self.assertFalse(os.path.exists(c.path))
        self.assertEqual(copy.standby_positions(self.home), dict.fromkeys(copy.FILES))


class ClientGroupRegistry(unittest.TestCase):
    def test_move_roster_preserves_registrations_without_a_valid_copy_id(self):
        with tempfile.TemporaryDirectory() as folder:
            instances = {"old": {"scope": "whole"}, "broken": {"copy": [], "scope": "whole"}}
            with open(os.path.join(folder, remote.FILE), "w", encoding="utf-8") as f:
                json.dump({"instances": instances}, f)
            self.assertEqual(remote.move_roster(folder)["instances"], instances)
            for name in instances:
                with self.subTest(name=name):
                    with self.assertRaisesRegex(server.ServerError, "registered client with a full copy"):
                        server_clients.draft(folder, folder, name, "")

    def test_rejects_unknown_or_malformed_scope_without_changing_it(self):
        with tempfile.TemporaryDirectory() as folder:
            instance = {"copy": "vm1", "machine": "vm", "home": "/vm", "scope": {"groups": ["g"]}}
            with open(os.path.join(folder, remote.FILE), "w", encoding="utf-8") as f:
                json.dump({"instances": {"vm": instance}}, f)
            for scope in (None, "unknown", {"groups": "g"}, {"groups": ["g", 5]}, {"groups": ["g", " other "]}):
                with self.subTest(scope=scope):
                    saved = {"scope": scope} if scope is not None else {}
                    remote.list_copy(folder, "vm1", saved)
                    self.assertEqual(remote.registered_clients(folder), [])
                    with self.assertRaisesRegex(remote.RemoteError, "registration has changed"):
                        remote.add_client_groups(folder, "vm1", "vm", ["default"])
                    self.assertEqual(C.copies(folder)["vm1"], saved)


class AddClientGroups(CopyBed):
    SCOPE = {"groups": ["g"]}

    def test_extends_the_same_client_and_refreshes_the_database(self):
        instance = {"name": "vm", "machine": "vm", "home": self.home, "copy": "vm1", "scope": self.SCOPE}
        with open(os.path.join(self.server, remote.FILE), "w", encoding="utf-8") as f:
            json.dump({"instances": {"vm": instance}}, f)
        self.there().execute("INSERT INTO folders(group_name, name) VALUES ('default', 'now shared'), ('other', 'private')")
        self.assertEqual(self.names(self.here(read_only=True)), ["first"])

        machines = service.Machines(self.server)
        self.addCleanup(machines.close)
        args = ("client-add-groups", "vm")
        options = {"path": "vm1", "client": {"groups": ["default"]}}
        self.assertEqual(machines.starting(*args, **options)["folder"], self.home)
        with self.assertRaisesRegex(rpc.Invalid, "registration has changed"):
            machines.starting(args[0], "different-vm", **options)
        self.assertEqual(C.copies(self.server)["vm1"]["scope"], self.SCOPE)

        job = mock.Mock()
        with mock.patch.object(machines.work, "_job", side_effect=lambda _what, _machine, _title, work: work(job)):
            with server._switch_lock(self.server):
                with self.assertRaisesRegex(rpc.Refused, "server switch or remote instance operation"):
                    machines.start(*args, **options)
                self.assertEqual(C.copies(self.server)["vm1"]["scope"], self.SCOPE)
            machines.start(*args, **options)
            machines.start(*args, **options)
        self.assertIn("already shared", job.said.call_args.args[0])
        expanded = {"groups": ["default", "g"]}
        self.assertEqual(C.copies(self.server)["vm1"]["scope"], expanded)
        self.assertEqual(remote.move_roster(self.server)["instances"]["vm"]["scope"], expanded)
        self.assertEqual(copy.role(self.data)["copy"], "vm1")

        def copied_names():
            with sqlite3.connect(os.path.join(self.data, "lighthouse.db")) as conn:
                return self.names(conn)

        self.assertTrue(_wait(lambda: copied_names() == ["first", "now shared"], 15), copied_names())


class CopyService(CopyBed):
    SCOPE = "whole"

    def test_first_copy_read_here_and_a_write_read_back_at_once(self):
        r = self.here(read_only=True)
        self.assertEqual(self.names(r), ["first"])
        w = self.here()
        w.execute("INSERT INTO folders(group_name, name) VALUES ('g', 'written here')")
        self.assertEqual(self.names(self.there()), ["first", "written here"])          # (on the server)
        self.assertEqual(self.names(r), ["first", "written here"])                     # (and here, at once)
        with w:                                                                          # (a transaction)
            w.execute("UPDATE folders SET name = 'renamed' WHERE name = 'first'")
            w.execute("INSERT INTO folders(group_name, name) VALUES ('g', 'third')")
        self.assertEqual(self.names(r), ["renamed", "written here", "third"])

    def test_the_server_s_own_writes_followed(self):
        r = self.here(read_only=True)
        self.there().execute("INSERT INTO folders(group_name, name) VALUES ('g', 'by the server')")
        self.assertTrue(_wait(lambda: self.names(r) == ["first", "by the server"], 5.0))

    def test_the_log_written_through_and_read_back_at_once(self):
        lc = log_client.Client(homes.log_socket(self.home))
        self.addCleanup(lc.close)
        log = os.path.join(self.data, "log.db")
        lc.call("open", db=log)
        got = lc.call("insert", db=log, events=[{"type": "user_message", "payload": {"n": 1}, "text": "said here"}],
                      add_types=True)
        row = got["rows"][0]
        c = sqlite3.connect(f"file:{log}?mode=ro", uri=True)
        self.addCleanup(c.close)
        self.assertEqual(c.execute("SELECT text FROM events WHERE row_id = ?", (row,)).fetchone(), ("said here",))
        there = self.there("log.db")
        self.assertEqual(there.execute("SELECT text FROM events WHERE row_id = ?", (row,)).fetchone(), ("said here",))
        self.assertEqual(lc.call("withdraw", db=log, rows=[row])["withdrawn"], 1)
        self.assertEqual(c.execute("SELECT count(*) FROM _withdrawn WHERE row_id = ?", (row,)).fetchone(), (1,))

    def test_many_writers_here_each_reading_its_own(self):
        errors = []

        def one(k):
            try:
                w = db.connect(os.path.join(self.data, "lighthouse.db"), home=self.home, isolation_level=None)
                r = db.connect(os.path.join(self.data, "lighthouse.db"), home=self.home, read_only=True)
                try:
                    for i in range(8):
                        name = f"w{k}-{i}"
                        w.execute("INSERT INTO folders(group_name, name) VALUES ('g', ?)", (name,))
                        got = r.execute("SELECT count(*) FROM folders WHERE name = ?", (name,)).fetchone()[0]
                        if got != 1:
                            errors.append(f"{name} not read back here")
                finally:
                    w.close()
                    r.close()
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{type(exc).__name__}: {exc}")
        threads = [threading.Thread(target=one, args=(k,)) for k in range(4)]
        [t.start() for t in threads]
        [t.join(60) for t in threads]
        self.assertEqual(errors, [])
        self.assertEqual(self.there().execute("SELECT count(*) FROM folders").fetchone()[0], 33)

    def test_the_server_gone_reads_go_on_writes_refused_then_back(self):
        r = self.here(read_only=True)
        w = self.here()
        lc = log_client.Client(homes.log_socket(self.home))
        self.addCleanup(lc.close)
        log = homes.log_db(self.home)
        lc.call("insert", db=log, add_types=True,
                events=[{"type": "group", "payload": {"group": "g"}, "properties": {"channel": "offline"}}])
        row = lc.call("insert", db=log, add_types=True,
                      events=[{"type": "user_message", "payload": {}, "text": "available offline",
                               "properties": {"channel": "offline"}}])["rows"][0]
        self.stop_server()
        self.assertEqual(self.names(r), ["first"])                                      # (the copy, as it was)
        self.assertEqual(lc.call("body", db=log, row=row)["text"], "available offline")
        self.assertEqual(len(lc.call("query", db=log, types=["user_message"])["rows"]), 1)
        with self.assertRaises(sqlite3.OperationalError) as said:
            w.execute("INSERT INTO folders(group_name, name) VALUES ('g', 'while gone')")
        self.assertIn("not reached from this machine", str(said.exception))
        self.proc = start_service(self.server)
        self.assertTrue(_wait(lambda: self.write_ok(), 15.0))
        self.assertIn("after", self.names(r))

    def write_ok(self):
        w = db.connect(os.path.join(self.data, "lighthouse.db"), home=self.home, isolation_level=None)
        try:
            w.execute("INSERT INTO folders(group_name, name) VALUES ('g', 'after')")
            return True
        except sqlite3.OperationalError:
            return False
        finally:
            w.close()

    def test_a_fresh_copy_made_again(self):
        r = self.here(read_only=True)
        g = self.there()
        g.execute("INSERT INTO folders(group_name, name) VALUES ('g', 'before')")
        self.assertTrue(_wait(lambda: "before" in self.names(r)))
        g.execute("INSERT INTO folders(group_name, name) VALUES ('g', 'pruned past')")
        g.execute("DELETE FROM _db_changes_pruned")
        g.execute("INSERT INTO _db_changes_pruned VALUES ((SELECT max(seq) FROM _db_changes) + 5)")
        g.execute("INSERT INTO folders(group_name, name) VALUES ('g', 'after the prune')")
        r2 = self.here(read_only=True)
        self.assertTrue(_wait(lambda: "after the prune" in self.names(self.here(read_only=True)), 10.0))
        del r2


class ByGroupCopyService(CopyService):
    """The same, the copy holding group g's alone (scope.py, the default): a write of g's read back here at once; one
    of another group's, or to a table no rule keeps, never here -- the server saying which table, once; the log's
    events, made before any carries a channel (its p_channel column not there yet), followed with no error."""
    SCOPE = {"groups": ["g"]}

    def test_the_log_written_through_and_read_back_at_once(self):
        """(by group: an event of a channel of g's -- its group record first -- read back at once; one of nobody's
        channel, never here)"""
        lc = log_client.Client(homes.log_socket(self.home))
        self.addCleanup(lc.close)
        log = os.path.join(self.data, "log.db")
        lc.call("open", db=log)
        lc.call("insert", db=log, events=[{"type": "group", "payload": {"group": "g"},
                                           "properties": {"channel": "c1"}}], add_types=True)
        got = lc.call("insert", db=log, events=[{"type": "user_message", "payload": {"n": 1}, "text": "said here",
                                                 "properties": {"channel": "c1"}}], add_types=True)
        row = got["rows"][0]
        c = sqlite3.connect(f"file:{log}?mode=ro", uri=True)
        self.addCleanup(c.close)
        self.assertEqual(c.execute("SELECT text FROM events WHERE row_id = ?", (row,)).fetchone(), ("said here",))
        self.assertEqual(lc.call("withdraw", db=log, rows=[row])["withdrawn"], 1)
        self.assertEqual(c.execute("SELECT count(*) FROM _withdrawn WHERE row_id = ?", (row,)).fetchone(), (1,))

    def test_upload_cursor_only_exposes_events_in_the_copy_scope(self):
        lc = log_client.Client(homes.log_socket(self.home))
        self.addCleanup(lc.close)
        log = os.path.join(self.data, "log.db")
        lc.call("insert", db=log, events=[{"type": "group", "payload": {"group": "g"},
                                           "properties": {"channel": "inside"}}], add_types=True)
        lc.call("declare", db=log, types=[{"name": "message", "properties": [{"name": "channel"}]}])
        batch = [{"type": "message", "at": "2026-12-11T00:00:00Z", "payload": ch, "properties": {"channel": ch}}
                 for ch in ("outside", "inside")]
        self.assertEqual(lc.call("sync_events", db=log, instance="vm1", first=1, events=batch), {"through": 2})
        self.assertTrue(_wait(lambda: lc.call("synced_events", db=log)["entries"]))
        [entry] = lc.call("synced_events", db=log)["entries"]
        self.assertEqual((entry["sequence"], entry["instance"]), (2, "vm1"))
        self.assertEqual(lc.call("body", db=log, row=entry["row"])["properties"], {"channel": "inside"})

    def test_a_write_in_its_scope_read_back_and_one_outside_never_here(self):
        r = self.here(read_only=True)
        w = self.here()
        w.execute("INSERT INTO folders(group_name, name) VALUES ('g', 'of g')")
        self.assertEqual(self.names(r), ["first", "of g"])
        w.execute("INSERT INTO folders(group_name, name) VALUES ('other', 'of another group')")
        self.assertIn("of another group", self.names(self.there()))
        self.assertNotIn("of another group", self.names(r))
        w.execute("CREATE TABLE no_rule (x TEXT)")
        w.execute("INSERT INTO no_rule VALUES ('nobody keeps it')")
        self.assertEqual(r.execute("SELECT count(*) FROM no_rule").fetchone()[0], 0)
        logs = [p for p in os.listdir(self.server) if p.startswith("service-")]
        said = "".join(open(os.path.join(self.server, p), encoding="utf-8").read() for p in logs)
        self.assertEqual(said.count("no_rule changed, but no rule of scope.py keeps it"), 1, said[-2000:])

    def test_the_log_followed_before_any_event_carries_a_channel(self):
        lc = log_client.Client(homes.log_socket(self.home))
        self.addCleanup(lc.close)
        log = os.path.join(self.data, "log.db")
        lc.call("open", db=log)
        lc.call("insert", db=log, events=[{"type": "app_opened", "text": "shared",
                                           "payload": {"app": "notes", "instance": {"id": "i1", "gatherer": "g"}},
                                           "properties": {"app": "notes", "instance": "i1"}}], add_types=True)
        c = sqlite3.connect(f"file:{log}?mode=ro", uri=True)
        self.addCleanup(c.close)
        self.assertEqual(c.execute("SELECT text FROM events").fetchall(), [("shared",)])
        lc.call("insert", db=log, events=[{"type": "user_message", "payload": {}, "text": "nobody's channel"}],
                add_types=True)
        self.assertEqual(c.execute("SELECT text FROM events").fetchall(), [("shared",)])


class Declared(unittest.TestCase):
    """An instance whose data is a copy runs the copy service as its "log", here, and nothing of a server's."""

    def test_its_services_and_its_restarts_are_its_own(self):
        from lighthouse.cli import supervised, update
        tmp = os.path.realpath(tempfile.mkdtemp(prefix="gx-cpd-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        home = os.path.join(tmp, "vm")
        os.makedirs(home)
        with open(os.path.join(home, homes.DATA_FILE), "w") as f:
            json.dump({"folder": "data"}, f)
        copy.mark(os.path.join(home, "data"), "/srv/elsewhere", "vm1")
        self.assertTrue(homes.copied(home))
        self.assertFalse(homes.split_here(home))
        got = supervised.declared(home)
        self.assertEqual([s.name for s in got], ["log", "machines", "agents", "context", "web"])
        self.assertEqual(got[0].run, "lighthouse.core.db.copy")
        self.assertEqual(supervised.outside(home), [])
        self.assertEqual(update.server_of(home), "")
        # an instance beside its server is as it was
        split = os.path.join(tmp, "beside")
        os.makedirs(split)
        srv = os.path.join(tmp, "srv")
        os.makedirs(srv)
        homes.mark_server(srv)
        with open(os.path.join(split, homes.DATA_FILE), "w") as f:
            json.dump({"folder": srv}, f)
        self.assertFalse(homes.copied(split))
        self.assertTrue(homes.split_here(split))
        self.assertEqual([s.name for s in supervised.declared(split)], ["machines", "agents", "context", "web"])


if __name__ == "__main__":
    unittest.main()
