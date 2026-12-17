"""The read log as the platform sums it (lighthouse/agents/knowledge/history/reads.py's `sent_by_read`): each read's tokens
from the stays are its items added up, and they are the same before and after a file from before stays is moved to them
as the context side opens it. The context side's own tests of the read log and of that move are
tests/context/test_read_log.py."""
import os
import random
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.context.store import connection, paths, schema  # noqa: E402
from lighthouse.agents.context.store import operations as store  # noqa: E402
from lighthouse.agents.context.interface import Ref  # noqa: E402


class Count:
    def count(self, text):
        return len(text)


TOK = Count()
A, B = {"channel": "a", "cwd": "/w"}, {"channel": "b", "cwd": "/w"}

# How a file from before stays logged a read: its row, then one row per item, in order, in `_read_items` the table.
OLD_READ = ("INSERT INTO _reads (read_at, row_id, manager, p_channel, p_cwd) VALUES ('2026-10-01T00:00:00+00:00', 1, 'old', ?, ?)")
OLD_ITEM = "INSERT INTO _read_items (read_id, position, row_id, made_id) VALUES (?, ?, ?, ?)"
OLD_TABLE = """CREATE TABLE _read_items (read_id INTEGER NOT NULL, position INTEGER NOT NULL, row_id INTEGER,
    made_id INTEGER, PRIMARY KEY (read_id, position), CHECK ((row_id IS NULL) != (made_id IS NULL)))"""


def refs(items):
    return [Ref(row_id=v) if k == "r" else Ref(made_id=v) for k, v in items]


def pairs(items):
    return [(v, None) if k == "r" else (None, v) for k, v in items]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = paths.TRACE_DIR
        paths.TRACE_DIR = os.path.join(self.tmp.name, "groups")
        self.conn = connection.connect("g")
        schema.add_properties(self.conn, ["channel", "cwd"])

    def tearDown(self):
        self.conn.close()
        paths.TRACE_DIR = self.saved
        self.tmp.cleanup()

    def log(self, props, items):
        return store.record_read(self.conn, props, refs(items), manager="t")


class PlatformTest(Base):
    def test_each_read_s_sum_from_the_stays_is_its_items_added_up(self):
        from lighthouse.agents import log as agent_log
        from lighthouse.agents.knowledge.history import reads as view_reads
        rng, sizes, logged, items = random.Random(5), {}, {}, []
        made = [store.make_item(self.conn, "x" * n, TOK, name="n", source=str(n)) for n in range(1, 12)]
        sizes = dict(self.conn.execute("SELECT made_id, tokens FROM _made_items"))
        for _ in range(150):
            props = rng.choice([A, {"channel": "a", "cwd": "/other"}])     # one channel, two contexts
            items = (items + [("m", rng.choice(made))]) if rng.random() < 0.7 else \
                [("m", rng.choice(made))] + items[rng.randint(0, len(items)):]
            logged[self.log(props, items)] = sum(sizes[v] for _, v in items)
        tables = agent_log.tables(self.conn)
        self.assertEqual(view_reads.sent_by_read(self.conn, "a", tables), logged)                     # the running sum
        self.assertEqual(view_reads.sent_by_read(self.conn, "a", tables - {"_stays"}), logged)   # each read's items listed
        self.assertEqual(view_reads.sent_by_read(self.conn, "b", tables), {})


class MoveTest(Base):
    def test_the_platform_s_sums_are_the_same_before_and_after_the_move(self):
        from lighthouse.agents import log as agent_log
        from lighthouse.agents.knowledge.history import reads as view_reads
        made = [store.make_item(self.conn, "x" * n, TOK, name="n", source=str(n)) for n in range(1, 10)]
        sizes = dict(self.conn.execute("SELECT made_id, tokens FROM _made_items"))
        self.conn.executescript("DROP VIEW _read_items; " + OLD_TABLE)          # a file from before stays
        rng, sums, last = random.Random(11), {"a": {}, "b": {}}, {"a": [], "b": []}
        for _ in range(80):
            props = rng.choice([A, B])
            items = list(last[props["channel"]])
            items = (items + [("m", rng.choice(made))]) if rng.random() < 0.7 else \
                [("m", rng.choice(made))] + items[rng.randint(0, len(items)):]
            last[props["channel"]] = items
            with self.conn:
                read_id = self.conn.execute(OLD_READ, (props["channel"], props["cwd"])).lastrowid
                self.conn.executemany(OLD_ITEM, [(read_id, i, r, m) for i, (r, m) in enumerate(pairs(items))])
            sums[props["channel"]][read_id] = sum(sizes[v] for _, v in items)
        for channel in ("a", "b"):                        # the platform's sums before the move ...
            self.assertEqual(view_reads.sent_by_read(self.conn, channel, agent_log.tables(self.conn)), sums[channel])
        self.conn.close()
        self.conn = connection.connect("g")                   # ... and once the context side has opened it
        self.assertEqual(self.conn.execute("SELECT type FROM sqlite_master WHERE name = '_read_items'").fetchone(),
                         ("view",))
        for channel in ("a", "b"):
            self.assertEqual(view_reads.sent_by_read(self.conn, channel, agent_log.tables(self.conn)), sums[channel])


if __name__ == "__main__":
    unittest.main()
