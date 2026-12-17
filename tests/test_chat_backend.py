"""Chat's backend's view (frontend/packages/turns/src: DESIGN.md "Step 11b: the plan") is the same however it was kept:
read on from its cursor, read first (its earlier turns by their messages alone), read back from what it wrote, what is
kept moved on every turn -- each the same as the view read fresh from the session's start (by a backend of its own:
tests/chat_backend.py), at every moment of every recorded run (tests/chat_runs, tests/esc_runs) -- in time, a source
late, typed into its terminal -- and along a long made-up session (tests/probe/long_session.py) as it grows, its
earlier turns by their numbers, an earlier event withdrawn and no longer. (Phase 2 held it to chat_view.py's, event for
event, before chat_view.py was removed.) What each makes its own way (`version`) aside; and one difference made on
purpose: a first read's view before its earlier turns are read names no subagent one of them started (the recorded
runs start none)."""
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "probe"))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
import chat_backend  # noqa: E402
import chat_replay  # noqa: E402


LATE = 0.4


def setUpModule():
    unittest.enterModuleContext(chat_replay.own_home())


def runs():
    """Every recorded run, by name."""
    out = [(name, chat_replay.load(name)) for name in chat_replay.names()]
    for name, path in sorted(chat_replay.recordings("esc_runs").items()):     # (every harness's runs with Esc)
        with open(path) as fh:
            out.append((name, json.load(fh)))
    return out


