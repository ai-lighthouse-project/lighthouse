"""The database service keeping copies (DESIGN.md, step 45, R2; lighthouse/core/db/server.py's COPIES, changes.py): its
databases record what changes only while the server's copies.json lists a copy; a copy made from a snapshot sent in
pieces, then kept by `changes`, is the database row for row; a copy not listed is refused; an in-place VACUUM is
refused while copies are kept; the recording taken away once none is listed."""

import base64
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
import zlib
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.core import home as homes  # noqa: E402
from lighthouse.core.db import changes as C  # noqa: E402
from lighthouse.core.db import client as db  # noqa: E402
from lighthouse.core.db import server as db_server  # noqa: E402
from lighthouse.core.log import schema as log_schema  # noqa: E402
from lighthouse.core.log import store as log_store  # noqa: E402
from lighthouse.utils import rpc  # noqa: E402

from test_db_service import own_service  # noqa: E402


def _tables(path):
    conn = sqlite3.connect(path)
    try:
        out = {}
        for name, sql in conn.execute("SELECT name, sql FROM sqlite_master WHERE type='table' ORDER BY name"):
            if name in C.NOT_COPIED or name.startswith("sqlite_"):
                continue
            q = (f'SELECT * FROM "{name}" ORDER BY 1, 2' if "WITHOUT ROWID" in sql.upper()
                 else f'SELECT rowid, * FROM "{name}" ORDER BY rowid')
            out[name] = conn.execute(q).fetchall()
        return out
    finally:
        conn.close()


def _wait(cond, seconds=8.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.05)
    return cond()


class Base(unittest.TestCase):
    """A server's folder, its four databases, its database service; a copy fetched and followed through it."""

    def setUp(self):
        own_service(self)
        self.home = tempfile.mkdtemp(prefix="dbcopy-")
        self.addCleanup(shutil.rmtree, self.home, True)
        homes.mark_server(self.home)
        os.makedirs(os.path.join(self.home, "agents"))
        for p in (mock.patch.object(db_server, "COPIES_TICK", 0.1),):
            p.start()
            self.addCleanup(p.stop)
        self.lighthouse = os.path.join(self.home, "lighthouse.db")
        self.agents = homes.agents_db(self.home)
        self.log = homes.log_db(self.home)
        for path, sql in ((self.lighthouse, "CREATE TABLE folders (id INTEGER PRIMARY KEY, group_name TEXT, name TEXT)"),
                          (self.agents, "CREATE TABLE sessions (session_id TEXT PRIMARY KEY, group_name TEXT)")):
            c = sqlite3.connect(path)
            c.execute("PRAGMA journal_mode=WAL")
            c.execute(sql)
            c.close()
        c = sqlite3.connect(self.log, isolation_level=None)
        c.execute("PRAGMA journal_mode=WAL")
        log_schema.create(c)
        c.close()
        self.stopping = threading.Event()
        self.running = db_server.start(self.home, self.stopping)
        self.addCleanup(self.running.stop)
        self.raw = rpc.Client(self.running.path, interface="db", version="1.2")
        self.addCleanup(self.raw.close)

    def list_copy(self, *names):
        with open(os.path.join(self.home, C.COPIES_FILE), "w") as f:
            json.dump({"copies": {n: {"name": n, "machine": "vm", "scope": "whole"} for n in names}}, f)
        self.running.service.copies_rung.set()

    def recorded(self, path):
        c = sqlite3.connect(path)
        try:
            return C.recorded(c)
        finally:
            c.close()

    def fetch(self, db_path, copy, to):
        snap = self.raw.call("snapshot", {"db": db_path, "copy": copy})
        with open(to, "wb") as f:
            offset = 0
            while True:
                p = self.raw.call("piece", {"name": snap["name"], "offset": offset, "size": 1000})
                f.write(zlib.decompress(base64.b64decode(p["data"])))
                offset += p["size"]
                if p["end"]:
                    break
        self.raw.call("release", {"name": snap["name"]})
        self.assertFalse(os.listdir(os.path.join(self.home, "run", db_server.COPIES_RUN)))
        cp = sqlite3.connect(to, isolation_level=None)
        self.addCleanup(cp.close)
        cp.execute("BEGIN")
        C.hold(cp, snap["position"])
        cp.execute("COMMIT")
        return cp

    def follow(self, db_path, copy, cp):
        whole = []
        while True:
            got = self.raw.call("changes", {"db": db_path, "copy": copy, "since": dict(C.held(cp), whole=whole)})
            ans = json.loads(zlib.decompress(base64.b64decode(got["z"])))
            self.assertFalse(ans.get("fresh"), ans)
            cp.execute("BEGIN")
            whole = C.apply(cp, ans, log=db_path.endswith("log.db"))
            cp.execute("COMMIT")
            if not ans.get("more") and not whole:
                return



