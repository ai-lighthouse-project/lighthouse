"""The changes a server's databases record for the copies other machines keep (lighthouse/core/db/changes.py; DESIGN.md
step 45, R2): a copy made from a snapshot and kept by `changes` answers is the database, row for row."""

import json
import os
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _suite_home  # noqa: E402,F401

from lighthouse.core.db import changes as C  # noqa: E402


_OPEN = []


def _open(path):
    c = sqlite3.connect(path, isolation_level=None)
    c.execute("PRAGMA journal_mode=WAL")
    _OPEN.append(c)
    return c


def _close_all():
    while _OPEN:
        _OPEN.pop().close()


def _dump(conn, skip=()):
    out = {}
    for name, sql in conn.execute("SELECT name, sql FROM sqlite_master WHERE type='table' ORDER BY name"):
        if name in C.NOT_COPIED or name in skip or name.startswith("sqlite_"):
            continue
        wr = "WITHOUT ROWID" in sql.upper()
        q = f'SELECT * FROM "{name}" ORDER BY 1, 2' if wr else f'SELECT rowid, * FROM "{name}" ORDER BY rowid'
        out[name] = conn.execute(q).fetchall()
    return out


def _views(conn):
    return sorted(r for r in conn.execute("SELECT type, name, sql FROM sqlite_master WHERE type IN ('index', 'view') "
                                          "AND name NOT LIKE 'sqlite_%'"))


SCHEMA = """
CREATE TABLE nums (id INTEGER PRIMARY KEY, v TEXT, b BLOB);
CREATE TABLE named (name TEXT PRIMARY KEY, v INTEGER NOT NULL DEFAULT 0);
CREATE TABLE loose (a TEXT, b REAL);
CREATE TABLE pairs (x TEXT, y INTEGER, z TEXT, PRIMARY KEY (x, y)) WITHOUT ROWID;
CREATE TABLE seen (id INTEGER PRIMARY KEY AUTOINCREMENT, what TEXT);
CREATE INDEX named_v ON named(v);
CREATE VIEW big AS SELECT * FROM nums WHERE id > 2;
CREATE TRIGGER named_seen AFTER INSERT ON named BEGIN INSERT INTO seen(what) VALUES (NEW.name); END;
"""

LOG = """
CREATE TABLE event_types (event_type_id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL);
CREATE TABLE events (row_id INTEGER PRIMARY KEY, event_type_id INTEGER, payload_json TEXT, tokens INTEGER,
                     text TEXT, counted INTEGER NOT NULL DEFAULT 0, p_channel TEXT);
CREATE TABLE _withdrawn (row_id INTEGER PRIMARY KEY, withdrawn_at TEXT, read_id INTEGER);
"""


