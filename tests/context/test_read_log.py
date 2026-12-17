"""The read log as stays, and made items kept once (lighthouse/agents/context/store/schema.py, reads.py): every read's
items come back exactly as they were logged, while a read that extends the one before adds rows only for what it adds;
a new file keeps its read log as stays from the start, and a file from before stays, one row per item of every read, is
moved to them as it is opened, each read's items as they were."""
import os
import random
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.context.store import connection, paths, schema  # noqa: E402
from lighthouse.agents.context.store import operations as store  # noqa: E402
from lighthouse.agents.context.interface import Ref  # noqa: E402
from lighthouse.core.log import store as events_store  # noqa: E402


class Count:
    def count(self, text):
        return len(text)


TOK = Count()
A, B = {"channel": "a", "cwd": "/w"}, {"channel": "b", "cwd": "/w"}

# How a file from before stays logged a read: its row, then one row per item, in order, in `_read_items` the table.
OLD_READ = ("INSERT INTO _reads (read_at, row_id, manager, p_channel, p_cwd) VALUES ('2026-10-01T00:00:00+00:00', 1, ?, ?, ?)")
OLD_ITEM = "INSERT INTO _read_items (read_id, position, row_id, made_id) VALUES (?, ?, ?, ?)"
#: `_read_items` as a file from before stays kept it.
OLD_TABLE = """CREATE TABLE _read_items (
    read_id     INTEGER NOT NULL,
    position    INTEGER NOT NULL,
    row_id      INTEGER,
    made_id     INTEGER,
    PRIMARY KEY (read_id, position),
    CHECK ((row_id IS NULL) != (made_id IS NULL))
);
CREATE INDEX _read_items_row ON _read_items (row_id);"""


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

    def items(self, read_id, conn=None):
        """A read's items through the view, as SQL by hand reads them."""
        return (conn or self.conn).execute("SELECT row_id, made_id FROM _read_items WHERE read_id = ? ORDER BY position",
                                           (read_id,)).fetchall()

    def check(self, logged, conn=None):
        for read_id, want in logged.items():
            self.assertEqual(self.items(read_id, conn), want, read_id)
            self.assertEqual(store.read_items(conn or self.conn, read_id), want, read_id)

    def stays(self):
        return self.conn.execute("SELECT count(*) FROM _stays").fetchone()[0]

    def kinds(self, conn=None):
        return dict((conn or self.conn).execute("SELECT name, type FROM sqlite_master WHERE name IN "
                                                "('_read_items', '_stays', '_contexts', '_reads_context', "
                                                "'_read_items_row', '_made_folded')"))