class Copies(Base):
    def test_nothing_recorded_until_a_copy_is_listed_and_then_kept(self):
        time.sleep(0.3)
        for p in (self.lighthouse, self.agents, self.log):
            self.assertFalse(self.recorded(p), p)
        with self.assertRaises(rpc.Refused):
            self.raw.call("changes", {"db": self.lighthouse, "copy": "vm1", "since": {}})
        self.list_copy("vm1")
        self.assertTrue(_wait(lambda: all(self.recorded(p) for p in (self.lighthouse, self.agents, self.log))))
        # written through the service, and by a process of its own on the file
        w = db.connect(self.lighthouse, isolation_level=None)
        self.addCleanup(w.close)
        w.execute("INSERT INTO folders(group_name, name) VALUES ('g1', 'a'), ('g2', 'b')")
        cp = self.fetch(self.lighthouse, "vm1", os.path.join(tempfile.mkdtemp(dir=self.home), "g.db"))
        self.assertEqual(_tables(cp_path := cp.execute("PRAGMA database_list").fetchone()[2]), _tables(self.lighthouse))
        w.execute("UPDATE folders SET name = 'A' WHERE name = 'a'")
        w.execute("DELETE FROM folders WHERE name = 'b'")
        own = sqlite3.connect(self.lighthouse, isolation_level=None)
        own.execute("INSERT INTO folders(name) VALUES ('by another process')")
        own.execute("CREATE TABLE later (k TEXT PRIMARY KEY, v)")
        own.close()
        self.assertTrue(_wait(lambda: "later" in self._triggered(self.lighthouse)))    # (seen as the schema moved)
        w.execute("INSERT INTO later VALUES ('x', 1)")
        self.follow(self.lighthouse, "vm1", cp)
        self.assertEqual(_tables(cp_path), _tables(self.lighthouse))

    def _triggered(self, path):
        c = sqlite3.connect(path)
        try:
            return {r[0] for r in c.execute("SELECT tbl_name FROM sqlite_master WHERE type='trigger'")}
        finally:
            c.close()

    def test_the_log_copied_and_followed(self):
        self.list_copy("vm1")
        self.assertTrue(_wait(lambda: self.recorded(self.log)))
        c = sqlite3.connect(self.log, isolation_level=None)
        self.addCleanup(c.close)
        c.execute("INSERT INTO event_types(name, created_at) VALUES ('user_message', 'now')")
        for i in range(30):
            c.execute("INSERT INTO events(inserted_at, event_type_id, payload_json, tokens, text) VALUES "
                      "('now', 1, ?, 1, ?)", (json.dumps({"i": i}), f"text {i}"))
        cp = self.fetch(self.log, "vm1", os.path.join(tempfile.mkdtemp(dir=self.home), "log.db"))
        for i in range(30, 40):
            c.execute("INSERT INTO events(inserted_at, event_type_id, payload_json, tokens, text) VALUES "
                      "('now', 1, ?, 1, ?)", (json.dumps({"i": i}), f"text {i}"))
        c.execute("UPDATE events SET tokens = 7, counted = 1 WHERE row_id IN (3, 33)")
        # the log's withdraw counts its own rows, not what the recording's triggers write
        self.assertEqual(log_store.withdraw(c, [4, 5, 5, 999]), 2)
        self.assertEqual(log_store.withdraw(c, [4]), 0)
        self.follow(self.log, "vm1", cp)
        self.assertEqual(_tables(cp.execute("PRAGMA database_list").fetchone()[2]), _tables(self.log))

    def test_a_copy_not_listed_refused_and_vacuum_refused_while_kept(self):
        self.list_copy("vm1")
        self.assertTrue(_wait(lambda: self.recorded(self.lighthouse)))
        with self.assertRaises(rpc.Refused) as e:
            self.raw.call("snapshot", {"db": self.lighthouse, "copy": "someone-else"})
        self.assertIn("server add --on", e.exception.message)
        w = db.connect(self.lighthouse, isolation_level=None)
        self.addCleanup(w.close)
        with self.assertRaises(sqlite3.OperationalError) as e2:
            w.execute("VACUUM")
        self.assertIn("in-place VACUUM is refused", str(e2.exception))
        into = os.path.join(self.home, "vacuumed.db")
        w.execute("VACUUM INTO ?", (into,))
        self.assertTrue(os.path.exists(into))

    def test_recording_taken_away_once_no_copy_is_listed(self):
        before = {p: self._schema(p) for p in (self.lighthouse, self.agents, self.log)}
        self.list_copy("vm1")
        self.assertTrue(_wait(lambda: all(self.recorded(p) for p in before)))
        os.unlink(os.path.join(self.home, C.COPIES_FILE))
        self.running.service.copies_rung.set()
        self.assertTrue(_wait(lambda: not any(self.recorded(p) for p in before)))
        self.assertEqual({p: self._schema(p) for p in before}, before)

    def _schema(self, path):
        c = sqlite3.connect(path)
        try:
            return sorted(r for r in c.execute("SELECT type, name, sql FROM sqlite_master")
                          if not r[1].startswith(("sqlite_", "_db_service_commits")))
        finally:
            c.close()


