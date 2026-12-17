"""The other channels' requests a channel is shown (toolkit/history.py's `other_requests`), kept between reads of a
store's file: each read reads the user messages stored since the last one's alone and returns what a whole read would
-- read whole again for a file made again, or once the events withdrawn have changed."""
import unittest

import _suite_home  # noqa: F401 - the suite's home, never the user's
from lighthouse.agents.context.interface import EventType, Row
from lighthouse.agents.context.interface.event_types import AGENT_MESSAGE, USER_MESSAGE
from lighthouse.agents.context.interface.policy import TypeIds
from lighthouse.agents.context.policies.toolkit import history
from lighthouse.agents.context.policies.toolkit.type_groups import TypeGroups

USER_T, AGENT_T = EventType(USER_MESSAGE, (), id=1), EventType(AGENT_MESSAGE, (), id=2)
TYPES = TypeIds([USER_T, AGENT_T])


class Tok:
    def count(self, text):
        return len(text or "")


class Store:
    """A store's file as `other_requests` reads it: its rows, those withdrawn, and what each read asked for."""

    def __init__(self, path):
        self.path, self.stored, self.withdrawn, self.asked = path, [], set(), []

    def add(self, channel, text, kind=USER_T):
        self.stored.append(Row(self.high_water() + 1, None, kind, {"text": text}, 1,
                               {"channel": channel} if channel else {}, text))

    def high_water(self):
        return max((r.row_id for r in self.stored), default=0)

    def withdrawals(self):
        return len(self.withdrawn), max(self.withdrawn, default=0)

    def held(self, type_ids, upto):
        got = [r.row_id for r in self.stored if r.type.id in type_ids and r.row_id <= upto]
        return len(got), sum(got)

    def add_at(self, row_id, channel, text):
        """A row stored late with an id below rows already there (a copy's history: the server's row by its id)."""
        self.stored.append(Row(row_id, None, USER_T, {"text": text}, 1, {"channel": channel}, text))
        self.stored.sort(key=lambda r: r.row_id)

    def rows(self, after_row=0, type_ids=None, differ=None, **_):
        self.asked.append(after_row)
        out = [r for r in self.stored if r.row_id > after_row and r.row_id not in self.withdrawn
               and (type_ids is None or r.type.id in type_ids)]
        for name, value in (differ or {}).items():            # (the store's rule: set, and not `value`)
            out = [r for r in out if r.properties.get(name) is not None and r.properties.get(name) != value]
        return out


class OtherRequestsKeptTest(unittest.TestCase):
    def setUp(self):
        history.REQUESTS_KEPT.clear()
        self.addCleanup(history.REQUESTS_KEPT.clear)

    def got(self, store, channel="a", after_row=0, keep=None):
        found = history.other_requests(store, TYPES, TypeGroups(), Tok(), channel, after_row, keep=keep)
        return [(c, e.row_id) for c, e in found]

    def test_a_later_read_reads_what_came_since_and_returns_what_a_whole_read_would(self):
        s = Store("/tmp/one.db")
        s.add("a", "mine")
        s.add("b", "theirs")
        s.add("b", "an answer", AGENT_T)
        s.add(None, "no channel")
        s.add("c", "another")
        self.assertEqual(self.got(s), [("b", 2), ("c", 5)])
        s.add("b", "later")
        s.add("a", "mine again")
        self.assertEqual(self.got(s), [("b", 2), ("c", 5), ("b", 6)])
        self.assertEqual(s.asked, [0, 5])                    # the second read: the rows after the first's alone
        self.assertEqual(self.got(s, "b"), [("a", 1), ("c", 5), ("a", 7)])   # another channel's: the same rows kept
        self.assertEqual(self.got(s, after_row=5), [("b", 6)])
        self.assertEqual(self.got(s, keep=lambda r: r.row_id != 5), [("b", 2), ("b", 6)])

    def test_a_withdrawal_or_a_file_made_again_is_read_whole(self):
        s = Store("/tmp/two.db")
        s.add("b", "one")
        s.add("b", "two")
        self.assertEqual(self.got(s), [("b", 1), ("b", 2)])
        s.withdrawn.add(1)                                   # taken back: not shown any more
        self.assertEqual(self.got(s), [("b", 2)])
        self.assertEqual(s.asked[-1], 0)
        s.withdrawn.clear()                                  # sent again
        self.assertEqual(self.got(s), [("b", 1), ("b", 2)])
        made_again = Store("/tmp/two.db")                    # the file made again: fewer rows than read
        made_again.add("c", "new")
        self.assertEqual(self.got(made_again), [("c", 1)])

    def test_a_row_stored_late_below_those_read_is_seen(self):
        s = Store("/tmp/four.db")
        s.add("b", "one")
        s.add("b", "three")
        s.stored[1] = Row(3, None, USER_T, {"text": "three"}, 1, {"channel": "b"}, "three")    # (ids 1 and 3)
        self.assertEqual(self.got(s), [("b", 1), ("b", 3)])
        s.add_at(2, "c", "two, from the server")             # in below the newest read
        self.assertEqual(self.got(s), [("b", 1), ("c", 2), ("b", 3)])
        self.assertEqual(s.asked[-1], 0)                     # (read whole)
        s.add("b", "four")
        self.assertEqual(self.got(s), [("b", 1), ("c", 2), ("b", 3), ("b", 4)])
        self.assertEqual(s.asked[-1], 3)                     # (then again those since alone)

    def test_a_store_that_says_nothing_of_withdrawals_or_what_it_holds_is_read_whole_each_time(self):
        for said in ("withdrawals", "held"):
            with self.subTest(said):
                history.REQUESTS_KEPT.clear()
                s = Store(f"/tmp/three-{said}.db")
                setattr(s, said, lambda *a: None)
                s.add("b", "one")
                self.got(s)
                self.got(s)
                self.assertEqual(s.asked, [0, 0])


if __name__ == "__main__":
    unittest.main()
