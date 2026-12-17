"""The writable history's copy of the other channels' built-in policy state (context/store/owner_incoming.py's
`policy`):
only what changed on the replica is written again, and what ends up here is what writing it all again would make."""

import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from unittest import mock

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(TESTS))
sys.path.insert(0, TESTS)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.context.interface import policy_schema  # noqa: E402
from lighthouse.agents.context.store import owner, owner_incoming, owner_scope  # noqa: E402

TABLES = ("tasks", "_builds", "_boundaries", "cleaned_messages")


class PolicySyncTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="gx-polsync-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.replica_path = os.path.join(self.tmp, "replica.db")
        with closing(sqlite3.connect(self.replica_path)) as r:
            policy_schema.create(r)
            r.execute("CREATE TABLE _db_copy_table_positions (tbl TEXT PRIMARY KEY, seq INTEGER)")
            r.executemany("INSERT INTO _db_copy_table_positions VALUES (?,1)", [(t,) for t in TABLES])
            for b, ch in ((101, "a"), (102, "b"), (103, "mine")):
                r.execute("INSERT INTO _builds (build_id, channel_key, status, started_at, through_row, open_from_row) "
                          "VALUES (?,?,'ready',1.0,10,12)", (b, ch))
            for ch, i in (("a", 0), ("a", 1), ("b", 0), ("mine", 0)):
                r.execute("INSERT INTO tasks (channel_key, task_index, name, first_row, last_row) VALUES (?,?,?,5,10)",
                          (ch, i, f"{ch}{i}"))
            r.execute("INSERT INTO _boundaries (row_id, channel_key, asked_at) VALUES (7,'a',1.0)")
            r.execute("INSERT INTO cleaned_messages (row_id, text, build_id) VALUES (8,'clean',101)")
            r.commit()
        self.local = sqlite3.connect(":memory:")
        self.local.isolation_level = None
        self.local.execute(f"ATTACH DATABASE '{os.path.join(self.tmp, 'log.db')}' AS log")
        self.local.execute("CREATE TABLE log._owner_events (local INTEGER PRIMARY KEY, seq INTEGER, server INTEGER)")
        self.local.execute("CREATE TABLE _owner_channels (channel TEXT PRIMARY KEY)")
        self.local.execute("INSERT INTO _owner_channels VALUES ('mine')")
        self.local.execute("CREATE TABLE _owner_foreign_builds (server INTEGER PRIMARY KEY, local INTEGER UNIQUE)")
        self.local.execute("CREATE TABLE _owner_policy_cursor (at TEXT)")
        self.local.execute("CREATE TABLE _owner_seed (kind TEXT PRIMARY KEY, high INTEGER)")
        self.local.execute("INSERT INTO _owner_seed VALUES ('build', 1000)")
        policy_schema.create(self.local)
        self.local.execute("INSERT INTO tasks (channel_key, task_index, name, first_row, last_row) "
                           "VALUES ('mine',0,'my own',5,10)")
        self.writes = 0
        for p in (mock.patch.object(owner_incoming.homes, "context_db", lambda home: self.replica_path),
                  mock.patch.object(owner_scope, "check_import", lambda local, replica: None),
                  mock.patch.object(owner_scope, "identity", lambda path: (1, 1))):
            p.start()
            self.addCleanup(p.stop)

    def bump(self, sql=None, args=()):
        """A change on the replica (its tables' copy position moved on, as the copy service moves it)."""
        with closing(sqlite3.connect(self.replica_path)) as r:
            if sql:
                r.execute(sql, args)
            r.execute("UPDATE _db_copy_table_positions SET seq = seq + 1")
            r.commit()

    def sync(self):
        """One pass, counting the rows it writes."""
        before = self.local.total_changes
        owner_incoming.policy(self.tmp, self.local, seed=10**9)
        return self.local.total_changes - before

    def state(self):
        return {t: sorted(tuple(r) for r in self.local.execute(f"SELECT * FROM {t}")) for t in TABLES}

    def rewritten(self):
        """What writing every row again makes (the pass of before): this test's own copy, made from nothing."""
        fresh = PolicySyncTest(self._testMethodName)
        fresh.setUp()
        fresh.replica_path = self.replica_path
        with mock.patch.object(owner_incoming.homes, "context_db", lambda home: self.replica_path):
            fresh.sync()
        got = fresh.state()
        fresh.doCleanups()
        return got

    def test_a_pass_writes_only_what_changed_and_ends_as_a_whole_rewrite_would(self):
        first = self.sync()
        self.assertGreater(first, 0)
        self.assertEqual(self.state()["tasks"].count(("mine", 0, "my own", None, 5, 10, None, None)), 1)  # (its own)
        whole = self.state()
        self.bump()                                                     # nothing of these tables changed
        self.assertLessEqual(self.sync(), 3)                            # (the cursor's own rows, no table's)
        self.assertEqual(self.state(), whole)
        self.bump("UPDATE tasks SET name='a1 renamed' WHERE channel_key='a' AND task_index=1")
        self.assertLessEqual(self.sync(), 6)                            # one task written again
        self.assertIn(("a", 1, "a1 renamed", None, 5, 10, None, None), self.state()["tasks"])
        self.bump("DELETE FROM tasks WHERE channel_key='b'")            # another channel's task gone there
        self.sync()
        self.assertNotIn("b", {r[0] for r in self.state()["tasks"]})
        self.assertIn(("mine", 0, "my own", None, 5, 10, None, None), self.state()["tasks"])     # its own kept
        self.local.execute("DELETE FROM _boundaries WHERE row_id=7")    # gone here: written again
        self.bump()
        self.sync()
        self.assertIn(7, {r[0] for r in self.state()["_boundaries"]})
        self.assertEqual(self.state(), self.rewritten())

    def test_builds_boundaries_and_cleaned_messages_gone_there_go_here_and_this_client_s_own_stay(self):
        self.sync()
        self.local.execute("INSERT INTO _builds (build_id, channel_key, status, started_at) "
                           "VALUES (5,'mine','ready',1)")
        self.local.execute("INSERT INTO _boundaries (row_id, channel_key, asked_at) VALUES (99,'mine',1.0)")
        self.bump("DELETE FROM cleaned_messages WHERE row_id=8")
        self.bump("DELETE FROM _boundaries WHERE row_id=7")
        self.bump("DELETE FROM _builds WHERE build_id=102")         # (channel b's build discarded there)
        self.sync()
        got = self.state()
        self.assertEqual(got["cleaned_messages"], [])
        self.assertEqual([r[0] for r in got["_boundaries"]], [99])  # (its own kept)
        self.assertEqual(sorted(r[1] for r in got["_builds"]), ["a", "mine"])
        self.assertIsNone(self.local.execute("SELECT 1 FROM _owner_foreign_builds WHERE server=102").fetchone())
        self.local.execute("DELETE FROM _builds WHERE build_id=5")
        self.local.execute("DELETE FROM _boundaries WHERE row_id=99")
        self.assertEqual(self.state(), self.rewritten())


if __name__ == "__main__":
    unittest.main()
