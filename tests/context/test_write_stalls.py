"""No writer holds the database's write lock for seconds: what the hook writes on every model call finds its rows
through an index, never by reading every event -- on a big home with its pages out of the cache, a write that reads
them all held the lock 4-15 s, and every other writer waited on it (the hook's `measured`, the answer's end held from
the harness meanwhile, then failing; the session's reply parts behind it in its lane; another process's inserts
failing "database is locked"). And what holds a lane, or the lock, shows in the server's log, with its times."""

import io
import json
import os
import sqlite3
import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from joined import joined  # noqa: E402
import sys
import tempfile
import threading
import time
import unittest
import warnings

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)

from lighthouse.agents.context import building as ag_home  # noqa: E402
from lighthouse.agents.context import ops as server_module  # noqa: E402
from context_lines import Server, serve  # noqa: E402
from context_lines import server_for  # noqa: E402
from lighthouse.agents.context.store import operations as store  # noqa: E402
from lighthouse.agents.context.store import connection, paths  # noqa: E402
from lighthouse.agents.execution.harnesses.codex import adaptor as codex  # noqa: E402


def user(text, n):
    return {"type": "message", "role": "user", "id": f"u{n}", "content": [{"type": "input_text", "text": text}]}


class Home(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = paths.TRACE_DIR, paths.HOME, os.environ.get("LIGHTHOUSE_HOME")
        paths.HOME = os.environ["LIGHTHOUSE_HOME"] = os.path.join(self.tmp.name)
        paths.TRACE_DIR = os.path.join(paths.HOME, "groups")
        ag_home._HOMES.clear()

    def tearDown(self):
        connection.release()
        paths.TRACE_DIR, paths.HOME, home = self.saved
        if home is None:
            os.environ.pop("LIGHTHOUSE_HOME", None)
        else:
            os.environ["LIGHTHOUSE_HOME"] = home
        ag_home._HOMES.clear()
        self.tmp.cleanup()

    def ask(self, *requests, server=None):
        out = io.StringIO()
        serve(server or server_for(), [json.dumps(dict(r, id=i)) for i, r in enumerate(requests, 1)], out)
        return sorted((json.loads(line) for line in out.getvalue().splitlines()), key=lambda a: a["id"])


class WritesFindTheirRowsTest(Home):
    """Every statement that changes rows, of what a hook writes on each call, searches `events` by an index."""

    def statements(self, *requests):
        """The SQL the server's connections ran for `requests` (after the gatherer is made)."""
        ran, connect = [], connection.connect

        def traced(gatherer_id):
            conn = connect(gatherer_id)
            conn.set_trace_callback(ran.append)
            return conn
        connection.release()
        connection.connect = traced
        try:
            self.ask(*requests)
        finally:
            connection.connect = connect
        return ran

    def plans(self, statements):
        """{statement: its query plan's details} of those that change rows or look events up by id."""
        conn = joined(paths.db_path("g"))
        try:
            out = {}
            for sql in statements:
                head = sql.lstrip().split(None, 1)[0].upper()
                if head in ("UPDATE", "DELETE") or (head == "SELECT" and "event_id IN" in sql):
                    out[sql] = [row[3] for row in conn.execute("EXPLAIN QUERY PLAN " + sql)]
            return out
        finally:
            conn.close()

    def test_counts_and_the_ids_not_counted_are_found_by_the_index(self):
        events = codex.to_events([user(f"message {n} " + "words " * 50, n) for n in range(30)])
        ids = [e["id"] for e in events if e.get("id")]
        self.ask({"op": "rewrite", "gatherer": "g", "properties": {"channel": "c"}, "events": events})
        ran = self.statements(
            {"op": "counted", "gatherer": "g", "properties": {"channel": "c"}, "counts": {i: 9 for i in ids[:4]},
             "left_out": {}},
            {"op": "rewrite", "gatherer": "g", "properties": {"channel": "c"}, "events": events})
        plans = self.plans(ran)
        self.assertTrue(any(s.startswith("UPDATE events") for s in plans), "the counts' updates were seen")
        self.assertTrue(any("event_id IN" in s for s in plans), "the read's look for events not counted was seen")
        scans = {s[:120]: p for s, p in plans.items() if any(d.startswith("SCAN events") for d in p)}
        self.assertEqual(scans, {}, "a statement read every event to find a few")

    def test_counts_still_go_to_the_channel_s_own_events_alone(self):
        events = codex.to_events([user("hi there", 1)])
        ids = [e["id"] for e in events if e.get("id")]
        for channel in ("c", "d"):
            self.ask({"op": "rewrite", "gatherer": "g", "properties": {"channel": channel}, "events": events})
        found, = self.ask({"op": "counted", "gatherer": "g", "properties": {"channel": "c"},
                           "counts": {i: 1000 for i in ids}})
        self.assertEqual(found["events"], len(ids))
        conn = joined(paths.db_path("g"))
        try:
            self.assertEqual(store.uncounted(conn, {"channel": "c"}, ids), [])
            self.assertEqual(sorted(store.uncounted(conn, {"channel": "d"}, ids)), sorted(ids))
            counted = conn.execute("SELECT p_channel, tokens FROM events WHERE counted = 1").fetchall()
        finally:
            conn.close()
        self.assertEqual({c for c, _ in counted}, {"c"})
        self.assertTrue(all(t == 1000 for _, t in counted))


class Slow:
    """A manager whose reads take `seconds`, and whose `measured` leaves a transaction open (as a write never
    committed would: the write lock held until this thread's next commit)."""

    name = "slow"

    def __init__(self, seconds):
        self.seconds = seconds

    def init(self, gatherer):
        pass

    def set_pollers(self, pollers):
        pass

    def read_logged(self, gatherer, row, *, properties=None, **_):
        time.sleep(self.seconds)
        return [{"type": "x", "id": str(row), "payload": {}}], row, {}

    def record_real_tokens(self, gatherer, read_id, tokens):
        conn = connection.connection(gatherer)
        conn.execute("CREATE TABLE IF NOT EXISTS t (n)")
        conn.execute("INSERT INTO t VALUES (1)")             # begun, never committed
        return True


class LaneLogTest(Home):
    """What holds a lane shows in the server's log: a request slow to begin or to run, with both times; a
    transaction a request left open is committed after it, and said."""

    def setUp(self):
        super().setUp()
        self.lines, self.saved_slow = [], server_module.SLOW_SECONDS
        server_module.SLOW_SECONDS = 0.2

    def tearDown(self):
        server_module.SLOW_SECONDS = self.saved_slow
        super().tearDown()

    def server(self, seconds):
        class S(Server):
            def identifying(self, gatherer):
                return ("channel",)
        return S(lambda gatherer: Slow(seconds), log=lambda gatherer, line: self.lines.append(line))

    def test_a_slow_request_and_the_one_behind_it_are_said_with_their_times(self):
        self.ask({"op": "read", "gatherer": "g", "properties": {"channel": "c"}, "row": 1},
                 {"op": "read", "gatherer": "g", "properties": {"channel": "c"}, "row": 2}, server=self.server(0.3))
        said = [line for line in self.lines if "read:" in line]
        self.assertEqual(len(said), 2, self.lines)
        self.assertRegex(said[0], r"\[c\] read: waited 0\.\d\d s in its lane, ran 0\.[3-9]\d s")
        self.assertRegex(said[1], r"read: waited 0\.[2-9]\d s in its lane")       # behind the first

    def test_a_quick_request_is_not_said(self):
        self.ask({"op": "read", "gatherer": "g", "properties": {"channel": "c"}, "row": 1}, server=self.server(0))
        self.assertEqual([line for line in self.lines if " s in its lane" in line], [])

    def test_a_transaction_left_open_is_committed_and_said(self):
        os.makedirs(os.path.dirname(paths.db_path("g")), exist_ok=True)
        self.ask({"op": "measured", "gatherer": "g", "read_id": 1, "tokens": 5}, server=self.server(0))
        self.assertTrue(any("measured: " in line and "left a transaction open (committed)" in line
                            for line in self.lines), self.lines)
        other = joined(paths.db_path("g"), timeout=0.5)       # the lock let go: another writer gets it
        try:
            with other:
                other.execute("INSERT INTO t VALUES (2)")
            self.assertEqual(other.execute("SELECT count(*) FROM t").fetchone()[0], 2)
        finally:
            other.close()


class StampedTest(unittest.TestCase):
    def test_each_line_is_stamped_once_whole(self):
        from lighthouse.utils.logstamp import Stamped
        out = io.StringIO()
        s = Stamped(out)
        s.write("one ")
        s.write("line\ntwo\nthr")
        s.write("ee\n")
        lines = out.getvalue().splitlines()
        self.assertEqual([line.split(" ", 1)[1] for line in lines], ["one line", "two", "three"])
        self.assertTrue(all(line[:4].isdigit() and line[10] == "T" for line in lines))


class ScriptWarningsTest(unittest.TestCase):
    def test_a_script_s_odd_escape_is_read_with_no_warning(self):
        from lighthouse.utils.files import shell
        code = 'x = "cost \\$5"\nopen("f.txt", "w").write(x)\n'          # '\$': a SyntaxWarning to compile
        with warnings.catch_warnings():
            warnings.simplefilter("error")                              # one said would fail the test
            self.assertEqual(shell.python_changes(code, "/tmp"), [("/tmp/f.txt", [])])


if __name__ == "__main__":
    unittest.main()
