"""A long session's channel as the agent layer reads it on (what the home's records of an agent are made of): what it keeps of
its newest facts (`_newest`) and reads on by rows -- its newest event of the conversation, each of its events of a
type, and so `replies`, `withdrawn_reads`, `taken_back` and `sent_again` -- makes what a read from the start makes as
the session grows; and a channel's newest event of the conversation, first read. (Chat's view of a long session, kept
and read fresh: tests/test_chat_backend.py.)"""
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
import unittest.mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "probe"))
import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
import chat_replay  # noqa: E402

from lighthouse.agents.knowledge.agents import agent_records
from lighthouse.agents import log as agent_log  # noqa: E402


def setUpModule():
    unittest.enterModuleContext(chat_replay.own_home())


def same(a, b) -> bool:
    return json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)


class LongSession(unittest.TestCase):
    """A made-up session of ~150 turns (tests/probe/long_session.py), stored a part at a time."""

    @classmethod
    def setUpClass(cls):
        import long_session
        from lighthouse.agents.context import building as ag_home
        from lighthouse.agents.context.store import paths
        from lighthouse.agents.service import where
        cls.tmp = tempfile.mkdtemp(prefix="chat-long-")
        home = os.path.join(cls.tmp, "made")
        was = paths.HOME, paths.TRACE_DIR, where.home()
        try:                                               # (made by ag's code, pointed at it while it is made)
            cls.made = long_session.build(home, events=9000, per_turn=60, seed=3, say=lambda *_: None)
        finally:
            paths.HOME, paths.TRACE_DIR = was[:2]
            ag_home._HOMES.clear()
            where.point_at(was[2])
        cls.whole = sqlite3.connect(os.path.join(home, "log.db"))      # ag's, in the Lighthouse home
        cls.top = cls.whole.execute("SELECT max(row_id) FROM events").fetchone()[0]

    @classmethod
    def tearDownClass(cls):
        cls.whole.close()
        shutil.rmtree(cls.tmp, True)

    def setUp(self):
        self.path = os.path.join(self.tmp, f"{self.id().split('.')[-1]}.db")
        self.whole.execute("VACUUM INTO ?", (self.path,))
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("CREATE TEMP TABLE later AS SELECT * FROM events WHERE row_id > ?", (self.top // 3,))
        self.conn.execute("DELETE FROM events WHERE row_id > ?", (self.top // 3,))
        self.conn.commit()
        self.channel, self.cwd = self.made["channel"], self.made["cwd"]
        self.key = (next(r[2] for r in self.conn.execute("PRAGMA database_list") if r[1] == "main"), self.channel,
                    self.cwd)                          # (what is kept is by the database's file as SQLite names it)

    def tearDown(self):
        self.conn.close()
        agent_records.forget_newest()

    def grow(self, to: int) -> None:
        """The session's rows up to row `to` stored, in order, as ag stores them."""
        self.conn.execute("INSERT INTO events SELECT * FROM later WHERE row_id <= ? AND row_id > "
                          "(SELECT max(row_id) FROM events) ORDER BY row_id", (to,))
        self.conn.commit()

    def test_a_channel_s_newest_facts_kept_are_those_read_again(self):
        types = ["model_call", "user_message", "file_touched"]
        for k in range(1, 6):
            self.grow(self.top // 3 + k * (self.top - self.top // 3) // 5)
            for n in (1, 7, 500):
                kept = agent_records.newest_facts(self.conn, self.channel, types, n)
                for by_type in (False, True):                  # read first by the channel's index, and by the types'
                    agent_records.forget_newest(self.key[0])
                    with unittest.mock.patch.object(agent_records, 'NEWEST_BY_TYPE', 0 if by_type else agent_records.NEWEST_BY_TYPE):
                        self.assertEqual([tuple(r) for r in kept],
                                         [tuple(r) for r in agent_records.newest_facts(self.conn, self.channel, types, n)])
            agent_records.newest_facts(self.conn, self.channel, types, 7)
        self.assertEqual(agent_records.harness_in(self.conn, self.channel), "claude")


    def test_what_data_reads_on_is_what_a_read_from_the_start_finds_as_it_grows(self):
        """What the agent layer keeps of a channel and reads on by rows -- its newest event of the conversation (`replies`),
        each of its events of a type (`_rows_of`: its failed calls, its user's messages) -- and so `replies`,
        `withdrawn_reads`, `taken_back` and `sent_again`."""
        tables = agent_log.tables(self.conn)
        first = self.conn.execute("SELECT min(row_id) FROM events WHERE p_channel = ? AND p_kind = 'user'",
                                  (self.channel,)).fetchone()[0]

        def reads():
            rec = agent_records.record_of(self.conn, self.channel)
            return [agent_records.replies(self.conn, self.channel), agent_records.withdrawn_reads(self.conn, self.channel, tables, []),
                    agent_records.taken_back(self.conn, self.channel, tables, rec, 1e10),
                    agent_records.sent_again(self.conn, self.channel, first or 0, "anything"),
                    agent_records.rows_of(self.conn, self.channel, "user_message"), agent_records.conversation_since(self.conn, self.channel)[0]]
        for k in range(1, 8):
            self.grow(self.top // 3 + k * (self.top - self.top // 3) // 7)
            self.conn.execute("INSERT INTO events (inserted_at, event_type_id, payload_json, tokens, p_channel, p_answer_id) "
                              "SELECT '2026-10-24 08:00:00', event_type_id, ?, 1, ?, ? FROM event_types "
                              "WHERE name = 'reply_part'", (json.dumps({"type": "text", "text": f"part {k}"}), self.channel,
                                                           f"answer-{k}"))
            self.conn.commit()                                 # (an answer as it comes, after the conversation's newest)
            kept = reads()
            for by_type in (False, True):                      # read first by the channel's index, and by type
                agent_records.forget_newest(self.key[0])
                with unittest.mock.patch.object(agent_records, 'NEWEST_BY_TYPE', 0 if by_type else agent_records.NEWEST_BY_TYPE):
                    self.assertTrue(same(kept, reads()), f"step {k}, by type {by_type}")
        self.assertTrue(kept[0])


class ConversationSince(unittest.TestCase):
    """A channel's newest event of the conversation (agent_records.py's `conversation_since`), first read, where the database
    holds many rows of another channel: an actor just started -- no conversation yet, its records alone -- found to have
    none without the rows of every channel back to the database's first read (what kept a new actor's pane "Loading…",
    its message box not there, for seconds on a big home); one whose conversation lies further back than SINCE_BACK rows,
    by its own index; a long channel, back by the rows' order -- each what a read of every row finds."""

    setUpClass = classmethod(LongSession.setUpClass.__func__)
    tearDownClass = classmethod(LongSession.tearDownClass.__func__)
    tearDown, grow = LongSession.tearDown, LongSession.grow
    NEW = "0b0b0b0b-0000-4000-8000-00000000000a"

    def add(self, channel: str, kind: str) -> int:
        """A row of type `kind` for `channel`, a copy of the long session's newest of that type, after every row -> its
        row's id."""
        row = self.conn.execute("SELECT e.* FROM events e JOIN event_types t ON t.event_type_id = e.event_type_id "
                                "WHERE t.name = ? ORDER BY e.row_id DESC LIMIT 1", (kind,)).fetchone()
        cols = [c for c in row.keys() if c != "row_id"]
        values = dict(zip(cols, (row[c] for c in cols)), p_channel=channel,
                      event_id=f"{channel}-{kind}-{self.conn.execute('SELECT count(*) FROM events').fetchone()[0]}")
        got = self.conn.execute(f"INSERT INTO events ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})",
                                tuple(values.values())).lastrowid
        self.conn.commit()
        return got

    def read_whole(self, channel: str) -> int:
        """Its newest event of the conversation, by every row of the database."""
        told = f"e.event_type_id NOT IN (SELECT event_type_id FROM event_types WHERE name IN ({agent_log.TOLD_SQL}))"
        got = self.conn.execute(f"SELECT max(e.row_id) FROM events e WHERE ifnull(+e.p_channel, '') = ? AND "
                                f"{agent_log.NOT_RECORD} AND {told}", (channel,)).fetchone()[0]
        return got or 0

    def steps(self, channel: str):
        """`_conversation_since` of `channel`, read first (nothing kept) -> (what it found, the steps SQLite took for it,
        in thousands)."""
        agent_records.forget_newest()
        n = [0]
        self.conn.set_progress_handler(lambda: n.__setitem__(0, n[0] + 1), 1000)
        try:
            since, _ = agent_records.conversation_since(self.conn, channel)
        finally:
            self.conn.set_progress_handler(None, 0)
        return since, n[0]

    def setUp(self):
        LongSession.setUp(self)
        self.grow(self.top)
        self.rows = self.conn.execute("SELECT count(*) FROM events").fetchone()[0]
        was = agent_records.SINCE_BACK
        agent_records.SINCE_BACK = 200                          # (the long session's rows many times that)
        self.addCleanup(setattr, agent_records, "SINCE_BACK", was)
        self.said = next(t for (t,) in self.conn.execute(  # a type of the conversation the long session has
            "SELECT DISTINCT t.name FROM events e JOIN event_types t ON t.event_type_id = e.event_type_id "
            "WHERE e.p_channel = ? ORDER BY t.name", (self.channel,)) if t not in agent_log.RECORDS + agent_log.APP_RECORDS
            and t not in agent_log.TOLD and "." not in t)

    def test_an_actor_just_started_is_found_to_have_none_without_reading_every_row(self):
        self.add(self.NEW, "model_call")                  # its records alone (as an actor just made has: session_made)
        since, steps = self.steps(self.NEW)
        self.assertEqual(since, 0)
        n = [0]                                           # what reading every row back to the first takes
        self.conn.set_progress_handler(lambda: n.__setitem__(0, n[0] + 1), 1000)
        self.assertEqual(self.read_whole(self.NEW), 0)
        self.conn.set_progress_handler(None, 0)
        self.assertGreater(n[0], 20, f"{self.rows} rows read in {n[0]}k steps: too few to tell")
        self.assertLess(steps, n[0] / 10, f"{steps}k steps, of {n[0]}k reading every row")

    def test_one_whose_conversation_is_further_back_is_found_by_its_own_index(self):
        said = self.add(self.NEW, self.said)               # its conversation, then the long session's many rows
        for _ in range(3):
            self.add(self.channel, self.said)
        self.conn.execute("CREATE TEMP TABLE more AS SELECT * FROM events WHERE p_channel = ? ORDER BY row_id DESC "
                          "LIMIT 500", (self.channel,))
        self.conn.execute("UPDATE more SET event_id = event_id || '-again'")
        self.conn.execute("INSERT INTO events (inserted_at, event_id, event_type_id, payload_json, tokens, text, counted, "
                          "p_channel) SELECT inserted_at, event_id, event_type_id, payload_json, tokens, text, counted, "
                          "p_channel FROM more")
        self.conn.commit()
        self.add(self.NEW, "model_call")                   # then a record of its own: its newest row
        since, _ = self.steps(self.NEW)
        self.assertEqual((since, self.read_whole(self.NEW)), (said, said))

    def test_a_long_channel_s_is_what_every_row_says_either_way(self):
        whole = self.read_whole(self.channel)
        self.assertGreater(whole, 0)
        for long in (False, True):                          # read by its own index, and back by the rows' order
            with unittest.mock.patch.object(agent_records, 'NEWEST_BY_TYPE', 0 if long else agent_records.NEWEST_BY_TYPE):
                self.assertEqual(self.steps(self.channel)[0], whole, f"long {long}")
        self.add(self.channel, "model_call")                # its records after its conversation: the same
        for long in (False, True):
            with unittest.mock.patch.object(agent_records, 'NEWEST_BY_TYPE', 0 if long else agent_records.NEWEST_BY_TYPE):
                self.assertEqual(self.steps(self.channel)[0], whole, f"long {long}, a record after")


if __name__ == "__main__":
    unittest.main()
