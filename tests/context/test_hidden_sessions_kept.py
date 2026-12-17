"""Who a session is not shown (visibility.py's `get_hidden_sessions`), kept between reads of a store's file: each read
reads the ROLE and GROUP records stored since the last one's alone, and sees what they changed -- a file made again is
read whole."""
import unittest

import _suite_home  # noqa: F401 - the suite's home, never the user's
from lighthouse.agents.context.interface import EventType, Row
from lighthouse.agents.context.interface.event_types import GROUP, ROLE
from lighthouse.agents.context.interface.policy import TypeIds
from lighthouse.agents.context.policies.proactive_context_manager.read import visibility

ROLE_T, GROUP_T = EventType(ROLE, (), id=7), EventType(GROUP, (), id=8)
TYPES = TypeIds([ROLE_T, GROUP_T])


class Store:
    """A store's file as `get_hidden_sessions` reads it: its rows, and what each read asked for (from which row)."""

    def __init__(self, path):
        self.path, self.stored, self.asked = path, [], []

    def add(self, kind, channel, payload):
        self.stored.append(Row(len(self.stored) + 1, None, ROLE_T if kind == ROLE else GROUP_T, payload, 1,
                               {"channel": channel}))

    def high_water(self):
        return len(self.stored)

    def rows(self, after_row=0, type_ids=None, **_):
        self.asked.append(after_row)
        return [r for r in self.stored if r.row_id > after_row and (type_ids is None or r.type.id in type_ids)]


class HiddenSessionsKeptTest(unittest.TestCase):
    def setUp(self):
        visibility.ROLES_KEPT.clear()
        self.addCleanup(visibility.ROLES_KEPT.clear)
        self.v = visibility.Visibility()

    def hidden(self, store, channel="a"):
        return self.v.get_hidden_sessions(store, TYPES, channel)

    def test_a_later_read_reads_what_came_since_and_sees_it(self):
        s = Store("/tmp/one.db")
        s.add(GROUP, "a", {"group": "g"})
        s.add(GROUP, "b", {"group": "g"})
        s.add(ROLE, "b", {"private": True})
        first = self.hidden(s)
        self.assertEqual((first.own, first.private, first.is_in_shown_group("b")), ("g", {"b"}, True))
        s.add(ROLE, "b", {"private": False})                 # b public again
        s.add(GROUP, "c", {"group": "other"})
        s.add(ROLE, "a", {"private": False, "reads": ["other"]})
        again = self.hidden(s)
        self.assertEqual(s.asked, [0, 3])                    # the second read: the rows after the first's alone
        self.assertEqual(again.private, set())
        self.assertTrue(again.is_in_shown_group("c"))        # a reads `other` now
        self.assertEqual(first.private, {"b"})               # (what the first read said is as it was)

    def test_a_file_made_again_is_read_whole(self):
        s = Store("/tmp/two.db")
        for n in range(4):
            s.add(GROUP, f"x{n}", {"group": "g"})
        self.hidden(s)
        s.stored = []                                        # made again: fewer rows than read
        s.add(GROUP, "a", {"group": "h"})
        got = self.hidden(s)
        self.assertEqual(s.asked, [0, 0])
        self.assertEqual((got.own, got.groups), ("h", {"a": "h"}))

    def test_a_store_with_no_file_is_read_whole_each_time(self):
        s = Store(None)
        s.add(GROUP, "a", {"group": "g"})
        self.hidden(s)
        self.hidden(s)
        self.assertEqual(s.asked, [0, 0])


if __name__ == "__main__":
    unittest.main()