class LogTest(Base):
    def test_a_read_that_extends_the_last_adds_rows_only_for_what_it_adds(self):
        logged = {}
        for n in (5, 7, 8):
            items = [("r", i) for i in range(1, n + 1)]
            logged[self.log(A, items)] = pairs(items)
        self.check(logged)
        self.assertEqual(self.stays(), 8)

    def test_from_the_first_difference_a_read_has_stays_of_its_own(self):
        logged = {self.log(A, [("r", 1), ("r", 2), ("r", 3)]): [(1, None), (2, None), (3, None)]}
        logged[self.log(A, [("m", 9), ("r", 2), ("r", 3), ("r", 4)])] = [(None, 9), (2, None), (3, None), (4, None)]
        logged[self.log(A, [("m", 9), ("r", 2)])] = [(None, 9), (2, None)]                   # shorter: the rest end
        logged[self.log(A, [("m", 9), ("r", 2), ("r", 3)])] = [(None, 9), (2, None), (3, None)]   # 3 comes back
        self.check(logged)
        self.assertEqual(self.stays(), 3 + 4 + 1)

    def test_a_context_is_the_reads_with_the_same_properties(self):
        logged = {}
        for i in range(1, 5):
            for props in (A, B, {"channel": "a", "cwd": "/elsewhere"}):
                items = [("r", props["channel"] == "a" and 100 or 200)] + [("r", j) for j in range(1, i + 1)]
                logged[self.log(props, items)] = pairs(items)
        self.check(logged)
        self.assertEqual(self.conn.execute("SELECT count(*) FROM _contexts").fetchone()[0], 3)
        self.assertEqual(self.stays(), 3 * 5)

    def test_any_sequence_comes_back_exactly(self):
        rng, logged, last = random.Random(7), {}, {}
        for _ in range(300):
            props = rng.choice([A, B])
            items = list(last.get(props["channel"], []))
            roll = rng.random()
            if roll < 0.6:
                items += [rng.choice([("r", rng.randint(1, 50)), ("m", rng.randint(1, 9))]) for _ in range(rng.randint(1, 3))]
            elif roll < 0.8 and items:
                items = items[:rng.randint(0, len(items))] + [("m", rng.randint(1, 9))]
            else:
                items = [("m", 1)] + items[rng.randint(0, len(items)):]
            if not items:
                items = [("r", 1)]
            last[props["channel"]] = items
            logged[self.log(props, items)] = pairs(items)
        self.check(logged)
        self.assertLess(self.stays(), sum(len(v) for v in logged.values()) / 3)

    def test_a_property_added_later_leaves_each_context_as_it_was(self):
        first = self.log(A, [("r", 1)])
        schema.add_properties(self.conn, ["lane"])
        second = self.log(A, [("r", 1), ("r", 2)])
        self.check({first: [(1, None)], second: [(1, None), (2, None)]})
        self.assertEqual(self.stays(), 2)                                  # the same context: extended
        self.assertEqual(len({c for (c,) in self.conn.execute("SELECT context_id FROM _reads")}), 1)

    def test_a_property_declared_since_is_followed_and_each_table_s_columns_asked_once(self):
        """Before a read or a made item is recorded, the context side's tables are checked for a column for each of the
        log's properties (`_given`): one look at each table, whatever the properties -- a context's build records many
        items, and looking once for each property of each item made the build of a long one ~10% slower."""
        schema.add_properties(self.conn, ["lane", "run", "task"])
        asked = []
        self.conn.set_trace_callback(asked.append)
        self.log(A, [("r", 1)])
        store.make_item(self.conn, {"text": "what came before"}, TOK, properties=A, name="summary")
        self.conn.set_trace_callback(None)
        looks = [s for s in asked if "main.table_info" in s]                # (the context side's own tables)
        self.assertEqual(len(looks), 2 * len(schema.CONTEXT_PROPERTY_TABLES), looks)    # each table once, each time
        events_store.add_properties(self.conn, ["mood"])          # declared in the log alone, as by another process
        self.log(B, [("r", 2)])                                   # followed first, then recorded
        for table in schema.CONTEXT_PROPERTY_TABLES:
            self.assertIn("p_mood", {c[1] for c in self.conn.execute(f"PRAGMA main.table_info({table})")}, table)

    def test_last_read_gives_the_latest_read_s_items(self):
        self.log(A, [("r", 1), ("r", 2)])
        self.log(B, [("r", 5)])
        self.log(A, [("r", 1), ("r", 2), ("m", 3)])
        self.assertEqual(store.last_read(self.conn, {"channel": "a"})["refs"], refs([("r", 1), ("r", 2), ("m", 3)]))
        self.assertEqual(store.last_read(self.conn, {"channel": "b"})["refs"], refs([("r", 5)]))


class MadeTest(Base):
    def test_an_item_made_again_is_the_one_stored(self):
        one = store.make_item(self.conn, {"t": "x"}, TOK, properties={"channel": "a"}, name="n", source="s")
        self.assertEqual(store.make_item(self.conn, {"t": "x"}, TOK, properties={"channel": "b"}, name="n", source="s"), one)
        self.assertNotEqual(store.make_item(self.conn, {"t": "x"}, TOK, name="n", source="other"), one)
        self.assertNotEqual(store.make_item(self.conn, {"t": "x"}, TOK, name="other", source="s"), one)
        self.assertNotEqual(store.make_item(self.conn, {"t": "y"}, TOK, name="n", source="s"), one)
        self.assertEqual(self.conn.execute("SELECT p_channel FROM _made_items WHERE made_id = ?", (one,)).fetchone(),
                         ("a",))                                          # as it was first made
        self.assertEqual(self.conn.execute("SELECT count(*) FROM _made_items").fetchone()[0], 4)


class FreshTest(Base):
    def test_a_new_file_keeps_its_read_log_as_stays_from_the_start(self):
        self.assertEqual(self.kinds(), {"_read_items": "view", "_stays": "table", "_contexts": "table",
                                        "_reads_context": "trigger"})
        read_id = self.log(A, [("r", 1), ("m", 2)])
        self.assertEqual(self.stays(), 2)
        self.check({read_id: [(1, None), (None, 2)]})

    def test_opening_it_again_changes_nothing(self):
        schema_version = self.conn.execute("PRAGMA schema_version").fetchone()[0]
        self.log(A, [("r", 1)])
        again = connection.connect("g")
        self.addCleanup(again.close)
        self.assertEqual(again.execute("PRAGMA schema_version").fetchone()[0], schema_version)


