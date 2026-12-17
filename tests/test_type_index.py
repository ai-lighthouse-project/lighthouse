"""Step 39: the log's index of each conversation's events by type (core's schema.py, `conversation_type_index_sql`:
ifnull(p_channel, ''), event_type_id, row_id), and the agent layer's reads of one channel's events of a type that go
through it -- a program's run and its calls (programs.py), an agent's newest records and its events of one type
(agent_records.py's `newest_facts`, `rows_of`), the messages delivered to it (senders.py). Each names the index
(`INDEXED BY`, agents/log.py's `type_index`), so that one that cannot use it fails rather than reads every row unseen;
each searches it by channel and type (its plan); each answers as its read without the index does, which a log not given
it yet still has."""
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents import log as agent_log  # noqa: E402
from lighthouse.agents.knowledge.agents import agent_records  # noqa: E402
from lighthouse.agents.knowledge.history import programs, senders  # noqa: E402
from lighthouse.agents.model import event_types  # noqa: E402
from lighthouse.core.log import schema as log_schema, store as log_store  # noqa: E402

CODE = "print(lighthouse.machine.run(command='ls')['output'])"
SHA = hashlib.sha256(CODE.encode("utf-8")).hexdigest()
FACTS = [event_types.SESSION_FILE, event_types.MESSAGE_QUEUED, event_types.TASK_STARTED, event_types.TASK_ACTIVITY]
ROWS_OF = "call_failed"
TYPES = ["user_message", "tool_output", event_types.EXEC_CALL, event_types.EXEC_ENDED, event_types.DELIVERED,
         event_types.CHAT_STORED, ROWS_OF, *FACTS]
PLAN = "SEARCH e USING INDEX events_conversation_type (<expr>=? AND event_type_id=?"


