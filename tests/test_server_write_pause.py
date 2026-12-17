"""Pause a real scratch server from one control connection while its callers keep their own sockets."""

import os
import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

import _suite_home  # noqa: F401
from test_db_copy_service import StandbyBed, _wait, db, log_client
from test_db_service import start_service

from lighthouse.core import home as homes
from lighthouse.core.db import changes, copy, server_move, write_gate
from lighthouse.core.log import service as log_service
from lighthouse.core.log.writes import NotWritten, Writes
from lighthouse.core.machines.remote import list_copy
from lighthouse.utils import rpc


class LogWriteDrain(unittest.TestCase):
    def test_pause_waits_for_an_admitted_log_write(self):
        with tempfile.TemporaryDirectory(prefix="gx-move-log-") as home:
            log_db = homes.log_db(home)
            service = log_service.Service(home)
            log = log_service.Handlers(service)
            started = threading.Event()
            finish = threading.Event()
            apply = log_service.Database._apply

            def hold_insert(database, conn, pending):
                if pending.op == "insert":
                    started.set()
                    if not finish.wait(20):
                        raise TimeoutError("test did not release the admitted insert")
                return apply(database, conn, pending)

            try:
                log.open(log_db, create=True)
                with mock.patch.object(log_service.Database, "_apply", hold_insert), ThreadPoolExecutor() as pool:
                    insert = pool.submit(log.insert, log_db, [{"type": "user_message", "payload": {}}],
                                         add_types=True)
                    try:
                        self.assertTrue(started.wait(10))
                        self.assertFalse(service.gate.pause("test-log-drain", wait=0))
                        with self.assertRaisesRegex(rpc.Refused, "paused for a move"):
                            log.insert(log_db, [], add_types=True)
                        self.assertFalse(insert.done())
                    finally:
                        finish.set()
                    self.assertEqual(len(insert.result(timeout=10)["rows"]), 1)
                self.assertTrue(service.gate.pause("test-log-drain", wait=1))
                self.assertEqual(len(log.query(log_db)["rows"]), 1)
            finally:
                service.stop()


