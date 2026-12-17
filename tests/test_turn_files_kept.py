"""Step 39c: a turn's files and commands kept (turn_files.py's `listed`) until its agent's channel has a newer row, or a
row is withdrawn or sent again -- another agent's rows, which no read of the turn reads, keep it -- and the agent
service's connection to the log kept open between asks (agents/db.py's `kept_group_db`), holding no read between them."""
import json
import os
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
import chat_replay  # noqa: E402
import test_platform_files as files_test  # noqa: E402
from lighthouse.agents import db as store  # noqa: E402
from lighthouse.agents.knowledge.history import drawn, turn_files  # noqa: E402
from lighthouse.core import home as platform_home  # noqa: E402


def same(a, b):
    return json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)


def fresh(conn, channel, span, cwd="/w"):
    """The turn's read with nothing of turn_files' kept (as `listed` makes it)."""
    return turn_files._made(turn_files._Pass(conn, channel, cwd).run(span, None), lines=False)  # noqa: SLF001


def spans(conn, channel):
    """Each turn of the channel as Chat asks for it: its message's row, the next's, the one before, where its late
    results are looked for, the rows the context leaves out."""
    rows = [r for r, _ in drawn.starts(conn, channel)]
    out = frozenset(drawn.left_out(conn, channel))
    late = turn_files.LATE_TURNS
    return [turn_files.Span(r, rows[i + 1] if i + 1 < len(rows) else None, rows[i - 1] if i else 0,
                            rows[i + 1 + late] if i + 1 + late < len(rows) else None, out) for i, r in enumerate(rows)]