class TypeIndexTest(unittest.TestCase):
    """Two agents' events among many of another's of the same types: what each read finds of one agent's."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.db = os.path.join(self.dir, "log.db")
        conn = sqlite3.connect(self.db, isolation_level=None)
        log_schema.create(conn)
        log_store.declare(conn, [{"name": t, "properties": [{"name": "channel", "identifies": True}]} for t in TYPES])
        conn.close()
        self.n = 0
        self.forget()
        self.addCleanup(self.forget)
        noise = []                            # another agent's, of every type the reads look for, many of each
        for k in range(300):
            noise += [(t, {"k": k, "code_sha256": SHA, "run": f"theirs{k}", "calls": 1, "n": 1, "cid": f"theirs{k}",
                           "row": 1, "text": "hi", "sender": {"from": "actor", "id": "x", "name": None, "text": "hi"}})
                      for t in TYPES]
        self.add("noise", *noise)
        for channel in ("a", "b"):
            self.add(channel,
                     (event_types.SESSION_FILE, {"path": f"/s/{channel}.jsonl"}),
                     (event_types.MESSAGE_QUEUED, {"text": "go"}),
                     (event_types.TASK_STARTED, {"task": "t1"}),
                     *[(event_types.TASK_ACTIVITY, {"task": "t1", "k": k}) for k in range(5)],
                     (ROWS_OF, {"call": "c1"}),
                     (event_types.DELIVERED, {"text": f"Take {channel}.py.", "cid": f"chat:{channel}",
                                              "sender": {"from": "actor", "id": "1a2b", "name": "Fix it",
                                                         "text": f"Take {channel}.py."}}),
                     ("user_message", {"text": f"Take {channel}.py."}))
            self.add(channel, (event_types.CHAT_STORED, {"cid": f"chat:{channel}", "row": self.n}),
                     (event_types.EXEC_CALL, {"run": f"r-{channel}", "n": 1, "tool": "executor_run", "ok": True}),
                     (event_types.EXEC_CALL, {"run": f"r-{channel}", "n": 2, "tool": "notes_add", "ok": True}),
                     (event_types.EXEC_ENDED, {"run": f"r-{channel}", "code_sha256": SHA, "calls": 2, "ok": True}),
                     ("tool_output", {"text": "done"}))
            self.add("noise", *noise[:40])
        self.result = {c: self.row_of(c, "tool_output") for c in ("a", "b")}

    def add(self, channel, *events, db=None):
        conn = sqlite3.connect(db or self.db)
        ids = dict(conn.execute("SELECT name, event_type_id FROM event_types"))
        for typ, payload in events:
            self.n += 1
            conn.execute("INSERT INTO events (inserted_at, event_id, event_type_id, payload_json, tokens, p_channel) "
                         "VALUES ('2026-12-08 08:00:00', ?, ?, ?, 1, ?)", (f"e{self.n}", ids[typ], json.dumps(payload),
                                                                           channel))
        conn.commit()
        self.n = conn.execute("SELECT max(row_id) FROM events").fetchone()[0] or 0
        conn.close()

    def row_of(self, channel, typ):
        conn = sqlite3.connect(self.db)
        try:
            return conn.execute("SELECT max(e.row_id) FROM events e JOIN event_types t USING (event_type_id) WHERE "
                                "t.name = ? AND e.p_channel = ?", (typ, channel)).fetchone()[0]
        finally:
            conn.close()

    @staticmethod
    def forget():
        agent_records.forget_newest()
        with senders.LOCK:
            senders.KEPT.clear()
            senders.KEPT_CHANNEL.clear()

    def reads(self, channel):
        """Each read of `channel`'s, by name: a function of a connection -> its answer."""
        def run(conn):
            got = programs.run_of(conn, channel, self.result[channel], {"code": CODE})
            return (got["run"], [c["n"] for c in got["calls"]]) if got else None
        return {
            "run": run,
            "facts": lambda conn: [(t, p.get("k"), p.get("path"))
                                   for t, p in agent_records.facts_of(conn, channel, FACTS, 4)],
            "newest": lambda conn: [(r, t) for r, t, _ in agent_records.newest_facts(conn, channel, FACTS, 6)],
            "rows_of": lambda conn: [r[agent_records.ROW_ID] for r in agent_records.rows_of(conn, channel, ROWS_OF)],
            "deliveries": lambda conn: senders.deliveries(conn, [channel]),
            "delivered_rows": lambda conn: senders.delivered_rows(conn, [channel]),
            "firings": lambda conn: senders.firings(conn, [channel]),
        }

    def answers(self, db):
        conn = sqlite3.connect(db)
        try:
            return {c: {name: read(conn) for name, read in self.reads(c).items()} for c in ("a", "b")}
        finally:
            conn.close()

    def test_each_read_of_a_channel_s_events_of_a_type_searches_the_index(self):
        conn = sqlite3.connect(self.db)
        self.addCleanup(conn.close)
        self.assertEqual(agent_log.type_index(conn), " INDEXED BY events_conversation_type")
        for again in (False, True):                 # read whole, then on from what was kept
            if again:
                self.add("a", (event_types.TASK_ACTIVITY, {"task": "t1", "k": 9}), (ROWS_OF, {"call": "c2"}),
                         (event_types.DELIVERED, {"text": "More.", "cid": "chat:more", "sender": {
                             "from": "actor", "id": "1a2b", "name": "Fix it", "text": "More."}}))
            for name, read in self.reads("a").items():
                with self.subTest(read=name, again=again):
                    seen = []
                    conn.set_trace_callback(seen.append)
                    try:
                        got = read(conn)
                    finally:
                        conn.set_trace_callback(None)
                    if name != "firings":                  # (none scheduled: what is asked is read all the same)
                        self.assertTrue(got)
                    of_events = [s for s in seen if "FROM events e" in s]      # (not its type's id, nor the newest row)
                    if name in ("delivered_rows", "firings") or (again and name == "facts"):
                        pass                                       # (what `deliveries`/`newest` just read: kept)
                    else:
                        self.assertTrue(of_events, seen)
                    for statement in of_events:
                        self.assertIn("INDEXED BY events_conversation_type", statement)
                        plan = " | ".join(r[3] for r in conn.execute("EXPLAIN QUERY PLAN " + statement))
                        self.assertIn(PLAN, plan, statement)
                        self.assertNotIn("SCAN", plan, statement)

    def test_the_same_answers_as_without_the_index_whole_and_read_on(self):
        before = os.path.join(self.dir, "before.db")       # the log as it was before step 39: no index by type
        shutil.copy(self.db, before)
        conn = sqlite3.connect(before)
        conn.execute(f"DROP INDEX {log_schema.CONVERSATION_TYPE_INDEX}")
        conn.commit()
        self.assertEqual(agent_log.type_index(conn), "")
        conn.close()
        for again in (False, True):
            if again:                               # the same rows put in both, after what was kept of each
                for db in (self.db, before):
                    n = self.n
                    self.add("a", (event_types.TASK_ACTIVITY, {"task": "t1", "k": 9}), (ROWS_OF, {"call": "c2"}),
                             (event_types.DELIVERED, {"text": "More.", "cid": "chat:more", "sender": {
                                 "from": "actor", "id": "1a2b", "name": "Fix it", "text": "More."}}), db=db)
                    self.n = n if db == self.db else self.n
            with self.subTest(again=again):
                indexed, plain = self.answers(self.db), self.answers(before)
                self.assertEqual(indexed, plain)
                self.assertEqual(indexed["a"]["run"], ("r-a", [1, 2]))
                self.assertEqual(indexed["b"]["run"], ("r-b", [1, 2]))
                self.assertEqual(list(indexed["a"]["deliveries"]), ["a"])
                self.assertEqual(len(indexed["a"]["deliveries"]["a"]), 2 if again else 1)
                self.assertEqual([k for t, k, _ in indexed["a"]["facts"]],    # (its activity apart: ACTIVITY_READ)
                                 [None, None, None, 0, 1, 2, 3, 4] + ([9] if again else []))

    def test_a_read_of_every_channel_s_still_reads_them_all(self):
        conn = sqlite3.connect(self.db)
        self.addCleanup(conn.close)
        self.assertEqual(set(senders.deliveries(conn)), {"noise", "a", "b"})
        self.assertEqual(set(senders.deliveries(conn, ["a", "b"])), {"a", "b"})


