"""The platform's own actions on a session, kept in its gatherer (lighthouse/agents/execution/runtime/actions.py): each an event put in
by the agent layer's log writer with ag's own code (lighthouse/core/log/writer.py), in the background and in the order
taken, and only while a server runs the page; and what keeps state in a gatherer (`insert`), waited for."""
import io
import json
import os
import sqlite3
import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from joined import joined  # noqa: E402
import sys
import threading
import time
import unittest
import unittest.mock
from contextlib import redirect_stderr

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lighthouse.agents.model.agent import Answered  # noqa: E402
from lighthouse.agents.execution.runtime import actions  # noqa: E402
from lighthouse.testing.apps import until  # noqa: E402
from lighthouse.testing.home import HomeBase  # noqa: E402
from lighthouse.core.home import db_path  # noqa: E402


class ActionsTest(HomeBase):
    def setUp(self):
        super().setUp()
        on = unittest.mock.patch.object(actions, "ENABLED", True)
        on.start()
        self.addCleanup(on.stop)
        self.addCleanup(actions._typed.clear)

    def stored(self, kind, group="g"):
        """[(channel, payload)] of the events of `kind` in the group's log, oldest first."""
        if not os.path.exists(db_path(group)):
            return []
        conn = joined(db_path(group))
        try:
            return [(ch, json.loads(p)) for ch, p in conn.execute(
                "SELECT e.p_channel, e.payload_json FROM events e JOIN event_types t ON t.event_type_id = e.event_type_id "
                "WHERE t.name = ? ORDER BY e.row_id", (kind,))]
        except sqlite3.OperationalError:              # (its tables not made yet)
            return []
        finally:
            conn.close()

    def test_each_action_an_event_of_its_own_put_in_its_channel(self):
        actions.record("g", "s1", [actions.new_event(actions.CHAT_SENT, text="hi")], wait=True)
        [(channel, payload)] = self.stored("chat_sent")
        self.assertEqual((channel, payload["text"]), ("s1", "hi"))
        with unittest.mock.patch.object(actions, "ENABLED", False):                # no page served: none kept
            actions.record("g", "s1", [actions.new_event(actions.CHAT_SENT, text="again")], wait=True)
        self.assertEqual(len(self.stored("chat_sent")), 1)

    def test_in_the_background_in_the_order_taken(self):
        for n in range(5):
            actions.chat_sent("g", "s1", f"m{n}")
        actions.answer_given("g", "s1", Answered(call="toolu_1", summary="Blue", expect=["x"]))
        self.assertTrue(until(lambda: len(self.stored("answer_given")) == 1))
        self.assertEqual([p["text"] for _, p in self.stored("chat_sent")], [f"m{n}" for n in range(5)])
        self.assertEqual(self.stored("answer_given")[0][1]["summary"], "Blue")

    def test_keys_typed_are_one_event_each_time_they_start_again(self):
        with unittest.mock.patch.object(actions, "record") as record:
            for at in (100.0, 100.5, 101.0, 105.0, 105.2):
                actions.terminal_input("g", "s1", at)
        self.assertEqual(len(record.call_args_list), 2)                   # at 100 and at 105: a quiet spell between

    def test_a_new_group_s_first_action_is_kept_at_once(self):
        """The home's one log (step 21): a new group's first action is kept at once -- no database of its own to wait
        for."""
        actions.record("fresh", "s1", [actions.new_event(actions.CHAT_SENT, text="first")])
        self.assertTrue(until(lambda: self.stored("chat_sent", "fresh")))
        self.assertEqual(self.stored("chat_sent", "fresh")[0][1]["text"], "first")

    def nowhere(self):
        """A home with no log yet: a folder of its own, the platform's home while it is held."""
        from lighthouse.core import home
        empty = os.path.join(self.tmp.name, "empty")
        os.makedirs(empty, exist_ok=True)
        return unittest.mock.patch.multiple(home, HOME=empty, LIGHTHOUSE=empty)

    def test_one_whose_home_went_is_tried_no_more(self):
        """Its home gone (a test's, removed; one the agent layer no longer keeps to): given up at once, so what is
        queued behind it -- the runtime's facts, written one after another -- goes on."""
        gone = os.path.join(self.tmp.name, "gone")
        os.makedirs(gone)
        said = io.StringIO()
        from lighthouse.core import home
        with unittest.mock.patch.multiple(home, HOME=gone, LIGHTHOUSE=gone), unittest.mock.patch.object(actions, "AGAIN_SECONDS", 0.05), \
                redirect_stderr(said):
            started = time.time()
            threading.Timer(0.2, lambda: os.rmdir(gone)).start()
            actions.record("g", "s1", [actions.new_event(actions.CHAT_SENT, text="lost")], wait=True)
        self.assertLess(time.time() - started, actions.NEW_GROUP_SECONDS / 2)
        self.assertIn("chat_sent not kept for s1: no database for gatherer g", said.getvalue())

    def test_what_is_never_kept_is_a_line_in_the_log(self):
        said = io.StringIO()
        with self.nowhere(), unittest.mock.patch.object(actions, "NEW_GROUP_SECONDS", 0), redirect_stderr(said):
            actions.record("nowhere", "s1", [actions.new_event(actions.CHAT_SENT, text="lost")], wait=True)
        self.assertIn("chat_sent not kept for s1: no database for gatherer nowhere", said.getvalue())

    def test_what_keeps_state_is_waited_for_and_refused_in_ag_s_words(self):
        rows = actions.insert("g", [{"type": "chat_sent", "id": "e1", "payload": {"at": 1.0, "text": "kept"},
                                     "properties": {"channel": "s2"}}])
        self.assertEqual((len(rows), self.stored("chat_sent")), (1, [("s2", {"at": 1.0, "text": "kept"})]))
        self.assertEqual(actions.insert("g", [{"type": "chat_sent", "id": "e1", "payload": {},
                                               "properties": {"channel": "s2"}}]), [None])   # stored already
        with self.nowhere(), self.assertRaisesRegex(RuntimeError, "no database for gatherer nowhere"):
            actions.insert("nowhere", [{"type": "x", "payload": {}}])
        with self.assertRaisesRegex(RuntimeError, "not an event"):
            actions.insert("g", [{"type": "", "payload": {}}])


if __name__ == "__main__":
    unittest.main()
