"""Provider measurements on a copy, through the context handler, local policy store and database services."""
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from contextlib import closing
from unittest import mock

import _suite_home  # noqa: F401
from test_db_copy_service import CopyBed, _wait, start_service
from context_lines import Service
from lighthouse.agents.context import service
from lighthouse.agents.protocols import context_client
from lighthouse.utils import rpc
from lighthouse.agents.context.store import owner, paths, reads, schema
from lighthouse.agents.context.store.measurements import Measurements
from lighthouse.agents.context.store.policy_store import Store
from lighthouse.core import home as homes


class ProviderMeasurements(CopyBed):
    def make_databases(self):
        super().make_databases()
        with closing(sqlite3.connect(homes.context_db(self.server))) as conn:
            conn.execute("ATTACH DATABASE ? AS log", (homes.log_db(self.server),))
            schema.create(conn)
            self.read_id = reads.record_read(conn, None, [], manager="policy")

    def test_offline_measurement_is_visible_to_policy_and_resumes_on_restart(self):
        box = Measurements(self.home)

        def worker():
            process = Service(self.home)
            self.addCleanup(process.stop)
            homes.run(self.home, make=True)
            socket = homes.context_socket(self.home)
            process._start([service.RUN, "--home", self.home, "--socket", socket, "--worker", "1"], "context.log")
            if not _wait(lambda: rpc.ping(socket, 0.5) is not None):
                self.fail((Path(self.home) / "logs" / "context.log").read_text())
            context = context_client.connect(socket)
            self.addCleanup(context.rpc.close)
            return process, context

        process, ops = worker()
        log = homes.log_db(self.home)
        store = Store(self.here("agents/context.db", read_only=True, attach=[{"db": log, "as": "log"}]), "g", log)
        server = self.there("agents/context.db")

        def reported():
            return server.execute("SELECT real_tokens FROM _reads WHERE read_id=?", (self.read_id,)).fetchone()[0]

        self.stop_server()
        self.assertEqual(ops.measured(group="g", read_id=self.read_id, tokens=123), {"recorded": True})
        with paths.at(self.home):
            self.assertEqual(store.last_read()["real_tokens"], 123)
        self.assertIsNone(reported())
        # A later count supersedes the one whose upload failed.
        self.assertTrue(ops.measured(group="g", read_id=self.read_id, tokens=234)["recorded"])
        process.stop()
        self.proc = start_service(self.server)
        worker()
        self.assertTrue(_wait(lambda: reported() == 234))

        def drained():
            with closing(sqlite3.connect(box.path)) as conn:
                return conn.execute("SELECT count(*) FROM counts").fetchone()[0] == 0

        self.assertTrue(_wait(drained))
        with paths.at(self.home):
            self.assertEqual(store.last_read()["real_tokens"], 234)
        with closing(owner.connect(self.home)) as local:
            self.assertEqual(reads.last_read(local)["real_tokens"], 234)

    def test_correction_during_upload_survives_its_ack_and_reused_id_is_guarded(self):
        box = Measurements(self.home)
        server = self.there("agents/context.db")

        def tokens():
            return server.execute("SELECT real_tokens FROM _reads WHERE read_id=?", (self.read_id,)).fetchone()[0]

        self.assertTrue(box.record("g", self.read_id, 200))
        session = box._session

        def correct(read_only):
            if not read_only:
                self.assertTrue(Measurements(self.home).record("g", self.read_id, 300))
            return session(read_only)

        with mock.patch.object(box, "_session", correct):
            self.assertEqual(box.send_batch(), 1)
        self.assertEqual(tokens(), 200)
        self.assertEqual(box.send_batch(), 1)
        self.assertEqual(tokens(), 300)
        self.assertFalse(box.record("g", self.read_id + 100, 10))
        self.assertTrue(box.record("g", self.read_id, 400))
        server.execute("UPDATE _reads SET read_at='another read' WHERE read_id=?", (self.read_id,))
        box.send_batch()
        self.assertEqual(tokens(), 300)

    def test_workers_can_accept_their_first_counts_together(self):
        box = Measurements(self.home)
        start = Barrier(8)

        def submit(tokens):
            start.wait()
            return box.record("g", self.read_id, tokens)

        with ThreadPoolExecutor(8) as pool:
            self.assertTrue(all(pool.map(submit, range(1, 9))))
        self.assertEqual(box.send_batch(), 1)

    def test_policy_keeps_count_until_replica_applies_its_commit(self):
        box = Measurements(self.home)
        replica = self.running.svc.copy_of(homes.context_db(self.home))
        self.assertTrue(box.record("g", self.read_id, 1729))
        log = homes.log_db(self.home)
        store = Store(self.here("agents/context.db", read_only=True, attach=[{"db": log, "as": "log"}]), "g", log)
        with paths.at(self.home), mock.patch.object(replica, "pull"):
            self.assertEqual(box.send_batch(), 1)
            self.assertEqual(box.send_batch(), 0)
            self.assertIsNone(reads.last_read(store.conn)["real_tokens"])
            self.assertEqual(store.last_read()["real_tokens"], 1729)
        self.assertTrue(replica.settle())
        self.assertEqual(box.send_batch(), 0)
        with closing(sqlite3.connect(box.path)) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM counts").fetchone()[0], 0)