class RecordedRuns(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = cls.enterClassContext(chat_replay.own_home())

    def test_at_each_moment_every_turn_read_on_from_what_was_kept_is_the_same_as_read_fresh(self):
        """Every turn, at every moment of every recorded run -- a row of its channel come since, one withdrawn or sent
        again, the session or a table but the events changed (its channel's newest the same: kept) -- the same."""
        runs = moments = reads = kept = 0
        names = [(n, None) for n in chat_replay.names()] + sorted(chat_replay.recordings("esc_runs").items())
        for name, path in names:
            if path is None:
                run = chat_replay.load(name)
            else:
                with open(path) as fh:
                    run = json.load(fh)
            channel = run["channel"]
            turn_files.forget()
            runs += 1
            for k, m in enumerate(chat_replay.moments(run)):
                moments += 1
                if m.below:                                    # (a row stored below the newest: ag never does)
                    chat_replay.forget(m.conn)
                db = next(r[2] for r in m.conn.execute("PRAGMA database_list") if r[1] == "main")
                for span in spans(m.conn, channel):
                    reads += 1
                    key = (db, channel, span, "/w", turn_files._changed(m.conn, channel))       # noqa: SLF001
                    kept += key in turn_files._KEPT                                             # noqa: SLF001
                    got = turn_files.files(m.conn, channel, span, "/w")
                    want = fresh(m.conn, channel, span)
                    with self.subTest(name, moment=k, turn=span.start):
                        self.assertTrue(same({**got, "count": None}, {**want, "count": None}),
                                        f"{json.dumps(got, default=str)[:400]}\\n!=\\n{json.dumps(want, default=str)[:400]}")
        self.assertGreater(runs, 5)
        self.assertGreater(kept, 0)
        print(f"({runs} runs, {moments} moments, {reads} reads of a turn, {kept} of them kept from a moment before)",
              file=sys.stderr)


class OtherAgents(unittest.TestCase):
    """test_platform_files' session (c1), and another agent's rows coming in as it is read."""
    setUp = files_test.FilesTest.setUp
    add = files_test.FilesTest.add

    def test_another_agent_s_rows_keep_a_turn_s_read_its_own_and_a_withdrawal_do_not(self):
        conn = sqlite3.connect(self.db)
        conn.row_factory = sqlite3.Row
        self.addCleanup(conn.close)
        turn_files.forget()
        asked = [r[0] for r in conn.execute("SELECT e.row_id FROM events e JOIN event_types t USING (event_type_id) "
                                            "WHERE t.name = 'user_message' AND e.p_channel = 'c1' ORDER BY e.row_id")]
        span = turn_files.Span(asked[-1], None, asked[-2])            # its latest turn
        first = turn_files.listed(conn, "c1", span, "/w")
        self.add(files_test.asked("elsewhere"), files_test.call("o1", "Bash", {"command": "echo hi > /w/a.py"}),
                 files_test.result("o1", ""), channel="c2")      # another agent's: even its change of the same file
        self.assertIs(turn_files.listed(conn, "c1", span, "/w"), first)
        self.assertTrue(same(first, fresh(conn, "c1", span)))
        self.add(files_test.call("z1", "Bash", {"command": "echo z > /w/z.py"}), files_test.result("z1", ""))
        again = turn_files.listed(conn, "c1", span, "/w")         # its own: read again
        self.assertIsNot(again, first)
        self.assertIn("/w/z.py", [f["path"] for f in again["files"]])
        self.assertTrue(same(again, fresh(conn, "c1", span)))
        w = sqlite3.connect(self.db)
        w.execute("CREATE TABLE IF NOT EXISTS _withdrawn (row_id INTEGER PRIMARY KEY, withdrawn_at TEXT NOT NULL, read_id INTEGER)")
        row = w.execute("SELECT max(row_id) FROM events WHERE p_channel = 'c1'").fetchone()[0]
        w.execute("INSERT INTO _withdrawn (row_id, withdrawn_at) VALUES (?, 'now')", (row,))
        w.commit()
        w.close()
        self.assertIsNot(turn_files.listed(conn, "c1", span, "/w"), again)    # a row taken back: read again


class KeptConnection(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.saved = platform_home.point_at(self.tmp.name)
        self.addCleanup(platform_home.point_at, self.saved)
        self.addCleanup(store.close_kept)
        store.close_kept()
        self.db = os.path.join(platform_home.HOME, "log.db")
        self.make()

    def make(self):
        w = sqlite3.connect(self.db)
        w.execute("PRAGMA journal_mode=WAL")
        w.execute("CREATE TABLE IF NOT EXISTS events (row_id INTEGER PRIMARY KEY, x TEXT)")
        w.commit()
        w.close()

    def test_lent_again_holding_no_read_and_opened_again_for_a_log_made_again(self):
        with store.kept_group_db("g") as a:
            self.assertEqual(a.execute("SELECT count(*) FROM events").fetchone()[0], 0)
            cur = a.execute("SELECT row_id FROM events")         # a statement left unread
            del cur
        self.assertFalse(a.in_transaction)
        with store.kept_group_db("g") as b:
            self.assertIs(b, a)                                  # the same, kept
        w = sqlite3.connect(self.db)
        w.execute("PRAGMA wal_autocheckpoint=0")
        for i in range(2000):                                    # writes while it is kept, idle
            w.execute("INSERT INTO events (x) VALUES (?)", ("y" * 200,))
            w.commit()
            if i % 100 == 0:
                with store.kept_group_db("g") as c:
                    c.execute("SELECT count(*) FROM events").fetchone()
        busy, logged, done = w.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        self.assertEqual((busy, logged, done), (0, 0, 0))        # no read held: the WAL checkpointed whole, emptied
        self.assertEqual(os.path.getsize(self.db + "-wal"), 0)
        w.close()
        from lighthouse.core.log import query
        ctx = os.path.join(os.path.dirname(self.db), query.CONTEXT_FILE)
        if not os.path.exists(ctx):                              # the context side's database, made since
            os.makedirs(os.path.dirname(ctx), exist_ok=True)
            made = sqlite3.connect(ctx)
            made.execute("CREATE TABLE IF NOT EXISTS t (x)")
            made.commit()
            made.close()
            with store.kept_group_db("g") as e:
                self.assertIs(e, a)
                self.assertIn(query.CONTEXT_SCHEMA, [r[1] for r in e.execute("PRAGMA database_list")])
        os.replace(self.db, self.db + ".old")                    # the log made again at its path
        for suffix in ("-wal", "-shm"):
            if os.path.exists(self.db + suffix):
                os.remove(self.db + suffix)
        self.make()
        with store.kept_group_db("g") as d:
            self.assertIsNot(d, a)
            self.assertEqual(d.execute("SELECT count(*) FROM events").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
