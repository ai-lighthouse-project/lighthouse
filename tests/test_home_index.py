"""The home's index (lighthouse/agents/knowledge/agents/home_index.py) on a home made up as tests/probe/big_home.py makes
one, small: a group of 40 actors (and the seed's two) -- one long session, a few middling, most short, some at work --
in the home's one database. Each read of the index is the SQL read of every agent (`_agents`) to the field, after each
of a few rounds of writes to random actors, and what a read costs is what was written since: as many rows folded in as
were written, none when nothing was."""
import contextlib
import dataclasses
import io
import json
import os
import random
import sys
import tempfile
import time
import unittest
import unittest.mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, os.path.join(HERE, "probe"))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
import big_home  # noqa: E402
from lighthouse.agents.knowledge.agents import placement
from lighthouse.agents.knowledge.agents import agents as view_agents
from lighthouse.agents.knowledge.agents import home as view_home
from lighthouse.agents.knowledge.agents import home_index  # noqa: E402
from lighthouse.agents import db as store  # noqa: E402
from lighthouse.agents.knowledge.agents import home_reads  # noqa: E402


def started_by(by, event_id, subagent=None):
    """The agent layer's record of who started an agent (service/actors.py's `_started_by`): and, step 26's, whether
    as its subagent."""
    return {"type": "started_by", "id": event_id,
            "payload": {"by": by, **({} if subagent is None else {"subagent": subagent, "stay": False})}}


class BigHomeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from lighthouse.agents.context.store import paths
        from lighthouse.agents.service import where
        cls.tmp = tempfile.TemporaryDirectory()
        cls.saved = paths.TRACE_DIR, paths.HOME, where.home()
        home = os.path.join(cls.tmp.name, "home")
        cls.env = unittest.mock.patch.dict(os.environ, {"LIGHTHOUSE_HOME": home})
        cls.env.start()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            cls.made = big_home.build(home, actors=40, long=1, long_events=6000, medium=4,
                                      medium_events=800, short_events=200, others=1, say=lambda *_: None)

    @classmethod
    def tearDownClass(cls):
        from lighthouse.agents.context.store import paths
        from lighthouse.agents.service import where
        paths.TRACE_DIR, paths.HOME, home = cls.saved
        where.point_at(home)
        cls.env.stop()
        cls.tmp.cleanup()

    def setUp(self):
        for kept in (home_index._indexes, home_reads._KEPT, home_index._SECONDS):   # each test's index made anew,
            fresh = unittest.mock.patch.dict(kept, clear=True)                     # nothing kept of another's
            fresh.start()
            self.addCleanup(fresh.stop)

    def read(self, only=None):
        """(the index's agents of the big group, the SQL read's, how many events the index folded in)."""
        conn = store.group_db(self.made["group"])
        try:
            only = placement.members(conn, self.made["group"]) if only is None else only
            with unittest.mock.patch.object(home_index.Index, "_event", autospec=True,
                                            side_effect=home_index.Index._event) as folded:
                mine = home_index.of(conn).agents(conn, only, time.time())
            mine = [dataclasses.replace(a, watch=None) for a in mine]
            return mine, home_reads.agents_of(conn, time.time(), only), folded.call_count
        finally:
            conn.close()

    def write(self, rnd, n, among=None, tag=""):
        """`n` events stored as ag's hooks store them, each of a random actor of the big group (of `among`, if given): a
        message, an answer, a user's message, a recap or a name, now and then a model call -- or who started it
        (`started_by`, the agent layer's record). `tag` in what names them: an answer's id is its record's, and one
        written again is not stored again."""
        from lighthouse.agents.execution.harnesses import records
        asks = []
        for i in range(n):
            channel = rnd.choice(among or self.made["channels"])
            kind = rnd.choice(["agent_message", "user_message", "recap", "name", "reply", "started_by"])
            if kind == "recap":
                events = [records.recap(f"recap {i}")]
            elif kind == "name":
                events = [records.name(f"name {i}", rnd.choice(["user", "claude"]))]
            elif kind == "reply":
                events = [records.reply_end(f"answer-{tag}{i}", "end_turn")]
            elif kind == "started_by":
                events = [started_by(f"lead-{i}", f"w{i}-{time.time()}", rnd.choice([None, False, True]))]
            else:
                events = [{"type": kind, "id": f"w{i}-{time.time()}", "payload": {"text": f"said {i}"}, "text": f"said {i}"}]
            asks.append({"op": "insert", "id": i, "gatherer": self.made["group"], "properties": {"channel": channel},
                         "events": events})
        self.serve(asks)

    def serve(self, asks):
        """The inserts `asks` made, as ag's hooks make them."""
        from context_lines import serve
        from context_lines import server_for
        with contextlib.redirect_stderr(io.StringIO()):
            serve(server_for(), [json.dumps(a) for a in asks], io.StringIO())

    def test_the_index_is_the_sql_read_and_reads_what_was_written_since(self):
        mine, theirs, folded = self.read()
        self.assertEqual(len(mine), 42)                    # (and the seed's two)
        self.assertEqual(mine, theirs)
        self.assertGreater(folded, 10000)                  # the first read: every row, once
        self.assertEqual(self.read()[2], 0)                # nothing written: nothing read
        rnd = random.Random(7)
        for _ in range(3):
            self.write(rnd, 25)
            mine, theirs, folded = self.read()
            self.assertEqual(mine, theirs)
            self.assertEqual(folded, 25)                   # what was written, alone

    def test_who_started_an_agent_is_its_newest_started_by_record(self):
        """Step 26: the agent layer's `started_by` record in an agent's channel, as `lighthouse actors new` writes it -- the
        newest one's `by`, and whether as a subagent, in the index and the SQL read alike; and on the home's record of it.
        One started here with no message yet (of its session's row alone) has it too."""
        one, other = self.made["channels"][:2]
        self.serve([{"op": "insert", "id": i, "gatherer": self.made["group"], "properties": {"channel": ch},
                     "events": [started_by(by, f"s{i}", subagent)]}
                    for i, (ch, by, subagent) in enumerate(((one, "lead-1", None), (one, "lead-2", True),
                                                            ("fresh-1", "lead-3", True)))])
        mine, theirs, _ = self.read()
        self.assertEqual(mine, theirs)
        by = {a.channel: (a.started_by, a.subagent) for a in mine}
        self.assertEqual((by[one], by[other]), (("lead-2", True), (None, False)))
        self.assertNotIn("fresh-1", by)                 # records alone: no agent of the list until its first message
        from lighthouse.agents.model.agent import Agent, Listed
        fresh = Listed(agent=Agent(id="fresh-1", group=self.made["group"], harness="claude", cwd="/w",
                                   permission_mode="auto", created_at="2026-12-04T00:00:00+00:00"))
        records = {a["channel"]: a for a in view_home.group_agents(self.made["group"], [fresh])}
        self.assertEqual((records[one]["started_by"], records["fresh-1"]["started_by"]), ("lead-2", "lead-3"))
        self.assertEqual((records[one].get("subagent"), records["fresh-1"].get("subagent")), (True, True))
        self.assertNotIn("started_by", records[other])
        self.assertNotIn("subagent", records[other])

    def test_a_discarded_channel_is_off_the_list_until_its_conversation_goes_on(self):
        """A `session_discarded` record in a channel that has a conversation (one made by mistake: a session's calls
        filed apart from their agent's) takes it off the list, in the index and the SQL read alike, its events kept;
        an event of its conversation after it, or a session made for it, lists it again."""
        gone, back, made = self.made["channels"][2:5]

        def fact(kind, i):
            return {"type": kind, "id": f"{kind}-{i}-{time.time()}", "payload": {"at": time.time()}}
        before = {a.channel: a.events for a in self.read()[0]}
        self.serve([{"op": "insert", "id": i, "gatherer": self.made["group"], "properties": {"channel": ch},
                     "events": [fact("session_discarded", i)]} for i, ch in enumerate((gone, back, made))])
        mine, theirs, _ = self.read()
        self.assertEqual(mine, theirs)
        self.assertFalse({gone, back, made} & {a.channel for a in mine})
        self.assertEqual(len(mine), len(before) - 3)
        self.serve([{"op": "insert", "id": 0, "gatherer": self.made["group"], "properties": {"channel": back},
                     "events": [{"type": "user_message", "id": f"back-{time.time()}", "payload": {"text": "on"},
                                 "text": "on"}]},
                    {"op": "insert", "id": 1, "gatherer": self.made["group"], "properties": {"channel": made},
                     "events": [fact("session_made", 9)]}])
        mine, theirs, _ = self.read()
        self.assertEqual(mine, theirs)
        after = {a.channel: a.events for a in mine}
        self.assertNotIn(gone, after)
        self.assertEqual((after[back], after[made]), (before[back] + 1, before[made]))   # its events kept, and counted
        self.serve([{"op": "insert", "id": 0, "gatherer": self.made["group"], "properties": {"channel": gone},
                     "events": [fact("session_state", 10)]}])              # (the class's home, as the other tests find it)
        self.assertEqual({a.channel: a.events for a in self.read()[0]}[gone], before[gone])

    def forget_snapshot(self):
        """What these tests kept in agent.db let go of again: the other tests' indexes are made from the start."""
        with store.transaction(home_index.STATE, home_index.CHANNELS) as db:
            db.execute(f"DELETE FROM {home_index.CHANNELS}")
            db.execute(f"DELETE FROM {home_index.STATE}")

    def kept_reads(self):
        """A read of the home with its snapshot due (KEEP on, SAVE_SECONDS 0) -> how long it took."""
        conn = store.group_db(self.made["group"])
        try:
            began = time.monotonic()
            home_index.of(conn).agents(conn, None, time.time())
            return time.monotonic() - began
        finally:
            conn.close()

    def test_a_read_never_waits_for_its_snapshot_s_write_and_what_is_not_written_is_kept_later(self):
        import threading
        gate, entered, wrote = threading.Event(), threading.Event(), []
        real = store.transaction

        @contextlib.contextmanager
        def held(*tables):                                   # agent.db's write, not answering (a silent server)
            entered.set()
            if not gate.wait(30):
                raise RuntimeError("never released")
            with real(*tables) as db:
                yield db
            wrote.append(time.monotonic())
        was = home_index.keep(True)
        self.addCleanup(self.forget_snapshot)
        self.addCleanup(home_index.keep, was)
        self.addCleanup(gate.set)
        with unittest.mock.patch.object(home_index, "SAVE_SECONDS", 0.0), \
                unittest.mock.patch.object(store, "transaction", held):
            self.assertLess(self.kept_reads(), 5.0)                      # the first read: asks, and goes on
            self.assertTrue(entered.wait(10))                            # (its write under way, held)
            index = next(iter(home_index._indexes.values()))
            self.assertFalse(index.lock.acquire(blocking=False) is False)    # its readers' lock is free meanwhile
            index.lock.release()
            took = [self.kept_reads() for _ in range(5)]                 # reads while the write stays blocked
            self.assertLess(max(took), 2.0, took)
            self.assertEqual((wrote, len(home_index._saver.due)), ([], 0))   # one write of it, none queued behind
            self.write(random.Random(7), 30, tag="held")                 # changes while the write is blocked
            self.kept_reads()
            newer = set(index.dirty)
            self.assertTrue(newer)
            gate.set()
            deadline = time.time() + 10
            while not wrote and time.time() < deadline:
                time.sleep(0.02)
            self.assertEqual(len(wrote), 1)
            self.assertTrue(newer <= index.dirty | set())                # what changed meanwhile still to keep
            deadline = time.time() + 10
            while index.dirty and time.time() < deadline:                # ... and kept by the next read's asking
                self.kept_reads()
                time.sleep(0.05)
            self.assertEqual(index.dirty, set())
        home_index.keep(False)                                           # (nothing more kept by these reads)
        mine, sql, _ = self.read()
        self.assertEqual(mine, sql)
        home_index._indexes.clear()                                      # a process started again: read from what
        mine, sql, folded = self.read()                                  # was kept, nothing folded in twice
        self.assertEqual(mine, sql)
        self.assertEqual(folded, 0)

    def test_a_write_that_fails_leaves_what_it_took_and_what_changed_since_to_keep(self):
        was = home_index.keep(True)
        self.addCleanup(self.forget_snapshot)
        self.addCleanup(home_index._saver.start)
        self.addCleanup(home_index.keep, was)
        with unittest.mock.patch.object(home_index, "SAVE_SECONDS", float("inf")):   # (kept only as this test says)
            self.read()
        index = next(iter(home_index._indexes.values()))
        self.assertTrue(index.reset)
        import sqlite3
        with unittest.mock.patch.object(store, "transaction", side_effect=sqlite3.OperationalError("not reached")):
            with self.assertRaises(sqlite3.OperationalError):
                index.save()
        self.assertTrue(index.reset)                                     # still to be kept whole
        index.save()
        self.assertEqual((index.reset, index.dirty), (False, set()))
        self.write(random.Random(3), 10, tag="fail")
        self.read()
        first = set(index.dirty)
        with unittest.mock.patch.object(store, "transaction", side_effect=sqlite3.OperationalError("not reached")):
            with self.assertRaises(sqlite3.OperationalError):
                index.save()
        self.assertEqual(index.dirty, first)
        home_index.save_all()                                            # shutting down: each kept by its caller
        self.assertEqual(index.dirty, set())
        self.assertTrue(home_index._saver.stopping)
        home_index._saver.ask(index)                                     # ... and nothing asked of the saver after
        self.assertEqual((home_index._saver.due, index.asked), ([], False))

    def test_some_agents_alone(self):
        self.read()
        some = set(self.made["long"] + self.made["channels"][-3:])
        mine, theirs, _ = self.read(some)
        self.assertEqual(mine, theirs)
        self.assertEqual({a.channel for a in mine}, some)

    def test_a_read_of_the_home_written_to_and_read_by_another_meanwhile_reads_on(self):
        """A read of the home that opened its database, then waited while rows were written and another read caught
        the index up past them, reads on from there: never from the start, as from a snapshot older than the index,
        which its check takes for a database made again (a read transaction begun before the index's lock)."""
        kept = view_home.Kept()
        view_home.home([], kept)
        real, rnd, once = view_home._Reading.placement, random.Random(3), []

        def meanwhile(reading):                            # as the read has its database open
            got = real(reading)
            if not once:
                once.append(1)
                self.write(rnd, 5)
                view_home.home([], kept)                        # another read: the index caught up past them
            return got
        with unittest.mock.patch.object(view_home._Reading, "placement", meanwhile), \
                unittest.mock.patch.object(home_index.Index, "_reset", autospec=True,
                                           side_effect=home_index.Index._reset) as reset:
            view_home.home([], kept)
        self.assertEqual((once, reset.call_count), ([1], 0))
        self.assertEqual(self.read()[2], 0)                # and nothing left to fold in

    def test_names_and_starts_are_read_again_only_once_one_of_theirs_is_written(self):
        """names_of and starts_of (home_reads.py's `_kept`) read their records again only once one is written, or one
        goes (the database made again): each what a read now gives, a copy of its own to its caller."""
        from lighthouse.agents.execution.harnesses import records
        from lighthouse.agents import log as agent_log
        conn = store.group_db(self.made["group"])
        self.addCleanup(conn.close)
        one = self.made["channels"][5]                          # (not the first two: another test's)

        def read(db=conn):
            """(names read now, starts read now, names, starts) -- each what a read of the records now gives."""
            with unittest.mock.patch.object(home_reads, "_names_of", side_effect=home_reads._names_of) as names, \
                    unittest.mock.patch.object(home_reads, "_starts_of", side_effect=home_reads._starts_of) as starts:
                got = home_reads.names_of(db), home_reads.starts_of(db)
            self.assertEqual(got, (home_reads._names_of(db), home_reads._starts_of(db)))
            return names.call_count, starts.call_count, *got
        self.assertEqual(read()[:2], (1, 1))
        self.assertEqual(read()[:2], (0, 0))                   # nothing written
        self.serve([{"op": "insert", "id": 1, "gatherer": self.made["group"], "properties": {"channel": one},
                     "events": [{"type": "agent_message", "id": f"m-{time.time()}", "payload": {}, "text": "hi"}]}])
        self.assertEqual(read()[:2], (0, 0))                   # nor a record of theirs
        self.serve([{"op": "insert", "id": 2, "gatherer": self.made["group"], "properties": {"channel": one},
                     "events": [records.name("renamed here", "user")]}])
        n, s, names, _ = read()
        self.assertEqual((n, s, names[one].text), (1, 0, "renamed here"))
        self.serve([{"op": "insert", "id": 3, "gatherer": self.made["group"], "properties": {"channel": one},
                     "events": [started_by("lead-9", f"s-{time.time()}", True)]}])
        n, s, _, starts = read()
        self.assertEqual((n, s, starts[one]["by"]), (0, 1, "lead-9"))
        names.clear()                                          # (the caller's own: what is kept stays whole)
        self.assertEqual(read()[:2], (0, 0))
        import sqlite3                                         # a name gone -- as from a database made again: read
        w = sqlite3.connect(agent_log.file_of(conn), isolation_level=None)   # again (taken back after)
        self.addCleanup(w.close)
        w.execute("BEGIN")
        try:
            w.execute("DELETE FROM events WHERE row_id = (SELECT max(row_id) FROM events WHERE event_type_id = "
                      "(SELECT event_type_id FROM event_types WHERE name = 'name'))")
            n, _, names, _ = read(w)
            self.assertEqual(n, 1)
            self.assertNotEqual(getattr(names.get(one), "text", None), "renamed here")
        finally:
            w.rollback()

    def test_a_home_read_with_its_names_starts_and_times_kept_is_one_made_now(self):
        """A read of the home, rounds of writes apart (names, starts, messages, recaps among them), is the same read
        made at that moment with nothing of names_of's, starts_of's or the index's times kept -- one of its sessions
        with no message yet named and started by another, so that its names and starts are read."""
        from lighthouse.agents.execution.harnesses import records
        from lighthouse.agents import log as agent_log
        from lighthouse.agents.model.agent import Agent, Listed
        fresh = Listed(agent=Agent(id="fresh-k", group=self.made["group"], harness="claude", cwd="/w",
                                   permission_mode="auto", created_at="2026-12-04T00:00:00+00:00"))
        kept, rnd, at = view_home.Kept(), random.Random(11), time.time()
        for n in range(4):
            self.write(rnd, 12, among=self.made["channels"][2:], tag=f"k{n}-")   # (not another test's channels, ids)
            self.serve([{"op": "insert", "id": 1, "gatherer": self.made["group"], "properties": {"channel": "fresh-k"},
                         "events": [records.name(f"fresh {n}", "user"), started_by(f"lead-{n}", f"f{n}-{at}", None)]}])
            with unittest.mock.patch.object(view_home.time, "time", return_value=at + n):   # (one moment, both reads)
                got = view_home.home([fresh], kept)
                with unittest.mock.patch.object(home_reads, "names_of", home_reads._names_of), \
                        unittest.mock.patch.object(home_reads, "starts_of", home_reads._starts_of), \
                        unittest.mock.patch.object(home_index, "_seconds", agent_log.seconds):
                    made_now = view_home.home([fresh], kept)
            self.assertEqual(got, made_now)
            mine = {a["channel"]: a for g in got["gatherers"] for a in g["agents"]}
            fresh_k = mine["fresh-k"]
            self.assertEqual((fresh_k["name"]["text"], fresh_k["started_by"]), (f"fresh {n}", f"lead-{n}"))

    def test_the_index_s_times_are_turned_once_as_the_log_turns_them(self):
        from lighthouse.agents import log as agent_log
        texts = ["2026-12-06T20:43:00.123456+00:00", "2026-12-06T20:43:00Z", "2026-12-06T20:43:00", "not a time", ""]
        for v in texts * 2 + [None, 3.5, 7]:
            self.assertEqual(home_index._seconds(v), agent_log.seconds(v))
        with unittest.mock.patch.object(agent_log, "seconds", side_effect=agent_log.seconds) as turned:
            for v in texts + [None, 3.5]:
                home_index._seconds(v)
        self.assertEqual(turned.call_count, 2)                 # the texts turned before, once: kept
        with unittest.mock.patch.object(home_index, "SECONDS_KEPT", 2), \
                unittest.mock.patch.dict(home_index._SECONDS, clear=True):
            for v in texts:
                self.assertEqual(home_index._seconds(v), agent_log.seconds(v))
            self.assertLessEqual(len(home_index._SECONDS), 2)   # let go of past SECONDS_KEPT


if __name__ == "__main__":
    unittest.main()