CONTEXT = """
CREATE TABLE _builds (build_id INTEGER PRIMARY KEY, channel_key TEXT, status TEXT);
CREATE TABLE cleaned_messages (row_id INTEGER PRIMARY KEY, text TEXT, build_id INTEGER);
CREATE TABLE _contexts (context_id INTEGER PRIMARY KEY, key TEXT);
CREATE TABLE _stays (context_id INTEGER, position INTEGER, row_id INTEGER);
CREATE TABLE _preambles (preamble_id INTEGER PRIMARY KEY, name TEXT, text TEXT);
CREATE TABLE _reads (read_id INTEGER PRIMARY KEY, row_id INTEGER, preamble_json TEXT, p_channel TEXT);
CREATE TABLE _polls (name TEXT PRIMARY KEY, last_row INTEGER);
CREATE TABLE _migrated (name TEXT PRIMARY KEY, at TEXT);
CREATE TABLE unclassified (x TEXT);
"""


class ByGroup(Base):
    """A copy by group (scope.py): the copy's groups' channels' rows alone -- a channel by its latest group record,
    else its session's group; a joining one's history sent; one leaving, or the scope changed: a fresh copy."""

    def setUp(self):
        super().setUp()
        self.context = homes.context_db(self.home)
        c = sqlite3.connect(self.context)
        c.executescript(CONTEXT)
        c.close()
        self.ag = sqlite3.connect(self.agents, isolation_level=None)
        self.addCleanup(self.ag.close)
        self.ag.executemany("INSERT INTO sessions VALUES (?, ?)", [("a", "g1"), ("b", "g2"), ("c", "g1")])
        self.lg = sqlite3.connect(self.log, isolation_level=None)
        self.addCleanup(self.lg.close)
        for t in ("group", "user_message", "app_opened", "app_call"):
            self.lg.execute("INSERT INTO event_types(name, created_at) VALUES (?, 'now')", (t,))
        log_schema_declare(self.lg, "channel")
        log_schema_declare(self.lg, "instance")
        self.group("a", "g1")
        self.group("b", "g2")                           # (c: none -- its session's group, g1)
        for ch in "abc":
            self.say(ch, f"secret of {ch} one")
        self.event("app_opened", None, "an app opened", {"instance": {"id": "i1", "gatherer": "g1"}}, instance="i1")
        self.event("app_opened", None, "an app of g2's: never copied by group", {"instance": {"id": "i2", "gatherer": "g2"}},
                   instance="i2")
        self.event("app_call", None, "a call with nobody's channel: never copied by group")
        self.cx = sqlite3.connect(self.context, isolation_level=None)
        self.addCleanup(self.cx.close)
        self.cx.executemany("INSERT INTO _builds VALUES (?, ?, 'done')", [(1, "a"), (2, "b")])
        self.cx.executemany("INSERT INTO cleaned_messages VALUES (?, ?, ?)", [(1, "clean a", 1), (2, "clean b", 2)])
        self.cx.executemany("INSERT INTO _contexts VALUES (?, ?)", [(1, '{"channel":"a"}'), (2, '{"channel":"b"}')])
        self.cx.executemany("INSERT INTO _stays VALUES (?, 0, ?)", [(1, 1), (2, 2)])
        self.cx.executemany("INSERT INTO _preambles VALUES (?, 'system', ?)",
                            [(1, "preamble of a"), (2, "preamble of bee"), (3, "preamble shared")])
        self.cx.executemany("INSERT INTO _reads VALUES (?, 1, ?, ?)", [(1, "[1, 3]", "a"), (2, "[2]", "b")])
        self.cx.executemany("INSERT INTO _polls VALUES (?, 1)", [('file_changes:/w {"channel": "a"}',),
                                                                ('file_changes:/w {"channel": "b"}',), ("plain",)])
        self.cx.execute("INSERT INTO unclassified VALUES ('nobody says')")
        self.list_copy_scoped("vm1", ["g1"])
        self.assertTrue(_wait(lambda: all(self.recorded(p) for p in (self.log, self.context, self.agents))))

    def list_copy_scoped(self, name, groups):
        with open(os.path.join(self.home, C.COPIES_FILE), "w") as f:
            json.dump({"copies": {name: {"name": name, "machine": "vm", "scope": {"groups": groups}}}}, f)
        self.running.service.copies_rung.set()

    def event(self, kind, ch, text, payload=None, instance=None):
        tid = self.lg.execute("SELECT event_type_id FROM event_types WHERE name = ?", (kind,)).fetchone()[0]
        self.lg.execute("INSERT INTO events(inserted_at, event_type_id, payload_json, tokens, text, p_channel"
                        + (", p_instance" if instance else "") + ") VALUES ('now', ?, ?, 1, ?, ?"
                        + (", ?" if instance else "") + ")",
                        (tid, json.dumps(payload or {}), text, ch) + ((instance,) if instance else ()))

    def group(self, ch, g):
        self.event("group", ch, None, {"group": g})

    def say(self, ch, text):
        self.event("user_message", ch, text)

    def copies(self):
        self.cp = {}
        for path in (self.log, self.context, self.agents, self.lighthouse):
            self.cp[path] = self.fetch(path, "vm1", os.path.join(tempfile.mkdtemp(dir=self.home),
                                                                 os.path.basename(path)))

    def follow_all(self):
        for path, cp in self.cp.items():
            self.follow(path, "vm1", cp)

    def texts(self, path):
        cp = self.cp[path]
        return sorted(r[0] for r in cp.execute("SELECT text FROM events WHERE text IS NOT NULL"))

    def bytes_of(self, path):
        name = self.cp[path].execute("PRAGMA database_list").fetchone()[2]
        self.cp[path].execute("PRAGMA wal_checkpoint(TRUNCATE)")
        with open(name, "rb") as f:
            return f.read()

    def test_only_its_groups_channels_and_a_joining_one_s_history(self):
        self.copies()
        self.assertEqual(self.texts(self.log), ["an app opened", "secret of a one", "secret of c one"])
        for path in self.cp:
            for needle in (b"secret of b", b"preamble of bee", b"clean b"):
                data = self.bytes_of(path)
                at = data.find(needle)
                self.assertEqual(at, -1, f"{needle!r} in {path}'s copy: {data[max(0, at - 80):at + 40]!r}")
        cx = self.cp[self.context]
        self.assertEqual([r[0] for r in cx.execute("SELECT text FROM cleaned_messages")], ["clean a"])
        self.assertEqual([r[0] for r in cx.execute("SELECT preamble_id FROM _preambles ORDER BY 1")], [1, 3])
        self.assertEqual(sorted(r[0] for r in cx.execute("SELECT name FROM _polls")),
                         ['file_changes:/w {"channel": "a"}'])                # (a mark of no channel's: none)
        self.assertEqual(cx.execute("SELECT count(*) FROM unclassified").fetchone()[0], 0)   # (no rule: sent empty)
        self.assertEqual(sorted(r[0] for r in self.cp[self.agents].execute("SELECT session_id FROM sessions")),
                         ["a", "c"])
        # followed: b's never, a's always; a read of a's refers to a preamble only b's read had
        self.say("a", "secret of a two")
        self.say("b", "secret of b two")
        self.cx.execute("INSERT INTO _reads VALUES (3, 1, '[2]', 'a')")
        self.follow_all()
        self.assertEqual(self.texts(self.log), ["an app opened", "secret of a one", "secret of a two",
                                                "secret of c one"])
        self.assertEqual([r[0] for r in cx.execute("SELECT preamble_id FROM _preambles ORDER BY 1")], [1, 2, 3])
        # b joins g1: its history sent with the next answer
        self.group("b", "g1")
        self.follow_all()
        self.assertIn("secret of b one", self.texts(self.log))
        self.assertIn("secret of b two", self.texts(self.log))
        self.assertEqual(sorted(r[0] for r in cx.execute("SELECT text FROM cleaned_messages")), ["clean a", "clean b"])
        self.assertEqual(sorted(r[0] for r in self.cp[self.agents].execute("SELECT session_id FROM sessions")),
                         ["a", "b", "c"])

    def test_discard_receipts_follow_only_their_effective_group(self):
        self.ag.execute("CREATE TABLE session_discards "
                        "(receipt TEXT PRIMARY KEY, session_id TEXT, instance TEXT, group_name TEXT)")
        stmt = "INSERT INTO session_discards VALUES (?,?,?,?)"
        for ch, group in (("gone-a", "g1"), ("gone-b", "g2"), ("moved", "g2")):
            self.group(ch, group)
        self.ag.executemany(stmt, [("a-first", "gone-a", "vm1", "g1"), ("b-first", "gone-b", "vm2", "g2"),
                                   ("stale", "moved", "vm1", "g1")])
        self.copies()

        def receipts(conn):
            return [r[0] for r in conn.execute("SELECT receipt FROM session_discards ORDER BY receipt")]

        self.assertEqual(receipts(self.cp[self.agents]), ["a-first"])
        self.group("gone-a2", "g1")
        self.group("gone-b2", "g2")
        self.ag.executemany(stmt, [("a-next", "gone-a2", "vm1", "g1"), ("b-next", "gone-b2", "vm2", "g2")])
        self.follow_all()
        self.assertEqual(receipts(self.cp[self.agents]), ["a-first", "a-next"])
        self.list_copy_scoped("vm1", ["g2"])
        fresh = self.raw.call("changes", {"db": self.agents, "copy": "vm1", "since": C.held(self.cp[self.agents]),
                                          "compress": False})
        self.assertTrue(fresh["fresh"], fresh)
        self.copies()
        self.assertEqual(receipts(self.cp[self.agents]), ["b-first", "b-next"])

    def test_a_channel_leaving_or_the_scope_changed_starts_the_copy_again(self):
        self.copies()
        self.group("a", "g2")
        got = self.raw.call("changes", {"db": self.log, "copy": "vm1", "since": C.held(self.cp[self.log]),
                                        "compress": False})
        self.assertTrue(got["fresh"], got)
        self.assertIn("left the copy's groups", got["why"])
        self.list_copy_scoped("vm1", ["g1", "g2"])
        got = self.raw.call("changes", {"db": self.lighthouse, "copy": "vm1", "since": C.held(self.cp[self.lighthouse]),
                                        "compress": False})
        self.assertTrue(got["fresh"], got)
        self.assertIn("scope changed", got["why"])

    def test_no_scope_said_is_nothing_of_anyone_s(self):
        with open(os.path.join(self.home, C.COPIES_FILE), "w") as f:
            json.dump({"copies": {"vm1": {"name": "vm1"}}}, f)
        self.copies()
        self.assertEqual(self.texts(self.log), [])                  # (not even the list's: no group is its)


def log_schema_declare(conn, name):
    """A property column, as the log service's `declare` adds one (p_<name>)."""
    have = {r[1] for r in conn.execute("PRAGMA table_info(events)")}
    if f"p_{name}" not in have:
        conn.execute(f"ALTER TABLE events ADD COLUMN p_{name} TEXT")


if __name__ == "__main__":
    unittest.main()
