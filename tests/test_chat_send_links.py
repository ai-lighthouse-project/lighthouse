"""A message sent through Lighthouse linked to the user's message it was stored as (lighthouse/agents/context/sends.py): the
runtime records each send before it types it (`chat_sending`), and the call that stores the message -- the context
service's `stored` -- puts a `chat_stored` {cid, row} beside it: the oldest send of its words not linked yet and not
failed; again when Esc took it back and it was sent again."""

import json
import os
import sys
import tempfile
import unittest
import unittest.mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.context.manager import Manager  # noqa: E402
from lighthouse.agents.context.ops import Ops  # noqa: E402
from lighthouse.agents.context.policies.proactive_context_manager import ProactiveContextManager  # noqa: E402
from lighthouse.agents.context.store import connection, paths  # noqa: E402
from scripted import ScriptedLLM  # noqa: E402
import codex_items  # noqa: E402


class SendLinkTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = paths.TRACE_DIR, paths.HOME
        paths.HOME = self.tmp.name
        paths.TRACE_DIR = os.path.join(paths.HOME, "groups")
        os.makedirs(paths.TRACE_DIR)
        policy = ProactiveContextManager(codex_items.FORMAT, ScriptedLLM(), options={"min_context_tokens": 0})
        self.m = Manager(policy)
        self.m.init("g")
        self.ops = Ops(lambda group: self.m)
        self.n = 0

    def tearDown(self):
        connection.release()                            # this thread's connections to the home: its files closed
        paths.TRACE_DIR, paths.HOME = self.saved
        self.tmp.cleanup()

    def put(self, channel, events):
        return self.ops.stored("g", {"channel": channel}, events)

    def sending(self, cid, text, channel="c1"):
        self.n += 1
        self.put(channel, [{"type": "chat_sending", "id": f"s{self.n}", "payload": {"cid": cid, "text": text, "at": 1.0}}])

    def failed(self, cid, channel="c1"):
        self.n += 1
        self.put(channel, [{"type": "chat_sending", "id": f"s{self.n}", "payload": {"cid": cid, "failed": True}}])

    def said(self, text, channel="c1", event_id=None):
        """A user's message stored, as a call stores it: its row (None: stored already), and the rows stored again."""
        self.n += 1
        got = self.put(channel, [{"type": "user_message", "id": event_id or f"u{self.n}", "payload": {"text": text},
                                  "text": text, "properties": {"words": text}}])
        return got["rows"][0], got["kept"]

    def links(self):
        conn = connection.connection("g")
        return [json.loads(p) for p, in conn.execute(
            "SELECT e.payload_json FROM events e JOIN event_types t USING (event_type_id) "
            "WHERE t.name = 'chat_stored' ORDER BY e.row_id")]

    def test_each_message_linked_to_its_send_in_the_order_sent(self):
        self.sending("a", "yes")
        self.sending("b", "yes")
        first, _ = self.said("yes")
        second, _ = self.said("  yes ")                      # (its words as said compares them)
        self.assertEqual(self.links(), [{"cid": "a", "row": first}, {"cid": "b", "row": second}])

    def test_a_send_that_failed_is_never_linked(self):
        self.sending("a", "hi")
        self.failed("a")
        self.sending("b", "hi")
        row, _ = self.said("hi")
        self.assertEqual(self.links(), [{"cid": "b", "row": row}])

    def test_none_where_no_send_names_it(self):
        self.sending("a", "hello", channel="c2")             # another agent's send
        self.said("hello")                                   # typed into the terminal
        self.said("something else")
        self.assertEqual(self.links(), [])

    def test_sent_again_after_esc_linked_to_the_new_send(self):
        self.sending("a", "do it")
        row, _ = self.said("do it", event_id="u-esc")
        self.m.withdraw("g", {"channel": "c1"}, [row])        # Esc took it back
        self.sending("b", "do it")                           # sent again: the harness stores the same message again
        again, kept = self.said("do it", event_id="u-esc")
        self.assertEqual((again, kept), (None, [row]))
        self.assertEqual(self.links(), [{"cid": "a", "row": row}, {"cid": "b", "row": row}])

    def test_a_call_with_no_user_message_reads_nothing_of_sends(self):
        self.sending("a", "yes")
        with unittest.mock.patch("lighthouse.agents.context.sends.links") as looked:
            self.put("c1", [{"type": "agent_message", "id": "m1", "payload": {"text": "ok"}, "text": "ok"}])
        looked.assert_not_called()


if __name__ == "__main__":
    unittest.main()
