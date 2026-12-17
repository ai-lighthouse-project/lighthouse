"""The log's two writers of an event given as a dict -- the log service's insert, and the agent layer's writer where the
home runs none (writes.py's `_here`) -- store its payload with its keys in the order given, as the context store does
(lighthouse/agents/context/store/events.py's `row_of`: a model reads a tool call's arguments in the order they are sent).
An event is the same event by its id, whichever order its payload was stored in."""

import json
import os
import sqlite3
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.core import home as homes  # noqa: E402
from lighthouse.core.log.writes import Writes  # noqa: E402
from test_log_core import ServiceBase  # noqa: E402

PAYLOAD = {"type": "tool_use", "id": "toolu_1", "name": "Edit",
           "input": {"file_path": "a.py", "old_string": "x = 1", "new_string": "x = 2"}}


def stored(db: str) -> list:
    conn = sqlite3.connect(db)
    try:
        return [r[0] for r in conn.execute("SELECT payload_json FROM events ORDER BY row_id")]
    finally:
        conn.close()


class ServiceTest(ServiceBase):
    def test_the_service_keeps_a_payload_s_keys_in_their_order(self):
        tid = self.declare_message()
        one = {"type_id": tid, "id": "a", "payload": PAYLOAD, "properties": {"channel": "c1"}}
        self.assertEqual(self.call("insert", db=self.db, events=[one])["rows"], [1])
        self.assertEqual(stored(self.db), [json.dumps(PAYLOAD, ensure_ascii=False)])
        before = dict(one, id="b", payload=json.loads(json.dumps(PAYLOAD, sort_keys=True)))
        self.assertEqual(self.call("insert", db=self.db, events=[before])["rows"], [2])
        self.assertEqual(self.call("insert", db=self.db, events=[dict(before, payload=PAYLOAD)])["rows"], [None])
        self.assertEqual(len(stored(self.db)), 2)                    # sent again in another order: the same event


class HereTest(unittest.TestCase):
    def test_the_writer_with_no_service_keeps_a_payload_s_keys_in_their_order(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        writes = Writes(tmp.name, service=False)
        writes.make_log()
        rows = writes.insert("g", [{"type": "tool_call", "id": "a", "payload": PAYLOAD}], {"channel": "c1"})
        self.assertEqual(len(rows), 1)
        self.assertEqual(stored(homes.log_db(tmp.name)), [json.dumps(PAYLOAD, ensure_ascii=False)])


if __name__ == "__main__":
    unittest.main()
