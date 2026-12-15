"""What Chat says was not sent, said again after the agent service starts anew (the runner's `stored_unsent` and
`recall`, the registry's `listed`): rebuilt from the session's own records, paired by cid, each with its own reason,
time, order and sender; left unsaid after the user's next message, as while it runs; and nothing but said -- no
message is queued, typed or recorded from it."""

import os
import sys
import unittest
import unittest.mock
from types import SimpleNamespace

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(TESTS))
sys.path.insert(0, TESTS)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from galaxia.agents.execution.runtime import actions, runner  # noqa: E402
from galaxia.agents.model.agent import SentMessage, UnsentMessage  # noqa: E402

PEER = {"kind": "agent", "id": "other"}


def sending(cid, text, at, sender=None):
    return ("chat_sending", {"cid": cid, "text": text, "at": at, **({"sender": sender} if sender else {})})


def failed(cid, why=None):
    return ("chat_sending", {"cid": cid, "failed": True, **({"why": why} if why else {})})


class StoredUnsentTest(unittest.TestCase):
    def read(self, facts):
        conn = unittest.mock.MagicMock()
        with unittest.mock.patch.object(runner.store, "group_db", return_value=conn), \
                unittest.mock.patch("galaxia.agents.knowledge.agents.agent_records.facts_of", return_value=facts) as asked:
            got = runner.stored_unsent("g", "s1")
        self.assertEqual(asked.call_args.args[1], "s1")                     # the session's own records alone
        conn.close.assert_called_once()
        return [(u.cid, u.text, u.at, u.why, u.sender) for u in got]

    def test_a_failed_send_is_said_with_its_own_words_time_and_reason(self):
        self.assertEqual(self.read([sending("c1", " hello ", 10.0), failed("c1", "its terminal ended")]),
                         [("c1", "hello", 10.0, "not sent: its terminal ended", None)])

    def test_an_older_record_with_no_reason_says_only_that_it_was_not_sent(self):
        self.assertEqual(self.read([sending("c1", "hello", 10.0), failed("c1")]),
                         [("c1", "hello", 10.0, "not sent", None)])

    def test_the_same_words_under_two_cids_are_two_and_only_the_failed_one_is_said(self):
        facts = [sending("c1", "again", 10.0), failed("c1", "one"),
                 sending("c2", "again", 11.0, PEER), ("chat_sent", {"cid": "c2", "text": "again"}),
                 sending("c3", "again", 12.0, PEER), failed("c3", "three"),
                 failed("c3", "said twice")]                                # (a record repeated: said once)
        self.assertEqual(self.read(facts), [("c1", "again", 10.0, "not sent: one", None),
                                            ("c3", "again", 12.0, "not sent: three", PEER)])

    def test_the_user_s_next_message_leaves_the_ones_before_it_unsaid(self):
        facts = [sending("c1", "one", 10.0), failed("c1", "x"),
                 sending("c2", "from a peer", 11.0, PEER), failed("c2", "y"),   # another's: dismisses nothing
                 sending("c3", "two", 12.0), ("chat_sent", {"cid": "c3"})]
        self.assertEqual(self.read(facts[:4]), [("c1", "one", 10.0, "not sent: x", None),
                                                ("c2", "from a peer", 11.0, "not sent: y", PEER)])
        self.assertEqual(self.read(facts), [])
        self.assertEqual(self.read(facts + [sending("c4", "three", 13.0), failed("c4", "z")]),
                         [("c4", "three", 13.0, "not sent: z", None)])      # and one that then fails itself is said

    def test_one_later_sent_or_stored_or_with_nothing_to_pair_is_not_said(self):
        self.assertEqual(self.read([sending("c1", "one", 10.0), failed("c1"), ("chat_stored", {"cid": "c1"})]), [])
        self.assertEqual(self.read([failed("c9", "no send of it read")]), [])
        self.assertEqual(self.read([sending("c1", "one", 10.0)]), [])       # being sent, not failed: not this list's

    def test_the_newest_few_and_unreadable_records_say_nothing(self):
        many = []
        for n in range(runner.UNSENT_KEPT + 4):
            many += [sending(f"c{n}", f"m{n}", float(n), PEER), failed(f"c{n}")]
        got = self.read(many)
        self.assertEqual(len(got), runner.UNSENT_KEPT)
        self.assertEqual(got[-1][0], f"c{runner.UNSENT_KEPT + 3}")
        import sqlite3
        with unittest.mock.patch.object(runner.store, "group_db", side_effect=sqlite3.OperationalError("locked")):
            self.assertEqual(runner.stored_unsent("g", "s1"), [])
        self.assertEqual(runner.stored_unsent(None, "s1"), [])


class RecallTest(unittest.TestCase):
    def test_said_once_before_what_it_has_none_twice_and_nothing_is_sent(self):
        stored = [UnsentMessage(cid="c1", text="one", at=1.0, why="not sent: a", sender=None),
                  UnsentMessage(cid="c2", text="two", at=2.0, why="not sent: b", sender=None),
                  UnsentMessage(cid="c3", text="three", at=3.0, why="not sent: c", sender=None)]
        me = unittest.mock.MagicMock()
        me.unsent_read = False
        me.lock = __import__("threading").RLock()
        me.unsent = [UnsentMessage(cid="c2", text="two", at=2.0, why="not sent: live", sender=None)]   # it has this one
        me.later = [SentMessage(cid="c3", text="three", at=3.0, sender=None)]      # and is still to give this one
        me.sent = []
        with unittest.mock.patch.object(runner, "stored_unsent", return_value=stored) as read, \
                unittest.mock.patch.object(actions, "record") as recorded:
            runner.Runner.recall(me)
            runner.Runner.recall(me)                                        # asked again: not read again
        read.assert_called_once()
        self.assertEqual([(u.cid, u.why) for u in me.unsent], [("c1", "not sent: a"), ("c2", "not sent: live")])
        recorded.assert_not_called()                                        # presentation alone
        self.assertEqual(me.later, [SentMessage(cid="c3", text="three", at=3.0, sender=None)])
        for called in (me._exec, me._start, me._next, me._not_given, me._given, me._changed):
            called.assert_not_called()

    def test_the_reason_is_kept_with_its_record_from_now_on(self):
        with unittest.mock.patch.object(actions, "record") as recorded:
            actions.chat_not_sent("g", "s1", "c1", "its terminal ended")
            actions.chat_not_sent("g", "s1", "c2")
        events = [call.args[2][0]["payload"] for call in recorded.call_args_list]
        self.assertEqual([(e.get("cid"), e.get("failed"), e.get("why")) for e in events],
                         [("c1", True, "its terminal ended"), ("c2", True, None)])


if __name__ == "__main__":
    unittest.main()