class Kept(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="gx-changes-")
        self.addCleanup(lambda: __import__("shutil").rmtree(self.dir, ignore_errors=True))
        self.addCleanup(_close_all)

    def _copy(self, src, log=False):
        to = os.path.join(self.dir, "copy-%d.db" % len(os.listdir(self.dir)))
        pos = C.snapshot(src, to, log)
        cp = _open(to)
        cp.execute("BEGIN")
        C.hold(cp, pos)
        cp.execute("COMMIT")
        return cp

    def _follow(self, src, cp, log=False, limits=None):
        rounds = 0
        whole = []
        while True:
            since = dict(C.held(cp), whole=whole)
            ans = C.changes(src, since, log, *([limits] if limits else []))
            ans = json.loads(json.dumps(ans))           # (as it goes over the wire)
            self.assertFalse(ans.get("fresh"), ans)
            cp.execute("BEGIN")
            whole = C.apply(cp, ans, log)
            cp.execute("COMMIT")
            rounds += 1
            if not ans.get("more") and not whole:
                return rounds

    def test_every_kind_of_table_kept(self):
        src = _open(os.path.join(self.dir, "src.db"))
        src.executescript(SCHEMA)
        src.execute("INSERT INTO nums(v, b) VALUES ('one', x'00ff'), ('two', NULL), ('three', x'')")
        src.execute("INSERT INTO named VALUES ('a', 1), ('b', 2)")
        src.execute("INSERT INTO loose VALUES ('x', 1.5), ('y', NULL)")
        src.execute("INSERT INTO pairs VALUES ('p', 1, 'z1'), ('p', 2, 'z2')")
        self.assertEqual(C.ensure(src), ["loose", "named", "nums", "pairs", "seen"])
        self.assertEqual(C.ensure(src), [])
        cp = self._copy(src)
        self.assertEqual(_dump(cp), _dump(src))
        self.assertEqual(cp.execute("SELECT count(*) FROM sqlite_master WHERE type='trigger'").fetchone()[0], 0)
        # writes of every kind, a key changed, rows gone
        src.execute("UPDATE nums SET v = 'ONE' WHERE id = 1")
        src.execute("UPDATE nums SET id = 10 WHERE id = 2")
        src.execute("DELETE FROM nums WHERE id = 3")
        src.execute("INSERT INTO named VALUES ('c', 3)")            # (its trigger writes `seen` too)
        src.execute("UPDATE named SET name = 'aa' WHERE name = 'a'")
        src.execute("DELETE FROM loose WHERE a = 'y'")
        src.execute("UPDATE pairs SET z = 'Z' WHERE x = 'p' AND y = 1")
        src.execute("UPDATE pairs SET y = 3 WHERE x = 'p' AND y = 2")
        src.execute("INSERT INTO pairs VALUES ('q', 1, NULL)")
        self._follow(src, cp)
        self.assertEqual(_dump(cp), _dump(src))
        # the schema moves: a table, a column, an index added; a view changed
        src.execute("CREATE TABLE later (k INTEGER PRIMARY KEY, w TEXT)")
        src.execute("INSERT INTO later VALUES (1, 'before its triggers')")
        src.execute("ALTER TABLE named ADD COLUMN note TEXT DEFAULT 'n'")
        src.execute("CREATE INDEX loose_a ON loose(a)")
        src.execute("DROP VIEW big")
        src.execute("CREATE VIEW big AS SELECT * FROM nums WHERE id > 5")
        self.assertEqual(C.ensure(src), ["later"])
        src.execute("INSERT INTO later VALUES (2, 'after')")
        src.execute("UPDATE named SET note = 'set' WHERE name = 'b'")
        self._follow(src, cp)
        self.assertEqual(_dump(cp), _dump(src))
        self.assertEqual(_views(cp), _views(src))
        # a table changed beyond added columns: made again in the copy, asked for whole
        src.execute("DROP TABLE loose")
        src.execute("CREATE TABLE loose (a TEXT NOT NULL, c INTEGER)")
        C.ensure(src)
        src.execute("INSERT INTO loose VALUES ('new', 7)")
        self._follow(src, cp)
        self.assertEqual(_dump(cp), _dump(src))

    def test_the_log_followed_by_row_id_its_counts_in_place(self):
        src = _open(os.path.join(self.dir, "log.db"))
        src.executescript(LOG)
        src.execute("INSERT INTO event_types VALUES (1, 'user_message', 'now')")
        src.executemany("INSERT INTO events(event_type_id, payload_json, tokens, text, p_channel) VALUES (1, ?, 3, ?, "
                        "'c1')", [(json.dumps({"n": i}), "t%d" % i) for i in range(20)])
        C.ensure(src, log=True)
        self.assertEqual(src.execute("SELECT count(*) FROM _db_changes WHERE tbl = 'events'").fetchone()[0], 0)
        cp = self._copy(src, log=True)
        src.executemany("INSERT INTO events(event_type_id, payload_json, tokens, text, p_channel) VALUES (1, ?, 3, ?, "
                        "'c2')", [(json.dumps({"n": i}), "x" * 50) for i in range(25)])
        src.execute("UPDATE events SET tokens = 99, counted = 1 WHERE row_id IN (5, 30)")
        src.execute("INSERT INTO _withdrawn VALUES (7, 'now', 1)")
        src.execute("ALTER TABLE events ADD COLUMN p_cwd TEXT")
        src.execute("INSERT INTO events(event_type_id, payload_json, tokens, text, p_channel, p_cwd) VALUES "
                    "(1, '{}', 1, 'y', 'c3', '/w')")
        rounds = self._follow(src, cp, log=True, limits=(5, 4, 1 << 20))
        self.assertGreater(rounds, 5)                   # (paged: 4 events at most an answer)
        self.assertEqual(_dump(cp), _dump(src))
        src.execute("DELETE FROM _withdrawn WHERE row_id = 7")      # (sent again)
        self._follow(src, cp, log=True)
        self.assertEqual(_dump(cp), _dump(src))

    def test_pruned_past_a_copy_says_fresh(self):
        src = _open(os.path.join(self.dir, "src.db"))
        src.executescript(SCHEMA)
        C.ensure(src)
        cp = self._copy(src)
        for i in range(10):
            src.execute("INSERT INTO named VALUES (?, ?)", ("n%d" % i, i))
        behind = C.held(cp)["seq"]
        self.assertGreater(C.prune(src, behind), 0)                 # (what the copy has seen: pruned, it goes on)
        self.assertFalse(C.changes(src, C.held(cp)).get("fresh"))
        self._follow(src, cp)
        left = src.execute("SELECT count(*) FROM _db_changes").fetchone()[0]
        self.assertEqual(C.prune(src, None, now=10 ** 10), left)   # (past KEEP_SECONDS: pruned, seen or not)
        stale = {"seq": 1, "events": 0, "schema": 0}
        self.assertTrue(C.changes(src, stale).get("fresh"))

    def test_disabled_leaves_nothing(self):
        src = _open(os.path.join(self.dir, "src.db"))
        src.executescript(SCHEMA)
        before = sorted(src.execute("SELECT type, name, sql FROM sqlite_master").fetchall())
        C.ensure(src)
        self.assertTrue(C.recorded(src))
        self.assertTrue(C.disable(src))
        self.assertEqual(sorted(src.execute("SELECT type, name, sql FROM sqlite_master").fetchall()), before)
        self.assertFalse(C.disable(src))

    def test_copies_file(self):
        self.assertEqual(C.copies(self.dir), {})
        self.assertFalse(C.enabled(self.dir))
        with open(os.path.join(self.dir, C.COPIES_FILE), "w") as f:
            json.dump({"copies": {"i1": {"name": "vm", "machine": "vm1", "scope": {"groups": ["g"]}}}}, f)
        self.assertTrue(C.enabled(self.dir))
        self.assertEqual(C.copies(self.dir)["i1"]["name"], "vm")


if __name__ == "__main__":
    unittest.main()