class OldFileTest(Base):
    """A file from before stays: `_read_items` a table, one row per item of every read -- reads in two contexts, some
    extending the one before, some not, some empty, some cut off (a gap: no items) -- moved to stays as it is opened."""

    def setUp(self):
        super().setUp()
        self.conn.executescript("DROP VIEW _read_items; " + OLD_TABLE)
        self.expected = {}                                   # read -> [(row, made)]
        rng, last = random.Random(11), {"a": [], "b": []}
        for _ in range(150):
            props = rng.choice([A, B])
            items, roll = list(last[props["channel"]]), rng.random()
            if roll < 0.1:
                self.expected[self.old_log(props, None)] = []          # a gap
                continue
            if roll < 0.6:
                items += [rng.choice([("r", rng.randint(1, 50)), ("m", rng.randint(1, 9))]) for _ in range(rng.randint(1, 3))]
            elif roll < 0.8:
                items = items[:rng.randint(0, len(items))] + [("m", rng.randint(1, 9))]
            elif roll < 0.85:
                items = []                                             # a read that returned nothing
            else:
                items = [("m", 1)] + items[rng.randint(0, len(items)):]
            last[props["channel"]] = items
            self.expected[self.old_log(props, items)] = pairs(items)
        with self.conn:                                      # some logged before reads had contexts
            self.conn.execute("UPDATE _reads SET context_id = NULL WHERE read_id % 3 = 0")
        self.rows = self.conn.execute("SELECT count(*) FROM _read_items").fetchone()[0]
        self.conn.close()

    def old_log(self, props, items):
        """A read logged as before stays: `items` None for a gap (record_gap's row, no item)."""
        with self.conn:
            read_id = self.conn.execute(OLD_READ, (store.GAP if items is None else "old", props["channel"],
                                                   props["cwd"])).lastrowid
            self.conn.executemany(OLD_ITEM, [(read_id, i, r, m) for i, (r, m) in enumerate(pairs(items or []))])
        return read_id

    def open(self):
        self.conn = connection.connect("g")
        return self.conn

    def test_moved_to_stays_as_it_is_opened_every_read_s_items_as_they_were(self):
        self.open()
        self.assertEqual(self.kinds(), {"_read_items": "view", "_stays": "table", "_contexts": "table",
                                        "_reads_context": "trigger"})
        self.check({r: want for r, want in self.expected.items()
                    if self.conn.execute("SELECT manager FROM _reads WHERE read_id = ?", (r,)).fetchone()[0] != store.GAP})
        self.assertLess(self.stays(), self.rows / 3)

    def test_as_if_each_read_had_been_logged_as_stays(self):
        """The stays it is moved to are those record_read and record_gap would have logged, read after read."""
        self.open()
        moved = self.conn.execute("SELECT context_id, position, row_id, made_id, from_read, to_read FROM _stays "
                                  "ORDER BY context_id, from_read, position").fetchall()
        reads = self.conn.execute("SELECT read_id, manager, p_channel, p_cwd FROM _reads ORDER BY read_id").fetchall()
        self.conn.close()
        paths.TRACE_DIR = os.path.join(self.tmp.name, "logged", "groups")
        self.conn = connection.connect("g")
        schema.add_properties(self.conn, ["channel", "cwd"])
        for read_id, manager, channel, cwd in reads:
            props = {"channel": channel, "cwd": cwd}
            got = store.record_gap(self.conn, props) if manager == store.GAP else self.log(props, [
                ("r", r) if r is not None else ("m", m) for r, m in self.expected[read_id]])
            self.assertEqual(got, read_id)
        self.assertEqual(self.conn.execute("SELECT context_id, position, row_id, made_id, from_read, to_read FROM _stays "
                                           "ORDER BY context_id, from_read, position").fetchall(), moved)

    def test_a_read_after_carries_on_from_its_context_s_last(self):
        self.open()
        last = store.last_read(self.conn, A)
        more = [(r.row_id, r.made_id) for r in last["refs"]] + [(99, None)]
        before = self.stays()
        read_id = store.record_read(self.conn, A, [Ref(r, m) for r, m in more], manager="t")
        self.assertEqual(store.read_items(self.conn, read_id), more)
        self.assertEqual(self.stays(), before + 1)                            # only what it adds

    def test_moved_once(self):
        self.open()
        schema_version = self.conn.execute("PRAGMA schema_version").fetchone()[0]
        stays = self.stays()
        again = connection.connect("g")
        self.addCleanup(again.close)
        self.assertEqual(again.execute("PRAGMA schema_version").fetchone()[0], schema_version)
        self.assertEqual(self.stays(), stays)
        with schema.writing(self.conn):
            schema.to_stays(self.conn)                       # another process found it moved first: nothing to do
        self.assertEqual(self.stays(), stays)


if __name__ == "__main__":
    unittest.main()
