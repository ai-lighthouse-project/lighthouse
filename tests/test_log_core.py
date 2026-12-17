"""The log service (DESIGN.md, "Steps 16-21", 3.2; step 19), core's: the home's one writer of events -- its protocol,
its group commit, its `follow`, told at once when it is down -- the read schema, declared, and the query library.
Its writers are test_log_service.py's."""

import json
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.core import home as homes  # noqa: E402
from lighthouse.core.clients import log as log_client  # noqa: E402
from lighthouse.core.log import query, schema as log_schema, service as log_service  # noqa: E402


def start_service(home: str) -> subprocess.Popen:
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", log_client.ENV)}
    env["PYTHONPATH"] = ROOT
    p = subprocess.Popen([sys.executable, "-P", "-m", "lighthouse.core.log.service", "--home", home], cwd=ROOT, env=env,
                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if not log_client.wait_for(homes.log_socket(home), 10):
        p.kill()
        raise RuntimeError(f"no log service: {p.stdout.read().decode(errors='replace')}")
    return p


class ServiceBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = os.path.realpath(self.tmp.name)
        self.proc = start_service(self.home)
        self.addCleanup(self._stop)
        self.path = homes.log_socket(self.home)
        self.client = log_client.Client(self.path)
        self.addCleanup(self.client.close)
        self.db = os.path.join(self.home, "log.db")

    def _stop(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            self.proc.wait(15)
        self.proc.stdout.close()

    def call(self, op, **args):
        return self.client.call(op, **args)

    def declare_message(self):
        self.call("open", db=self.db, create=True)
        return self.call("declare", db=self.db, types=[{"name": "user_message", "properties": [
            {"name": "channel", "identifies": True}]}])["types"]["user_message"]


class ProtocolTest(ServiceBase):
    def test_the_service_has_its_own_sqlite_scratch_directory(self):
        scratch = os.path.join(homes.run(self.home), "sqlite-tmp")
        self.assertTrue(os.path.isdir(scratch))
        self.assertEqual(os.stat(scratch).st_mode & 0o777, 0o700)

    def test_an_event_stored_once_taken_back_sent_again_and_counted(self):
        tid = self.declare_message()
        one = {"type_id": tid, "id": "a", "payload": {"x": 1}, "text": "hi there", "properties": {"channel": "c1"}}
        self.assertEqual(self.call("insert", db=self.db, events=[one])["rows"], [1])
        self.assertEqual(self.call("insert", db=self.db, events=[one])["rows"], [None])          # the same event
        other = dict(one, properties={"channel": "c2"})                                        # another's: its own
        self.assertEqual(self.call("insert", db=self.db, events=[other])["rows"], [2])
        self.assertEqual(self.call("withdraw", db=self.db, rows=[1])["withdrawn"], 1)
        with query.reading(self.db) as conn:
            self.assertEqual([r["row"] for r in query.rows(conn)], [2])                         # the kept rule
            self.assertEqual([r["row"] for r in query.rows(conn, withdrawn=True)], [1, 2])
        got = self.call("insert", db=self.db, events=[{"type_id": tid, "id": "a", "stored": True,
                                                       "properties": {"channel": "c1"}}])
        self.assertEqual((got["rows"], got["kept"]), ([None], [1]))                             # revived
        self.assertEqual(self.call("counts", db=self.db, properties={"channel": "c1"}, counts={"a": 7})["events"], 1)
        body = self.call("body", db=self.db, row=1)
        self.assertEqual((json.loads(body["payload_json"]), body["tokens"], body["properties"]),
                         ({"x": 1}, 7, {"channel": "c1"}))
        with query.reading(self.db) as conn:
            self.assertEqual(query.row(conn, 1, ("counted", "type")), {"counted": 1, "type": "user_message"})
            self.assertEqual(query.row(conn, 2, ("tokens",)), {"tokens": 2})                    # its rough count

    def test_one_event_refused_none_of_the_request_is_stored(self):
        tid = self.declare_message()
        with self.assertRaisesRegex(log_client.LogRefused, "declares no property"):
            self.call("insert", db=self.db, events=[{"type_id": tid, "payload": {}},
                                                    {"type_id": tid, "payload": {}, "properties": {"nope": 1}}])
        self.assertEqual(self.call("query", db=self.db)["rows"], [])
        with self.assertRaisesRegex(log_client.LogRefused, "no event type"):
            self.call("insert", db=self.db, events=[{"type": "not_declared", "payload": {}}])

    def test_add_types_declares_what_an_app_s_events_carry(self):
        self.call("open", db=self.db, create=True)
        rows = self.call("insert", db=self.db, add_types=True, events=[
            {"type": "notes.added", "payload": {"t": 1}, "properties": {"app": "notes", "instance": "i1"}}])["rows"]
        self.assertEqual(rows, [1])
        with query.reading(self.db) as conn:
            self.assertEqual(query.rows(conn, types=["notes.added"])[0]["properties"], {"app": "notes", "instance": "i1"})

    def test_a_declare_adds_each_property_to_the_other_tables_in_the_same_transaction(self):
        os.makedirs(os.path.dirname(self.db), exist_ok=True)
        conn = sqlite3.connect(self.db)
        conn.execute("CREATE TABLE _reads (read_id INTEGER PRIMARY KEY)")
        conn.execute("CREATE TABLE _made_items (made_id INTEGER PRIMARY KEY)")
        conn.commit()
        conn.close()
        self.call("open", db=self.db)
        got = self.call("declare", db=self.db, types=[{"name": "t", "properties": [{"name": "lane"}]}],
                        also=["_reads", "_made_items"])
        self.assertEqual(got["new"], ["lane"])
        with query.reading(self.db) as conn:
            for table in ("events", "_reads", "_made_items"):
                self.assertIn("p_lane", query.columns(conn, table))
        with self.assertRaisesRegex(log_client.LogRefused, "not a table"):
            self.call("declare", db=self.db, types=[], add=["x"], also=["_reads; DROP TABLE events"])

    def test_a_database_outside_its_home_or_not_there_is_refused(self):
        with self.assertRaisesRegex(log_client.LogRefused, "not a database of this home"):
            self.call("insert", db="/tmp/elsewhere.db", events=[])
        with self.assertRaisesRegex(log_client.LogRefused, "no database"):
            self.call("insert", db=os.path.join(self.home, "log.db"), events=[])
        self.assertFalse(os.path.exists(os.path.join(self.home, "groups", "new")))

    def test_follow_tells_each_commit_with_its_writer_s_tag(self):
        tid = self.declare_message()
        seen = []
        feed = log_client.follow(self.path, seen.append)
        self.addCleanup(feed.close)
        self.assertTrue(feed.following.wait(5))
        self.call("insert", db=self.db, tag={"gatherer": "g"}, events=[
            {"type_id": tid, "id": "a", "payload": {}, "properties": {"channel": "c1"}},
            {"type_id": tid, "id": "b", "payload": {}, "properties": {"channel": "c1"}}])
        self.call("withdraw", db=self.db, rows=[2], properties={"channel": "c1"}, tag={"gatherer": "g"})
        end = time.time() + 5
        while len(seen) < 2 and time.time() < end:
            time.sleep(0.02)
        self.assertEqual([(c["kind"], c.get("row"), c["properties"], c["tag"]) for c in seen],
                         [("rows", 2, {"channel": "c1"}, {"gatherer": "g"}),
                          ("withdrawn", None, {"channel": "c1"}, {"gatherer": "g"})])
        self.assertEqual(seen[0]["first"], 1)

    def test_requests_queued_during_a_commit_go_in_the_next_together(self):
        tid = self.declare_message()
        before = self.call("stats")["commits"]
        n = 120

        def one(i):
            log_client.Client(self.path).call("insert", db=self.db, events=[
                {"type_id": tid, "id": f"m{i}", "payload": {"i": i}, "properties": {"channel": "c"}}])
        threads = [threading.Thread(target=one, args=(i,)) for i in range(n)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
        stats = self.call("stats")
        self.assertEqual(len(self.call("query", db=self.db, limit=1000)["rows"]), n)   # every one, each once
        self.assertLessEqual(stats["batch_max"], log_service.MAX_REQUESTS)
        self.assertLessEqual(stats["commits"] - before, n)

    def test_down_it_is_told_at_once(self):
        self._stop()
        began = time.monotonic()
        with self.assertRaises(log_client.LogDown):
            log_client.Client(self.path).call("ping")
        self.assertLess(time.monotonic() - began, 1.0)


class ClientWaitTest(unittest.TestCase):
    def test_a_write_waits_past_an_index_build_any_other_call_as_before(self):
        """Step 39: a write waits at least 3x an index's build on a log from before it (the log service's first commit
        after a restart), so that none times out meanwhile and is sent again -- the first still committed."""
        client = log_client.Client("/nowhere")
        asked = {}
        client.rpc = mock.Mock(connected=True, call=lambda op, args, timeout: asked.update({op: timeout}) or {})
        for op in ("open", "declare", "insert", "withdraw", "counts", "query", "body", "stats"):
            client.call(op)
        client.call("insert", timeout=5.0)
        self.assertEqual(asked, {"open": log_client.WRITE_WAIT, "declare": log_client.WRITE_WAIT,
                                 "insert": 5.0, "withdraw": log_client.WRITE_WAIT, "counts": log_client.WRITE_WAIT,
                                 "query": log_client.CALL_WAIT, "body": log_client.CALL_WAIT, "stats": log_client.CALL_WAIT})
        self.assertGreaterEqual(log_client.WRITE_WAIT, 3 * 30)


class ReadSchemaTest(unittest.TestCase):
    def test_the_schema_as_declared_is_what_a_file_has(self):
        conn = sqlite3.connect(":memory:")
        log_schema.create(conn)
        self.assertEqual(log_schema.check(conn), [])
        described = log_schema.describe()
        self.assertEqual(described["version"], log_schema.VERSION)
        for table, columns in described["tables"].items():
            self.assertEqual([r[1] for r in conn.execute(f"PRAGMA table_info({table})")], columns)
        self.assertEqual(described["mutable"]["events"], ["tokens", "counted"])
        self.assertEqual(described["property_prefix"], "p_")
        from lighthouse.agents.context.interface import property_column
        self.assertEqual(property_column("channel"), log_schema.column("channel"))    # ag's rule is the schema's
        from lighthouse.agents.context.store import operations
        self.assertEqual(operations.KEPT, log_schema.KEPT)

    def test_two_connections_making_a_new_file_s_index_at_once_make_it_once(self):
        """A new file's identity index made by two connections at once (ag on its own, no transaction, and a writer
        of the platform's): the second, its turn coming as the first makes it, finds it there as declared."""
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "log.db")
            first, second = (sqlite3.connect(path, timeout=10, check_same_thread=False) for _ in range(2))
            self.addCleanup(first.close)
            self.addCleanup(second.close)
            log_schema.create(first)
            first.execute("DROP INDEX events_id")                       # as a new file is: its tables, no index yet
            errors = []

            def other():
                try:
                    log_schema.create(second)
                except Exception as exc:  # noqa: BLE001 - what the test looks for
                    errors.append(exc)

            meanwhile = []

            def at(statement):                              # the first's own making of the index: the other's turn
                if statement.startswith("CREATE UNIQUE INDEX events_id") and not meanwhile:
                    meanwhile.append(threading.Thread(target=other))
                    meanwhile[0].start()
                    meanwhile[0].join(0.5)                  # (made already, or waiting for the first's write lock)
            first.set_trace_callback(at)
            log_schema.create(first)
            first.set_trace_callback(None)
            meanwhile[0].join(10)
            self.assertEqual(errors, [])
            [(sql,)] = first.execute("SELECT sql FROM sqlite_master WHERE type = 'index' AND name = 'events_id'")
            self.assertEqual(sql, log_schema.events_index_sql(first))

    def test_the_conversations_index_follows_the_identity_and_a_file_from_before_it_gets_it(self):
        """Each conversation's events with an id, in the order stored, with their types: over the identifying
        properties as `events_id` is, made again as they change; a file from before it gets it from `create` (what
        the log service runs on its first commit)."""
        from lighthouse.core.log import store
        conn = sqlite3.connect(":memory:", isolation_level=None)
        self.addCleanup(conn.close)
        log_schema.create(conn)

        def index():
            found = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'index' AND name = ?",
                                 (log_schema.CONVERSATION_INDEX,)).fetchone()
            return found and found[0]
        tail = "row_id, event_type_id) WHERE event_id IS NOT NULL"
        self.assertEqual(index(), f"CREATE INDEX events_conversation ON events ({tail}")
        store.declare(conn, [{"name": "a", "properties": [{"name": "channel", "identifies": True}]}])
        self.assertEqual(index(), f"CREATE INDEX events_conversation ON events (ifnull(p_channel, ''), {tail}")
        store.declare(conn, [{"name": "b", "properties": [{"name": "lane", "identifies": True}, {"name": "x"}]}])
        self.assertEqual(index(), f"CREATE INDEX events_conversation ON events (ifnull(p_channel, ''), "
                                  f"ifnull(p_lane, ''), {tail}")
        self.assertEqual(index(), log_schema.conversation_index_sql(conn))
        conn.execute("DROP INDEX events_conversation")                     # a file from before it
        log_schema.create(conn)
        self.assertEqual(index(), log_schema.conversation_index_sql(conn))
        self.assertFalse(conn.in_transaction)                              # (made in a transaction of its own)


class QueryTest(unittest.TestCase):
    def test_history_identity_checks_are_batched_per_channel(self):
        from lighthouse.core.log import store
        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        log_schema.create(conn)
        ids = store.declare(conn, [{"name": "a", "properties": [{"name": "channel", "identifies": True}]}])
        sp = store.spec(conn)
        store.insert_row(conn, sp.names, ("t", "existing", ids["a"], "{}", 1, "text", "c1"))
        batch = [(("c1",), "existing"), (("c2",), "existing"), (("c1",), None), (("c1",), "existing")]
        batch.extend((("c1",), str(i)) for i in range(600))
        queries = []
        conn.set_trace_callback(queries.append)
        self.assertEqual(store.stored_indexes(conn, sp, batch), {0, 3})
        self.assertEqual(len(queries), 3)

    def test_log_readers_use_memory_only_when_requested(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "log.db")
            sqlite3.connect(path).close()
            with query.reading(path) as conn:
                self.assertEqual(conn.execute("PRAGMA temp_store").fetchone()[0], 0)
            conn = query.connect(path, memory_temp=True)
            try:
                self.assertEqual(conn.execute("PRAGMA temp_store").fetchone()[0], 2)
            finally:
                conn.close()

    def test_rows_by_type_property_and_order(self):
        conn = sqlite3.connect(":memory:")
        log_schema.create(conn)
        from lighthouse.core.log import store
        ids = store.declare(conn, [{"name": "a", "properties": [{"name": "channel"}]}, {"name": "b"}])
        sp = store.spec(conn)
        for i, (t, ch) in enumerate([("a", "c1"), ("b", None), ("a", "c2"), ("a", "c1")]):
            store.insert_row(conn, sp.names, ("t", f"e{i}", ids[t], "{}", 1, f"text {i}",
                                              *store.values(sp, ids[t], {"channel": ch} if ch else {})))
        conn.row_factory = sqlite3.Row
        self.assertEqual([r["row"] for r in query.rows(conn, types=["a"], match={"channel": "c1"})], [1, 4])
        self.assertEqual([r["row"] for r in query.rows(conn, desc=True, limit=2)], [4, 3])
        self.assertEqual([r["row"] for r in query.rows(conn, types=["nope"])], [])
        self.assertEqual(query.count(conn, types=["a"]), 3)
        self.assertEqual((query.high_water(conn), query.type_ids(conn, ["b", "z"])), (4, {"b": ids["b"]}))
        self.assertEqual(query.row(conn, 2, ("type", "text", "p_channel")), {"type": "b", "text": "text 1",
                                                                              "p_channel": None})


if __name__ == "__main__":
    unittest.main()
