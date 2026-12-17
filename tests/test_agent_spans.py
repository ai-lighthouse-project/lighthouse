"""An agent's own read keeps how many events its conversation has and when the first and last were stored
(home_reads.py's `spans`, which agent_now's polls read them by), and never serves them stale: each read is what a full
count finds, after a new row, an older row taken out (pruned), a row come in below the newest (synced late), the
newest taken out and its id given again, and a database file put in place anew."""
import os
import shutil
import sqlite3
import tempfile
import unittest

import _suite_home  # noqa: F401
from lighthouse.agents import log as agent_log
from lighthouse.agents.knowledge.agents import home_reads

CH = "agent-1"


class Spans(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.path = os.path.join(self.folder, "log.db")
        self.conn = self.open(self.path)
        self.conn.executescript("""
            CREATE TABLE event_types (event_type_id INTEGER PRIMARY KEY, name TEXT);
            CREATE TABLE events (row_id INTEGER PRIMARY KEY, event_id TEXT, p_channel TEXT, event_type_id INTEGER,
                                 inserted_at TEXT);
            CREATE INDEX events_conversation_type ON events (ifnull(p_channel, ''), event_type_id, row_id);
            INSERT INTO event_types VALUES (1, 'user_message'), (2, 'agent_message'), (3, 'group');
        """)
        for n, (kind, at) in enumerate([(1, "T05"), (2, "T07"), (3, "T01"), (1, "T09")], start=1):
            self.add(n, kind, at)

    def open(self, path):
        conn = sqlite3.connect(path, isolation_level=None)
        self.addCleanup(conn.close)
        return conn

    def add(self, row, kind, at, channel=CH):
        self.conn.execute("INSERT INTO events VALUES (?, ?, ?, ?, ?)", (row, f"e{row}", channel, kind, at))

    def full(self, conn=None):
        """What a full count finds (agents_of's read for the whole home)."""
        got = (conn or self.conn).execute(
            f"SELECT count(*), min(inserted_at), max(inserted_at) FROM events e WHERE p_channel = ? AND "
            f"{agent_log.NOT_RECORD}", (CH,)).fetchone()
        return tuple(got) if got[0] else None

    def assertAsFull(self, conn=None):
        self.assertEqual(home_reads.spans(conn or self.conn, {CH}).get(CH), self.full(conn))

    def test_each_read_is_what_a_full_count_finds(self):
        self.assertAsFull()                                   # (a record, `group`, not counted)
        self.assertEqual(home_reads.spans(self.conn, {CH})[CH], (3, "T05", "T09"))
        self.add(5, 2, "T11")                                 # a new row
        self.assertAsFull()
        self.assertEqual(home_reads.spans(self.conn, {CH})[CH], (4, "T05", "T11"))
        self.conn.execute("DELETE FROM events WHERE row_id = 1")   # an older row taken out: the first time moves
        self.assertAsFull()
        self.assertEqual(home_reads.spans(self.conn, {CH})[CH], (3, "T07", "T11"))
        self.add(2_000, 1, "T12")
        self.assertAsFull()
        self.add(1_000, 1, "T02")                             # one come in below the newest, stored earlier (late)
        self.assertAsFull()
        self.assertEqual(home_reads.spans(self.conn, {CH})[CH], (5, "T02", "T12"))
        self.conn.execute("UPDATE events SET event_id = 'x' WHERE row_id = 5")   # (what is updated: not its time)
        self.assertAsFull()
        self.conn.execute("DELETE FROM events WHERE p_channel = ?", (CH,))
        self.assertEqual(home_reads.spans(self.conn, {CH}), {})

    def test_the_newest_taken_out_and_its_id_given_again_is_seen(self):
        """SQLite gives the newest row's id again once that row is gone (never an older one's): as many rows, the same
        ids, another time."""
        home_reads.spans(self.conn, {CH})
        self.conn.execute("DELETE FROM events WHERE row_id = 4")            # the newest: (4, T09)
        self.conn.execute("INSERT INTO events (event_id, p_channel, event_type_id, inserted_at) VALUES ('e4b', ?, 1, "
                          "'T20')", (CH,))
        self.assertEqual(self.conn.execute("SELECT max(row_id) FROM events").fetchone()[0], 4)   # (its id again)
        self.assertAsFull()
        self.assertEqual(home_reads.spans(self.conn, {CH})[CH][2], "T20")

    def test_a_database_file_put_in_place_anew_keeps_nothing_of_the_one_before(self):
        home_reads.spans(self.conn, {CH})
        other = os.path.join(self.folder, "fresh.db")
        shutil.copyfile(self.path, other)
        fresh = self.open(other)
        fresh.execute("DELETE FROM events WHERE row_id = 4")
        fresh.execute("INSERT INTO events VALUES (4, 'e4', ?, 1, 'T03')", (CH,))   # the same rows' ids, another time
        self.conn.close()
        os.replace(other, self.path)
        again = self.open(self.path)
        self.assertAsFull(again)
        self.assertEqual(home_reads.spans(again, {CH})[CH][2], "T07")


if __name__ == "__main__":
    unittest.main()