class TypeIndexOfTheLogTest(unittest.TestCase):
    def test_the_index_follows_the_identity_and_a_file_from_before_it_gets_it(self):
        """Over the identifying properties as `events_id` is, made again as they change; a file from before it gets it
        from `create` (what the log service runs on its first commit); `type_index` names it where it is over the
        channel alone."""
        conn = sqlite3.connect(":memory:", isolation_level=None)
        self.addCleanup(conn.close)
        log_schema.create(conn)

        def index():
            found = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'index' AND name = ?",
                                 (log_schema.CONVERSATION_TYPE_INDEX,)).fetchone()
            return found and found[0]
        self.assertEqual(index(), "CREATE INDEX events_conversation_type ON events (event_type_id, row_id)")
        log_store.declare(conn, [{"name": "a", "properties": [{"name": "channel", "identifies": True}]}])
        self.assertEqual(index(), "CREATE INDEX events_conversation_type ON events (ifnull(p_channel, ''), "
                                  "event_type_id, row_id)")
        self.assertEqual(agent_log.type_index(conn), " INDEXED BY events_conversation_type")
        conn.execute(f"DROP INDEX {log_schema.CONVERSATION_TYPE_INDEX}")            # a file from before it
        self.assertEqual(agent_log.type_index(conn), "")
        log_schema.create(conn)
        self.assertEqual(index(), log_schema.conversation_type_index_sql(conn))
        self.assertFalse(conn.in_transaction)                                      # (made in a transaction of its own)
        log_store.declare(conn, [{"name": "b", "properties": [{"name": "lane", "identifies": True}]}])
        self.assertEqual(index(), "CREATE INDEX events_conversation_type ON events (ifnull(p_channel, ''), "
                                  "ifnull(p_lane, ''), event_type_id, row_id)")
        self.assertEqual(agent_log.type_index(conn), "")                           # (not over the channel alone)


if __name__ == "__main__":
    unittest.main()