class ServerWritePause(StandbyBed):
    def setUp(self):
        super().setUp()
        self.control = write_gate.connect(self.server)
        self.addCleanup(self.control.close)
        self.log = log_client.Client(homes.log_socket(self.server))
        self.addCleanup(self.log.close)
        self.log_db = homes.log_db(self.server)
        self.enterContext(mock.patch.object(db, "MOVE_WAIT", 0.0))
        self.enterContext(mock.patch.object(log_client, "MOVE_WAIT", 0.0))

    def source_writer(self, name="lighthouse.db"):
        conn = db.connect(os.path.join(self.server, name), home=self.server, isolation_level=None)
        self.addCleanup(conn.close)
        return conn

    def insert_log(self):
        return self.log.call("insert", db=self.log_db, add_types=True,
                             events=[{"type": "user_message", "payload": {}, "text": "synthetic"}])

    def test_drains_writes_and_replica_catches_up_before_fencing(self):
        original = self.source_writer()
        other = self.source_writer("agents/context.db")
        reader = self.source_writer()
        self.assertEqual(len(self.insert_log()["rows"]), 1)
        original.execute("; BEGIN IMMEDIATE")
        original.execute("INSERT INTO folders(group_name, name) VALUES ('g', 'admitted')")
        args = {"move": "test-move"}
        with ThreadPoolExecutor() as pool:
            pause = pool.submit(self.control.call, "pause", dict(args, wait=4))
            try:
                # Another control connection can observe the pause while the first drains.
                with write_gate.connect(self.server) as observe:
                    self.assertTrue(_wait(lambda: observe.call("status")["phase"] == "paused"))
                    self.assertGreater(observe.call("status")["active"], 0)
                    with self.assertRaisesRegex(rpc.Refused, "must be drained"):
                        observe.call("checkpoints", args)
                self.assertEqual(self.names(reader), ["first"])
                self.assertEqual(len(self.log.call("query", db=self.log_db)["rows"]), 1)
                with self.assertRaisesRegex(sqlite3.OperationalError, "paused for a move"):
                    other.execute("INSERT INTO _builds VALUES (1, 'held')")
                with self.assertRaisesRegex(sqlite3.OperationalError, "paused for a move"):
                    reader.execute("INSERT INTO folders(group_name, name) VALUES ('g', 'held')")
                with self.assertRaisesRegex(sqlite3.OperationalError, "paused for a move"):
                    reader.execute("PRAGMA user_version=21")
                with self.assertRaisesRegex(log_client.LogRefused, "paused for a move"):
                    self.insert_log()
            finally:
                original.commit()
            self.assertEqual(pause.result(timeout=5), {"drained": True})
        checkpoints = self.control.call("checkpoints", args)

        def caught_up():
            positions = copy.standby_positions(self.home)
            return all(positions[rel] is not None and
                       all(positions[rel][key] == value for key, value in expected.items())
                       for rel, expected in checkpoints.items())

        self.assertTrue(_wait(caught_up))
        with sqlite3.connect(os.path.join(self.data, "lighthouse.db")) as conn:
            self.assertEqual(self.names(conn), ["first", "admitted"])
        with self.assertRaisesRegex(rpc.Refused, "source positions changed"):
            self.control.call("fence", dict(args, positions={}, destination="vm1"))
        self.control.call("fence", dict(args, positions=checkpoints, destination="vm1"))
        self.stop_server()
        with self.assertRaisesRegex(NotWritten, "the log service does not answer"):
            Writes(self.server).insert("g", [{"type": "user_message", "payload": {}}])
        self.proc = start_service(self.server)
        with write_gate.connect(self.server) as restarted:
            self.assertEqual(restarted.call("status")["phase"], "fenced")
            with self.assertRaisesRegex(rpc.Refused, "only the matching paused move"):
                restarted.call("resume", args)
        with self.assertRaisesRegex(sqlite3.OperationalError, "paused for a move"):
            self.source_writer()

    def test_clients_hold_new_writes_while_reads_and_admitted_writes_go_on(self):
        writer = self.source_writer()
        reader = self.source_writer()
        args = {"move": "clients-wait"}
        writer.execute("BEGIN IMMEDIATE")
        writer.execute("INSERT INTO folders(group_name, name) VALUES ('g', 'admitted')")
        self.assertFalse(self.control.call("pause", dict(args, wait=0))["drained"])
        with mock.patch.object(db, "MOVE_WAIT", 2.0), mock.patch.object(log_client, "MOVE_WAIT", 2.0):
            with ThreadPoolExecutor() as pool:
                sql = pool.submit(self.source_writer)
                log = pool.submit(self.insert_log)
                try:
                    self.assertFalse(sql.done())
                    self.assertFalse(log.done())
                    self.assertEqual(self.names(reader), ["first"])
                    writer.commit()
                    self.assertTrue(self.control.call("pause", dict(args, wait=1))["drained"])
                    self.assertEqual(self.names(reader), ["first", "admitted"])
                finally:
                    self.control.call("resume", args)
                resumed = sql.result(timeout=3)
                resumed.execute("INSERT INTO folders(group_name, name) VALUES ('g', 'waited')")
                self.assertEqual(len(log.result(timeout=3)["rows"]), 1)
        self.assertEqual(self.names(reader), ["first", "admitted", "waited"])
        self.assertEqual(len(self.log.call("query", db=self.log_db)["rows"]), 1)

    def test_pause_timeout_can_be_aborted(self):
        original = self.source_writer()
        original.execute("BEGIN IMMEDIATE")
        args = {"move": "test-abort"}
        try:
            self.assertEqual(self.control.call("pause", dict(args, wait=0.01)), {"drained": False})
            with self.assertRaisesRegex(rpc.Refused, "paused and drained"):
                self.control.call("fence", dict(args, positions={}, destination="vm1"))
            with self.assertRaisesRegex(rpc.Refused, "only the matching paused move"):
                self.control.call("resume", {"move": "another"})
            self.control.call("resume", args)
            self.assertEqual(len(self.insert_log()["rows"]), 1)
        finally:
            original.rollback()
        original.execute("INSERT INTO folders(group_name, name) VALUES ('g', 'after abort')")
        self.assertEqual(self.names(original), ["first", "after abort"])

    def test_aborting_a_later_move_preserves_the_current_authority_after_restart(self):
        self.stop_server()
        write_gate.persist(self.server, "open", "first-move")
        self.proc = start_service(self.server)
        args = {"move": "second-move"}
        with write_gate.connect(self.server) as current:
            self.assertTrue(current.call("pause", dict(args, wait=2))["drained"])
        self.stop_server()
        self.proc = start_service(self.server)
        with write_gate.connect(self.server) as restarted:
            restarted.call("resume", args)
            self.assertEqual(restarted.call("status")["move"], "first-move")
        self.assertEqual(write_gate.read_state(self.server), ("open", "first-move"))
        self.assertEqual(len(self.insert_log()["rows"]), 1)

    def test_final_checkpoint_includes_history_already_pruned(self):
        self.assertTrue(_wait(lambda: all(copy.standby_positions(self.home).values())))
        path = os.path.join(self.server, "lighthouse.db")
        conn = sqlite3.connect(path, isolation_level=None)
        self.addCleanup(conn.close)
        before = changes.position(conn, log=False)
        self.assertGreater(before["seq"], 0)
        self.assertGreater(changes.prune(conn, before["seq"]), 0)
        args = {"move": "test-pruned"}
        self.assertTrue(self.control.call("pause", dict(args, wait=2))["drained"])
        self.assertEqual(self.control.call("checkpoints", args)["lighthouse.db"], before)

    def test_service_crash_keeps_the_pause_and_rolls_back_uncommitted_work(self):
        writer = self.source_writer()
        writer.execute("BEGIN IMMEDIATE")
        writer.execute("INSERT INTO folders(group_name, name) VALUES ('g', 'uncommitted')")
        args = {"move": "test-crash"}
        self.assertFalse(self.control.call("pause", dict(args, wait=0))["drained"])
        self.proc.kill()
        self.proc.wait(timeout=5)
        self.proc = start_service(self.server)
        with write_gate.connect(self.server) as restarted:
            self.assertEqual(restarted.call("status"), {"phase": "paused", "move": "test-crash", "active": 0})
            with self.assertRaisesRegex(sqlite3.OperationalError, "paused for a move"):
                self.source_writer()
            reader = db.connect(os.path.join(self.server, "lighthouse.db"), home=self.server, read_only=True)
            self.addCleanup(reader.close)
            self.assertEqual(self.names(reader), ["first"])
            restarted.call("resume", args)
        self.source_writer().execute("INSERT INTO folders(group_name, name) VALUES ('g', 'resumed')")
        self.assertEqual(self.names(reader), ["first", "resumed"])


    def test_promotes_a_caught_up_standby_and_recovers_after_partially_preparing_it(self):
        self.assertTrue(_wait(lambda: all(copy.standby_positions(self.home).values())))
        writer = self.source_writer()
        writer.executescript("""
            CREATE TABLE item (id INTEGER PRIMARY KEY AUTOINCREMENT);
            CREATE TABLE audited (id INTEGER);
            CREATE TRIGGER audit_item AFTER INSERT ON item BEGIN INSERT INTO audited VALUES (NEW.id); END;
            PRAGMA user_version=12;
            INSERT INTO item VALUES (100);
            DELETE FROM item;
        """)
        path = os.path.join(self.server, "lighthouse.db")
        with rpc.Client(homes.db_socket(self.server), interface="db", version="1.0") as raw:
            session = raw.call("open", {"db": path, "write": True})["session"]
            raw.call("run", {"session": session, "sql": "INSERT INTO item DEFAULT VALUES", "txid": "before-move"})
            raw.call("close", {"session": session})
        move = "promotion"
        scoped = {"name": "lab", "scope": {"groups": ["g"]}}
        list_copy(self.server, "lab-copy", scoped)
        list_copy(self.data, "stale-copy", {"scope": "whole"})
        with self.assertRaisesRegex(RuntimeError, "already has a log or copy service"):
            server_move.promote(self.control, self.home, move)
        positions = server_move.freeze(self.control, self.home, move)
        self.assertEqual(server_move.freeze(self.control, self.home, move), positions)
        self.standby.__exit__(None, None, None)

        prepare = server_move._prepare_database

        def fail_partway(source, data, rel, given, position):
            if rel == "lighthouse.db":
                raise OSError("simulated destination restart")
            return prepare(source, data, rel, given, position)

        with mock.patch.object(server_move, "_prepare_database", side_effect=fail_partway):
            with self.assertRaisesRegex(OSError, "simulated destination restart"):
                server_move.promote(self.control, self.home, move)
        self.assertEqual(write_gate.read_state(self.data), ("staged", move))
        with self.assertRaisesRegex(RuntimeError, "finish the staged server promotion"):
            with copy.standby(self.home, self.stopping):
                self.fail("a staged destination restarted replication")
        self.assertEqual(self.control.call("status")["phase"], "fenced")

        self.assertEqual(server_move.promote(self.control, self.home, move), self.data)
        self.assertTrue(homes.is_server(self.data))
        self.assertEqual(write_gate.read_state(self.data), ("open", move))
        self.assertEqual(changes.copies(self.data), {"lab-copy": scoped})
        proc = start_service(self.data)

        def stop():
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=10)

        self.addCleanup(stop)
        path = os.path.join(self.data, "lighthouse.db")
        with rpc.Client(homes.db_socket(self.data), interface="db", version="1.0") as raw:
            found = raw.call("committed", {"db": path, "txid": "before-move"})
            self.assertEqual((found["committed"], found["lastrowid"]), (True, 101))
        with db.connect(path, home=self.data, isolation_level=None) as new_writer:
            self.assertEqual(new_writer.execute("PRAGMA user_version").fetchone()[0], 12)
            new_writer.execute("INSERT INTO item DEFAULT VALUES")
            self.assertEqual(new_writer.execute("SELECT id FROM audited ORDER BY id").fetchall(),
                             [(100,), (101,), (102,)])
        self.assertEqual(server_move.promote(self.control, self.home, move), self.data)
        with self.assertRaisesRegex(sqlite3.OperationalError, "paused for a move"):
            writer.execute("INSERT INTO item DEFAULT VALUES")

    def test_move_back_reuses_the_fenced_sources_databases(self):
        original = self.source_writer()
        original.executescript("""
            CREATE TABLE audited (name TEXT);
            CREATE TRIGGER audit_folder AFTER INSERT ON folders BEGIN INSERT INTO audited VALUES (NEW.name); END;
        """)
        def schema_copied():
            with sqlite3.connect(os.path.join(self.data, "lighthouse.db")) as replica:
                return replica.execute("SELECT 1 FROM sqlite_master WHERE name = 'audited'").fetchone() is not None

        self.assertTrue(_wait(schema_copied))
        positions = server_move.freeze(self.control, self.home, "out")
        self.standby.__exit__(None, None, None)
        server_move.promote(self.control, self.home, "out")
        list_copy(self.data, "mac", {"name": "mac", "machine": "mac", "scope": "whole"})
        promoted = start_service(self.data)
        self.addCleanup(promoted.wait, 10)
        self.addCleanup(promoted.terminate)

        self.stop_server()
        replacement = write_gate.connect(self.data)
        self.addCleanup(replacement.close)
        server_move.reuse_as_copy(self.server, replacement, self.data, "mac", "out", positions)
        self.assertEqual(write_gate.read_state(self.server), ("fenced", "out"))
        for rel, pos in copy.standby_positions(self.server).items():
            self.assertEqual({key: pos[key] for key in positions[rel]}, positions[rel])

        for there, here in ((homes.db_socket(self.data), homes.upstream_db_socket(self.server)),
                            (homes.log_socket(self.data), homes.upstream_log_socket(self.server))):
            os.makedirs(os.path.dirname(here), exist_ok=True)
            os.symlink(there, here)
        with copy.standby(self.server, threading.Event()):
            path = os.path.join(self.data, "lighthouse.db")
            with db.connect(path, home=self.data, isolation_level=None) as writer:
                writer.execute("INSERT INTO folders(group_name, name) VALUES ('g', 'from the second server')")
            server_move.freeze(replacement, self.server, "back")

        server_move.promote(replacement, self.server, "back")
        self.assertEqual(write_gate.read_state(self.server), ("open", "back"))
        self.assertEqual(write_gate.read_state(self.data), ("fenced", "back"))
        self.proc = start_service(self.server)
        back = self.source_writer()
        back.execute("INSERT INTO folders(group_name, name) VALUES ('g', 'back home')")
        self.assertEqual(back.execute("SELECT name FROM audited ORDER BY rowid").fetchall(),
                         [("from the second server",), ("back home",)])

    def test_only_the_destination_named_in_the_fence_can_promote(self):
        move = "bound-to-vm1"
        positions = server_move.freeze(self.control, self.home, move)
        other = os.path.join(self.tmp, "other")
        copy.mark(other, self.server, "vm2")
        with self.assertRaisesRegex(ValueError, "another destination"):
            server_move.promote(self.control, other, move)
        with self.assertRaisesRegex(rpc.Refused, "another destination"):
            self.control.call("fence", {"move": move, "positions": positions, "destination": "vm2"})
        self.stop_server()
        self.proc = start_service(self.server)
        with write_gate.connect(self.server) as restarted:
            self.assertEqual(restarted.call("target", {"move": move}), "vm1")

    def test_freeze_timeout_reopens_source(self):
        with mock.patch.object(copy, "standby_positions", return_value={}):
            with self.assertRaisesRegex(TimeoutError, "standby did not catch up"):
                server_move.freeze(self.control, self.home, "timeout", wait=0.15)
        self.assertEqual(self.control.call("status")["phase"], "open")