@unittest.skipUnless(shutil.which("node"), "Chat's backend runs on Node")
class RecordedRuns(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.backend, cls.fresh = chat_backend.Backend(), chat_backend.Backend()

    @classmethod
    def tearDownClass(cls):
        cls.backend.close()
        cls.fresh.close()

    def replay(self, name, run, mode, tail=None, **how):
        """Each moment of the run, the backend's view kept by `mode` beside the view read fresh: [(moment, its
        differences)] of those that differ. `tail`: a first read of what Chat draws holding that many of its latest
        turn's newest events whole ("drawn": its turns held by their messages compared by what they show)."""
        be, out = self.backend, []
        be.forget(run["channel"])
        for k, m in enumerate(chat_replay.moments(run, **how)):
            session = (m.session or {}).get("session")
            if m.below:                                    # (a row stored below the newest: ag never does)
                be.forget(run["channel"])
            want = self.fresh.view(m.conn, run["channel"], session, m.at, mode="fresh")
            got = be.view(m.conn, run["channel"], session, m.at, mode=mode, tail=tail)
            if mode in ("first", "drawn", "back"):          # (its turns held by their messages, by what they show)
                want, got = chat_backend.held(want, chat_backend.unfolded(got))
            d = chat_backend.differences(want, got)
            if d:
                out.append((k, d[:5]))
        return out

    def test_each_moment_read_on_from_what_it_kept(self):
        for name, run in runs():
            for how in [{}, {"typed": True}] + [{"late": {s: LATE}} for s in chat_replay.SOURCES]:
                with self.subTest(name, **how):
                    self.assertEqual(self.replay(name, run, "follow", **how), [])

    def test_each_moment_read_first_and_read_back_from_what_it_wrote(self):
        for name, run in runs():
            for mode in ("first", "fresh", "restart"):
                with self.subTest(name, mode=mode):
                    self.assertEqual(self.replay(name, run, mode), [])

    def test_each_moment_read_first_as_drawn_and_then_whole(self):
        # (step 36's (B)) a first read of what Chat draws: its latest turn's far events outlined -- held to the view read
        # fresh once read whole, and, read first, by what it shows (each outlined reply by its kind) -- however few of
        # its newest events it holds whole
        from lighthouse.agents.knowledge.history import drawn
        latest = drawn.LATEST
        self.addCleanup(setattr, drawn, "LATEST", latest)
        for name, run in runs():
            for tail, steps in ((1, 1), (3, 1), (None, latest)):  # (of the steps it may draw at its end, so many whole)
                drawn.LATEST = steps
                for mode in ("drawn", "whole"):
                    with self.subTest(name, mode=mode, tail=tail, steps=steps):
                        self.assertEqual(self.replay(name, run, mode, tail=tail), [])

    def test_indexed_completed_turns_match_full_replay(self):
        compared = 0
        for name, run in runs():
            conn = chat_replay.at_end(run)
            try:
                channel = run["channel"]
                self.backend.forget(channel)
                fresh = self.fresh.view(conn, channel, None, 0, mode="fresh", start=0, now={})
                self.backend.view(conn, channel, None, 0, mode="first", now={})
                for n, wanted in enumerate(fresh["turns"][:-1]):
                    with self.subTest(name=name, turn=n):
                        got = self.backend.view(conn, channel, None, 0, mode="indexed",
                                                start=n, stop=n + 1, now={})
                        if got["_took"]["indexed"]:
                            compared += 1
                            self.assertEqual(got["turns"], [wanted])
            finally:
                conn.close()
        self.assertGreater(compared, 0)

    def test_what_is_kept_moved_on_every_turn(self):
        self.backend.steps(1, 1)
        try:
            for name, run in runs():
                for how in ({}, {"late": {"record": LATE}}):
                    with self.subTest(name, **how):
                        self.assertEqual(self.replay(name, run, "follow", **how), [])
        finally:
            self.backend.steps(4, 8)


@unittest.skipUnless(shutil.which("node"), "Chat's backend runs on Node")
class LongSession(unittest.TestCase):
    """A made-up session of a few hundred turns, stored a part at a time."""

    @classmethod
    def setUpClass(cls):
        import long_session
        from lighthouse.agents.context import building as ag_home
        from lighthouse.agents.context.store import paths
        from lighthouse.agents.service import where
        cls.tmp = tempfile.mkdtemp(prefix="chat-backend-")
        home = os.path.join(cls.tmp, "made")
        was = paths.HOME, paths.TRACE_DIR, where.home()
        try:                                               # (made by ag's code, pointed at it while it is made)
            cls.made = long_session.build(home, events=5000, per_turn=25, seed=9, say=lambda *_: None)
        finally:
            paths.HOME, paths.TRACE_DIR = was[:2]
            ag_home._HOMES.clear()
            where.point_at(was[2])
        cls.whole = os.path.join(home, "log.db")
        cls.backend, cls.fresh = chat_backend.Backend(), chat_backend.Backend()

    @classmethod
    def tearDownClass(cls):
        cls.backend.close()
        cls.fresh.close()
        shutil.rmtree(cls.tmp, True)

    def setUp(self):
        self.path = os.path.join(self.tmp, f"{self.id().split('.')[-1]}.db")
        src = sqlite3.connect(self.whole)
        self.top = src.execute("SELECT max(row_id) FROM events").fetchone()[0]
        src.execute("VACUUM INTO ?", (self.path,))
        src.close()
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("CREATE TEMP TABLE later AS SELECT * FROM events WHERE row_id > ?", (self.top // 3,))
        self.conn.execute("DELETE FROM events WHERE row_id > ?", (self.top // 3,))
        self.conn.commit()
        self.channel = self.made["channel"]
        self.backend.forget(self.channel)

    def tearDown(self):
        chat_replay.forget(self.conn)
        self.conn.close()

    def grow(self, to):
        self.conn.execute("INSERT INTO events SELECT * FROM later WHERE row_id <= ? AND row_id > "
                          "(SELECT max(row_id) FROM events) ORDER BY row_id", (to,))
        self.conn.commit()

    def same(self, mode="follow", start=None, stop=None):
        want = self.fresh.view(self.conn, self.channel, None, 2e9, mode="fresh", start=start, stop=stop)
        got = self.backend.view(self.conn, self.channel, None, 2e9, mode=mode, start=start, stop=stop)
        want, got = chat_backend.held(want, got)
        self.assertEqual(chat_backend.differences(want, got), [], f"{mode} [{start}:{stop}]")
        return got

    def test_as_it_grows_read_on_first_and_back(self):
        for k in range(1, 9):
            self.grow(self.top // 3 + k * (self.top - self.top // 3) // 8)
            got = self.same()
        self.assertGreater(got["turns_count"], 100)
        kept = self.backend.kept(self.channel)
        self.assertGreater(kept["carried"], got["turns_count"] - 20)    # the earlier turns carried, the latest read
        for mode in ("first", "fresh", "restart", "back"):           # ("back": its lighter form on disk, not filled)
            self.same(mode)
        for at in range(0, got["turns_count"], 37):                     # the earlier turns, by their numbers
            self.same("follow", at, at + 37)
        for at in (0, got["turns_count"] // 2, got["turns_count"] - 15):  # one asked for: read forward from it (step 36)
            seen = self.same("asked", at, at + 5)
            self.assertFalse([t["n"] for t in seen["turns"] if t.get("bare")], at)

    def test_read_first_as_drawn_its_latest_turn_outlined(self):
        # (step 36's (B)) its latest turn's far events outlined: none of them drawn at first, each counted by its kind
        # where it stood; read whole, the same as read fresh -- then grown on from there
        from lighthouse.agents.knowledge.history import drawn
        self.grow(self.top)
        latest = drawn.LATEST
        self.addCleanup(setattr, drawn, "LATEST", latest)
        drawn.LATEST = 1                                   # (of the steps Chat may draw at its end, the newest alone)
        for tail in (2, 10):
            drawn.forget()
            self.backend.forget(self.channel)
            first = self.backend.view(self.conn, self.channel, None, 2e9, mode="drawn", tail=tail)
            latest = first["turns"][-1]
            folded = [r for r in latest["replies"] if r.get("kind") == "outlined"]
            self.assertTrue(folded, tail)
            self.assertNotIn(json.dumps("\u0000#")[1:-1], json.dumps(first))     # no digest sent
            want = self.fresh.view(self.conn, self.channel, None, 2e9, mode="fresh")
            w, g = chat_backend.held(want, chat_backend.unfolded(first))
            self.assertEqual(chat_backend.differences(w, g), [], tail)
            self.same("whole")
        self.same()

    def test_an_earlier_event_withdrawn_and_no_longer(self):
        self.grow(self.top)
        self.same()
        before = self.backend.kept(self.channel)["carried"]
        row = self.conn.execute("SELECT row_id FROM events WHERE p_channel = ? AND p_kind = 'environment' AND "
                                "row_id < ? ORDER BY row_id DESC LIMIT 1", (self.channel, self.top // 2)).fetchone()[0]
        self.conn.execute("INSERT INTO _withdrawn (row_id, read_id, withdrawn_at) VALUES (?, NULL, ?)",
                          (row, "2026-10-01T17:00:00+00:00"))
        self.conn.commit()
        self.same()                                                      # read again from the start: the same
        self.conn.execute("DELETE FROM _withdrawn WHERE row_id = ?", (row,))
        self.conn.commit()
        self.same()
        self.assertEqual(self.backend.kept(self.channel)["carried"], before)


if __name__ == "__main__":
    unittest.main()
