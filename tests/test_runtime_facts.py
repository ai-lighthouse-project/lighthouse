"""The runtime's facts (lighthouse/agents/execution/runtime/facts.py): what it did to a session, kept as events of its channel in the
order it happened -- made, each change of its state, discarded, and what a process from before left running."""

import os
import sys
import unittest
import unittest.mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents import log as agent_log
from lighthouse.agents.execution.runtime import actions, facts, sessions  # noqa: E402
from lighthouse.agents.model.agent import Agent  # noqa: E402
from test_platform_sessions import SessionsBase  # noqa: E402


class RecordsTest(unittest.TestCase):
    def test_the_runtimes_events_are_records_not_conversation(self):
        """What the runtime keeps of what it did is no conversation of the agent's: an agent with only these has none
        (log.py's RECORDS: `has_conversation`, what a discard checks)."""
        self.assertLessEqual(set(facts.FACTS) | set(actions.ACTIONS), set(agent_log.RECORDS))


class FactsTest(SessionsBase):
    def setUp(self):
        super().setUp()
        self.kept = []
        recording = unittest.mock.patch.object(actions, "record", side_effect=self.record)
        recording.start()
        self.addCleanup(recording.stop)
        enabled = unittest.mock.patch.object(actions, "ENABLED", True)
        enabled.start()
        self.addCleanup(enabled.stop)

    def record(self, gatherer, channel, events, wait=False):
        self.kept.extend((gatherer, channel, e["type"], e["payload"]) for e in events)

    def facts_of(self, channel):
        self.assertTrue(facts.flushed())
        return [(kind, payload) for _, c, kind, payload in self.kept if c == channel and kind in facts.FACTS]

    def test_made_then_each_state_then_discarded_in_order(self):
        made = self.s.create("g", self.work, harness="claude")
        sid = made.id
        self.s.set_fields(sid, status="failed", last_error="could not run ag")
        self.s.set_fields(sid, harness_id="h-1")                       # no state field: no fact
        self.s.discard(sid)
        got = self.facts_of(sid)
        self.assertEqual([k for k, _ in got], [facts.SESSION_MADE, facts.SESSION_STATE, facts.SESSION_DISCARDED])
        self.assertEqual({k: got[0][1][k] for k in ("harness", "cwd", "adopted")}, {"harness": "claude",
                                                                                  "cwd": self.work, "adopted": False})
        self.assertEqual({k: got[1][1][k] for k in facts.STATE_FIELDS},
                         {"status": "failed", "turns": 0, "last_error": "could not run ag", "kept": 0, "ended": 0})
        seqs = [p["seq"] for _, p in got]
        self.assertEqual(seqs, sorted(seqs))

    def test_none_kept_where_actions_are_not(self):
        with unittest.mock.patch.object(actions, "ENABLED", False):
            sid = self.s.create("g", self.work, harness="claude").id
            self.s.set_fields(sid, status="failed")
        self.assertEqual(self.facts_of(sid), [])

    def test_what_a_process_from_before_left_running_is_kept_once_facts_are(self):
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.set_fields(sid, status="terminal")
        self.s.close()
        with unittest.mock.patch.object(actions, "ENABLED", False):
            self.s = sessions.Sessions()                         # a new process: what ran is stopped and kept
        self.kept.clear()
        self.s.record_stopped_at_start()
        got = self.facts_of(sid)
        self.assertEqual([(k, p["status"], bool(p["kept"])) for k, p in got], [(facts.SESSION_STATE, "stopped", True)])
        self.s.record_stopped_at_start()                         # once
        self.assertEqual(len(self.facts_of(sid)), 1)


    def test_every_session_from_before_given_its_facts_once(self):
        first = self.s.create("g", self.work, harness="claude").id
        other = self.s.create("h", self.work, harness="claude").id
        self.s.set_fields(first, status="stopped", turns=3, ended=12.0)
        inserted = []
        with unittest.mock.patch.object(actions, "insert", side_effect=lambda group, events: inserted.append(
                (group, events))):
            rows = [r.agent for r in sessions.Sessions.list(self.s)]
            self.assertEqual(facts.keep_all_once(rows), 2)
            self.assertEqual(facts.keep_all_once(rows), 0)               # once for a home
        self.assertEqual(sorted(group for group, _ in inserted), ["g", "h"])  # one call a group
        events = dict(inserted)["g"]
        self.assertEqual([(e["type"], e["properties"]["channel"]) for e in events],
                         [(facts.SESSION_MADE, first), (facts.SESSION_STATE, first)])
        self.assertEqual({k: events[1]["payload"][k] for k in ("status", "turns", "ended")},
                         {"status": "stopped", "turns": 3, "ended": 12.0})
        self.assertIn(other, [e["properties"]["channel"] for e in dict(inserted)["h"]])


if __name__ == "__main__":
    unittest.main()
