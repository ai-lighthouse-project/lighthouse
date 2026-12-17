"""An owner's durable queue and the log service's event upload and cursor over real RPC."""
import json
import os
import sqlite3
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import _suite_home  # noqa: F401
from test_log_core import ServiceBase
from lighthouse.core.log import log_client, sync
from lighthouse.utils import rpc


def event(text, at="2026-12-11T10:00:00Z"):
    return {"type": "user_message", "properties": {"channel": "c"}, "payload": text, "at": at}


class EventSyncTest(ServiceBase):
    def setUp(self):
        super().setUp()
        self.declare_message()
        self.log = log_client.connect(self.path)
        self.addCleanup(self.log.rpc.close)

    def send(self, origin, first, *events):
        return self.log.sync_events(self.db, origin, first, events)

    def entries(self, after=0, limit=256):
        return self.log.synced_events(self.db, after, limit)["entries"]

    def test_offline_owner_reopens_and_syncs_after_another_owner(self):
        path = os.path.join(self.home, "owner.db")
        conn = sqlite3.connect(path)
        box = sync.Outbox(conn, "A")
        conn.execute("CREATE TABLE local_messages (message TEXT)")
        with conn:
            conn.execute("INSERT INTO local_messages VALUES ('early')")
            self.assertEqual(box.enqueue(event("early")), 1)
        conn.close()
        self.assertEqual(self.entries(), [])
        self.send("B", 1, event("later", "2026-12-11T10:05:00Z"))
        [seen] = self.entries(limit=1)
        conn = sqlite3.connect(path)
        self.addCleanup(conn.close)
        box = sync.Outbox(conn, "A")
        self.assertEqual(conn.execute("SELECT message FROM local_messages").fetchone(), ("early",))
        with self.assertRaisesRegex(ValueError, "another instance"):
            sync.Outbox(conn, "B").send_batch(self.log, self.db)
        with self.assertRaisesRegex(RuntimeError, "rollback"), conn:
            conn.execute("INSERT INTO local_messages VALUES ('discard')")
            box.enqueue(event("discard"))
            raise RuntimeError("rollback")
        self.assertEqual(box.send_batch(self.log, self.db), 1)
        [late] = self.entries(seen["position"])
        self.assertEqual((late["instance"], late["sequence"]), ("A", 1))
        self.assertEqual(self.log.body(self.db, late["row"])["inserted_at"], "2026-12-11T10:00:00Z")
        with conn:
            conn.execute("BEGIN")
            self.assertEqual(box.enqueue(event("next")), 2)
        self.assertEqual(box.send_batch(self.log, self.db), 1)
        self.assertEqual(box.send_batch(self.log, self.db), 0)

    def test_lost_ack_retried_by_sender_even_for_an_event_without_an_application_id(self):
        path = os.path.join(self.home, "owner.db")
        conn = sqlite3.connect(path)
        box = sync.Outbox(conn, "A")
        with conn:
            conn.execute("BEGIN")
            box.enqueue(event("hello"))
        conn.close()
        upload = self.log.sync_events
        stop = threading.Event()
        attempts = []

        def lose_first(**kwargs):
            result = upload(**kwargs)
            attempts.append(kwargs["first"])
            if len(attempts) == 1:
                raise rpc.Lost("acknowledgment lost")
            stop.set()
            return result

        def worker():
            db = sqlite3.connect(path)
            try:
                sync.send_pending(sync.Outbox(db, "A"), self.log, self.db, stop, interval=0.01)
            finally:
                db.close()

        with patch.object(self.log, "sync_events", lose_first), ThreadPoolExecutor(1) as pool:
            running = pool.submit(worker)
            try:
                running.result(timeout=5)
            finally:
                stop.set()
        self.assertEqual(attempts, [1, 1])
        self.assertEqual(len(self.entries()), 1)
        self.assertEqual(len(self.log.query(self.db)["rows"]), 1)
        conn = sqlite3.connect(path)
        self.addCleanup(conn.close)
        self.assertEqual(sync.Outbox(conn, "A").send_batch(self.log, self.db), 0)

    def test_overlapping_replays_conflicts_and_atomic_failure(self):
        a, b = event("one"), event("two")
        self.send("A", 1, a)
        self.assertEqual(self.send("A", 1, a, b), {"through": 2})
        with self.assertRaisesRegex(rpc.Refused, "missing origin sequence 3"):
            self.send("A", 4, a)
        with self.assertRaisesRegex(rpc.Refused, "different event"):
            self.send("A", 2, a)
        with self.assertRaises(rpc.Refused):
            self.send("A", 3, a, dict(b, type="undeclared"))
        self.assertEqual(len(self.entries()), 2)
        self.assertEqual(len(self.log.query(self.db)["rows"]), 2)
        self.assertEqual(self.send("A", 3, a), {"through": 3})

    def test_concurrent_uploads_of_the_same_event_get_one_position(self):
        e = event("overlap")
        with ThreadPoolExecutor(4) as pool:
            answers = list(pool.map(lambda _: self.send("A", 1, e), range(8)))
        self.assertEqual(answers, [{"through": 1}] * 8)
        self.assertEqual(len(self.entries()), 1)
        self.assertEqual(len(self.log.query(self.db)["rows"]), 1)

    def test_replayed_upload_leaves_later_withdrawal_intact(self):
        e = dict(event("one"), id="message-1")
        self.log.insert(self.db, [e])
        self.send("A", 1, e)
        [entry] = self.entries()
        self.assertEqual(entry["row"], 1)
        self.log.withdraw(self.db, [entry["row"]])
        self.send("A", 1, e)
        self.assertEqual(self.log.query(self.db)["rows"], [])
        self.assertEqual(self.entries(), [entry])

    def test_a_row_named_by_its_upload_sequence_is_stored_as_this_log_s_row_of_that_event(self):
        self.log.insert(self.db, [event("another instance's, first here")])
        link = {"type": "user_message", "properties": {"channel": "c"}, "at": "2026-12-11T10:00:01Z",
                "payload": {"cid": "page:1", "row": 1, "row_sequence": 1}}
        self.assertEqual(self.send("A", 1, event("hello"), link), {"through": 2})
        message, stored = (self.log.body(self.db, e["row"]) for e in self.entries() if e["instance"] == "A")
        self.assertEqual(json.loads(message["payload_json"]), "hello")
        self.assertEqual(json.loads(stored["payload_json"]), {"cid": "page:1", "row": message["row"]})
        self.assertNotEqual(message["row"], 1)
        self.assertEqual(self.send("A", 1, event("hello"), link), {"through": 2})    # sent again: told by its digest
        self.assertEqual(len(self.log.query(self.db)["rows"]), 3)


if __name__ == "__main__":
    unittest.main()
