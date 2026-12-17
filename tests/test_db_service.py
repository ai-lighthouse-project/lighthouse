"""The database service (DESIGN.md, step 38; lighthouse/core/db/): the Python client read and written as sqlite3's
connections are; the write lock taken in turn; an idle write transaction rolled back only where it should be; a write
never applied twice when its answer is lost (the service killed between a commit and its answer); the client told
plainly while the service is down, and working again once it is back; processes that open the files themselves beside
it; a client that hangs up mid-transaction; the change feed. The platform's client: lighthouse/platform/test/
db_client.test.ts."""

import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.core import home as homes  # noqa: E402
from lighthouse.core.clients import log as log_client  # noqa: E402
from lighthouse.core.db import client as db  # noqa: E402
from lighthouse.core.db import server as db_server  # noqa: E402
from lighthouse.utils import rpc  # noqa: E402


def _env(extra=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("LIGHTHOUSE_", "AG_")) and k != "PYTHONPATH"}
    env["PYTHONPATH"] = ROOT
    env.update(extra or {})
    return env


def own_service(test):
    """`test`'s clients find the service by its home, as a home's processes do -- not the suite's (_suite_home/db.py),
    which LIGHTHOUSE_DB_SOCKET names for the rest of the suite."""
    patch = mock.patch.dict(os.environ)
    patch.start()
    test.addCleanup(patch.stop)
    os.environ.pop(db.ENV, None)


def start_service(home, extra=None):
    """The home's log service, and with it the database service, in a process of its own."""
    log = open(os.path.join(home, f"service-{time.monotonic_ns()}.log"), "w")
    p = subprocess.Popen([sys.executable, "-P", "-m", "lighthouse.core.log.service", "--home", home], cwd=ROOT,
                         env=_env(extra), stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
    if not db.wait_for(homes.db_socket(home), 15):
        p.kill()
        raise RuntimeError("no database service")
    return p


class InProcess(unittest.TestCase):
    """The service in this process (its rules patched where a test needs them short), its clients over its socket."""

    def setUp(self):
        own_service(self)
        self.home = tempfile.mkdtemp(prefix="dbsvc-")
        self.stopping = threading.Event()
        self.running = db_server.start(self.home, self.stopping)
        self.addCleanup(self.running.stop)
        self.path = os.path.join(self.home, "lighthouse.db")
        c = self.connect(isolation_level=None)
        c.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, name TEXT, b BLOB)")
        c.close()

    def connect(self, **kw):
        c = db.connect(self.path, **kw)
        self.addCleanup(c.close)
        return c

    def count(self, where="1"):
        conn = sqlite3.connect(self.path)
        try:
            return conn.execute(f"SELECT count(*) FROM t WHERE {where}").fetchone()[0]
        finally:
            conn.close()


class AsSqlite3Test(InProcess):
    """What code written for sqlite3 reads and writes, the same through the service."""

    def test_rows_values_and_paging(self):
        c = self.connect()
        c.execute("INSERT INTO t (name, b) VALUES (?, ?)", ("a", b"\x00\xff"))
        c.executemany("INSERT INTO t (name) VALUES (?)", [(f"n{i}",) for i in range(db_server.PAGE * 2 + 7)])
        c.commit()
        c.row_factory = sqlite3.Row
        rows = c.execute("SELECT id, name, b FROM t ORDER BY id").fetchall()
        self.assertEqual(len(rows), db_server.PAGE * 2 + 8)                # (three pages, asked for as read)
        self.assertEqual((rows[0]["NAME"], rows[0]["b"], rows[0][0]), ("a", b"\x00\xff", 1))
        self.assertEqual(rows[0].keys(), ["id", "name", "b"])
        c.row_factory = None
        cur = c.execute("SELECT id FROM t ORDER BY id")
        self.assertEqual(cur.fetchone(), (1,))
        self.assertEqual(cur.fetchmany(3), [(2,), (3,), (4,)])
        self.assertEqual(len(list(cur)), db_server.PAGE * 2 + 4)
        self.assertEqual(c.execute("SELECT 1.5, NULL, 'x'").fetchone(), (1.5, None, "x"))
        self.assertEqual(c.execute("SELECT :a + :b", {"a": 2, "b": 3}).fetchone(), (5,))

    def test_read_sessions_keep_query_scratch_in_memory(self):
        c = self.connect(read_only=True)
        self.assertEqual(c.execute("PRAGMA temp_store").fetchone(), (2,))
        bulk = self.connect(read_only=True, long="test a large read")
        self.assertEqual(bulk.execute("PRAGMA temp_store").fetchone(), (0,))

    def test_a_statement_run_while_another_s_rows_are_read(self):
        c = self.connect()
        c.executemany("INSERT INTO t (name) VALUES (?)", [(str(i),) for i in range(db_server.PAGE + 50)])
        c.commit()
        seen = 0
        for (i,) in c.execute("SELECT id FROM t ORDER BY id"):
            if i % 500 == 0:
                c.execute("UPDATE t SET name = 'x' WHERE id = ?", (i,))
            seen += 1
        c.commit()
        self.assertEqual((seen, self.count("name = 'x'")), (db_server.PAGE + 50, (db_server.PAGE + 50) // 500))

    def test_transactions_as_sqlite3_controls_them(self):
        c = self.connect()                                                  # (legacy: a BEGIN before a write)
        cur = c.execute("INSERT INTO t (name) VALUES ('a')")
        self.assertEqual((c.in_transaction, cur.lastrowid, cur.rowcount), (True, 1, 1))
        c.rollback()
        self.assertEqual((c.in_transaction, self.count()), (False, 0))
        with c:
            c.execute("INSERT INTO t (name) VALUES ('b')")
        self.assertEqual(self.count(), 1)
        with self.assertRaises(ZeroDivisionError):
            with c:
                c.execute("INSERT INTO t (name) VALUES ('c')")
                raise ZeroDivisionError
        self.assertEqual(self.count(), 1)
        a = self.connect(isolation_level=None)                              # (autocommit: each write its own)
        a.execute("INSERT INTO t (name) VALUES ('d')")
        self.assertFalse(a.in_transaction)
        self.assertEqual(self.count(), 2)
        a.execute("BEGIN IMMEDIATE")
        a.execute("SAVEPOINT s1")
        a.execute("INSERT INTO t (name) VALUES ('e')")
        a.execute("ROLLBACK TO s1")
        a.execute("RELEASE s1")
        a.execute("INSERT INTO t (name) VALUES ('f')")
        a.execute("COMMIT")
        self.assertEqual((self.count("name = 'e'"), self.count("name = 'f'")), (0, 1))
        a.execute("SAVEPOINT outer")                                        # (a savepoint opens one, and ends it)
        a.execute("INSERT INTO t (name) VALUES ('g')")
        self.assertTrue(a.in_transaction)
        a.execute("RELEASE outer")
        self.assertEqual((a.in_transaction, self.count("name = 'g'")), (False, 1))
        a.executescript("CREATE TABLE IF NOT EXISTS u (x); INSERT INTO u VALUES (1); INSERT INTO u VALUES (2);")
        self.assertEqual(a.execute("SELECT count(*) FROM u").fetchone()[0], 2)
        self.assertGreater(a.total_changes, 0)

    def test_sqlite3_s_errors_and_words(self):
        c = self.connect(isolation_level=None)
        with self.assertRaisesRegex(sqlite3.OperationalError, "no such table: nope"):
            c.execute("SELECT * FROM nope")
        c.execute("INSERT INTO t (id, name) VALUES (1, 'a')")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "UNIQUE constraint failed: t.id"):
            c.execute("INSERT INTO t (id, name) VALUES (1, 'a')")
        ro = self.connect(read_only=True)
        with self.assertRaisesRegex(sqlite3.OperationalError, "readonly"):
            ro.execute("INSERT INTO t (name) VALUES ('x')")
        with self.assertRaises(sqlite3.OperationalError):
            db.connect(os.path.join(self.home, "missing.db"), read_only=True)
        with self.assertRaisesRegex(sqlite3.OperationalError, "not a database of this home"):
            db.connect("/tmp/elsewhere.db", home=self.home)
        c.close()
        with self.assertRaises(sqlite3.ProgrammingError):
            c.execute("SELECT 1")

    def test_attached_as_the_context_side_reads_the_log(self):
        log = os.path.join(self.home, "log.db")
        w = sqlite3.connect(log)
        w.execute("CREATE TABLE events (row_id INTEGER PRIMARY KEY, text TEXT)")
        w.execute("INSERT INTO events (text) VALUES ('hello')")
        w.commit()
        w.close()
        c = self.connect(attach=[{"db": log, "as": "ev"}])
        c.execute("INSERT INTO t (name) SELECT text FROM ev.events")
        c.commit()
        self.assertEqual(self.count("name = 'hello'"), 1)
        with self.assertRaisesRegex(sqlite3.OperationalError, "readonly"):
            c.execute("INSERT INTO ev.events (text) VALUES ('no')")

    def test_a_script_runs_in_the_session_s_own_transaction_never_committing_it(self):
        """A script as the platform runs one (node:sqlite's exec: no COMMIT first): its statements, a trigger's body
        whole, in the open transaction -- rolled back with it. (Python's client commits first itself, as sqlite3's
        executescript does.)"""
        raw = rpc.Client(self.running.path, interface=db.INTERFACE, version=db.VERSION)
        self.addCleanup(raw.close)
        sid = raw.call("open", {"db": self.path, "write": True, "attach": [], "long": "", "timeout": 2.0,
                                "name": "script"})["session"]

        def run(sql, script=False):
            return raw.call("run", {"session": sid, "sql": sql, "params": [], "many": False, "script": script,
                                    "txid": None, "page": 10})
        run("BEGIN IMMEDIATE")
        got = run("CREATE TRIGGER boom BEFORE INSERT ON t WHEN NEW.name = 'q' BEGIN SELECT RAISE(ABORT, 'boom'); END;"
                  " INSERT INTO t (name) VALUES ('a;b');", script=True)
        self.assertTrue(got["in_transaction"])
        run("ROLLBACK")
        self.assertEqual(self.count(), 0)
        c = self.connect(isolation_level=None)
        self.assertEqual(c.execute("SELECT count(*) FROM sqlite_master WHERE type = 'trigger'").fetchone(), (0,))
        c.execute("BEGIN")
        c.execute("INSERT INTO t (name) VALUES ('kept')")
        c.executescript("INSERT INTO t (name) VALUES ('x'); INSERT INTO t (name) VALUES ('y');")
        self.assertFalse(c.in_transaction)                  # (sqlite3's executescript: committed first)
        self.assertEqual(self.count(), 3)


    def test_an_overlay_session_writes_copies_and_never_the_file(self):
        """(db 1.1) A session opened `overlay`: read only, a statement writing a table writes a copy of it in the
        session's temp schema (its rows, indexes and triggers with it) -- read from then on in its place -- and nothing
        of the file is written; the copies go with the session. (lighthouse/core/db/overlay.py; the context side's
        side calls: agents/context/store/overlay.py.)"""
        w = self.connect(isolation_level=None)
        w.execute("INSERT INTO t (name) VALUES ('kept')")
        w.execute("CREATE TABLE log_of (n INTEGER)")
        w.execute("CREATE TRIGGER noted AFTER INSERT ON t BEGIN INSERT INTO log_of VALUES (NEW.id); END")
        o = db.connect(self.path, read_only=True, overlay=True)
        self.addCleanup(o.close)
        o.execute("INSERT INTO t (name) VALUES ('only here')")
        self.assertEqual(sorted(r[0] for r in o.execute("SELECT name FROM t")), ["kept", "only here"])
        self.assertEqual(o.execute("SELECT count(*) FROM log_of").fetchone(), (1,))     # (its trigger's table, too)
        o.executemany("UPDATE t SET name = ? WHERE name = ?", [("renamed", "kept")])
        self.assertEqual(self.count(), 1)                                                 # (the file: as it was)
        self.assertEqual(self.count("name = 'kept'"), 1)
        self.assertEqual(w.execute("SELECT count(*) FROM log_of").fetchone(), (0,))
        o.close()
        again = db.connect(self.path, read_only=True, overlay=True)
        self.addCleanup(again.close)
        self.assertEqual(again.execute("SELECT count(*) FROM t").fetchone(), (1,))       # (the copies went with it)
        with self.assertRaises(sqlite3.Error):                                            # (read only: no write session)
            db.connect(self.path, overlay=True)


    def test_a_table_s_columns_asked_again_in_a_transaction_are_answered_by_the_client(self):
        """PRAGMA table_info asked again in the same transaction: answered from the session, no round trip -- as
        SQLite's own, the transaction's snapshot holds the schema, another connection's change not reaching it until
        it ends; this session's own schema change, or the transaction's end, has it asked again."""
        wal = sqlite3.connect(self.path)                            # (as Lighthouse's databases are: readers and a
        wal.execute("PRAGMA journal_mode=WAL")                      # writer at once)
        wal.close()
        c = self.connect(isolation_level=None)
        reader = self.connect(read_only=True, isolation_level=None)
        asked = []
        real = db._call

        def counted(cl, sock, op, args, *a, **k):
            if op == "run":
                asked.append(args.get("sql"))
            return real(cl, sock, op, args, *a, **k)

        def cols(conn=reader):
            return [r[1] for r in conn.execute("PRAGMA table_info(t)")]
        plain = sqlite3.connect(self.path, isolation_level=None)
        plain.execute("BEGIN")
        mine = [r[1] for r in plain.execute("PRAGMA table_info(t)")]
        with mock.patch.object(db, "_call", counted):
            self.assertEqual(cols(), cols())                        # outside a transaction: asked each time
            self.assertEqual(asked.count("PRAGMA table_info(t)"), 2)
            asked.clear()
            reader.execute("BEGIN")
            first = cols()
            other = sqlite3.connect(self.path, isolation_level=None)   # another connection's change...
            other.execute("ALTER TABLE t ADD COLUMN extra TEXT")
            other.close()
            self.assertEqual(cols(), first)                         # ... not in this transaction's snapshot
            self.assertEqual([r[1] for r in plain.execute("PRAGMA table_info(t)")], mine)   # (nor in sqlite3's own)
            self.assertEqual(asked.count("PRAGMA table_info(t)"), 1)
            reader.execute("COMMIT")
            self.assertIn("extra", cols())                          # the transaction over: asked again
            self.assertEqual(asked.count("PRAGMA table_info(t)"), 2)
            asked.clear()
            c.execute("BEGIN")
            self.assertNotIn("own", cols(c))
            c.execute("ALTER TABLE t ADD COLUMN own TEXT")          # its own change: asked again
            self.assertIn("own", cols(c))
            self.assertEqual(asked.count("PRAGMA table_info(t)"), 2)
            c.execute("ROLLBACK")
            self.assertNotIn("own", cols(c))
            asked.clear()
            with reader.kept_columns():                             # a unit of work's: kept outside a transaction
                first = cols()
                self.assertEqual(cols(), first)
                self.assertEqual(asked.count("PRAGMA table_info(t)"), 1)
                db.schema_may_change()                              # (a write sent elsewhere: asked again)
                self.assertEqual(cols(), first)
                self.assertEqual(asked.count("PRAGMA table_info(t)"), 2)
            cols()                                                  # the scope over: asked each time again
            self.assertEqual(asked.count("PRAGMA table_info(t)"), 3)
        plain.execute("COMMIT")
        plain.close()


class TurnsTest(InProcess):
    """The write lock in turn, and what is rolled back while others wait."""

    def test_writers_side_by_side_each_write_once_and_readers_never_wait(self):
        errors = []

        def writer(n):
            try:
                c = db.connect(self.path, isolation_level=None, timeout=30)
                for i in range(40):
                    c.execute("BEGIN IMMEDIATE")
                    c.execute("INSERT INTO t (name) VALUES (?)", (f"{n}-{i}",))
                    c.execute("COMMIT")
                c.close()
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)
        reader = self.connect(read_only=True)
        holder = self.connect(isolation_level=None)
        holder.execute("BEGIN IMMEDIATE")                                   # (a writer holding the turn...)
        began = time.monotonic()
        self.assertEqual(reader.execute("SELECT count(*) FROM t").fetchone(), (0,))   # (... a reader never waits)
        self.assertLess(time.monotonic() - began, 0.5)
        holder.execute("COMMIT")
        threads = [threading.Thread(target=writer, args=(n,)) for n in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(60)
        self.assertEqual(errors, [])
        self.assertEqual(self.count(), 240)

    def test_the_turn_in_the_order_asked(self):
        holder = self.connect(isolation_level=None)
        holder.execute("BEGIN IMMEDIATE")
        order = []

        def wants(name, delay):
            time.sleep(delay)
            c = db.connect(self.path, isolation_level=None, timeout=10)
            c.execute("BEGIN IMMEDIATE")
            order.append(name)
            c.execute("COMMIT")
            c.close()
        threads = [threading.Thread(target=wants, args=(n, d)) for n, d in (("first", 0.0), ("second", 0.2),
                                                                           ("third", 0.4))]
        for t in threads:
            t.start()
        time.sleep(0.8)
        holder.execute("COMMIT")
        for t in threads:
            t.join(10)
        self.assertEqual(order, ["first", "second", "third"])

    def test_no_turn_within_the_timeout_is_sqlite_s_database_is_locked(self):
        holder = self.connect(isolation_level=None)
        holder.execute("BEGIN IMMEDIATE")
        other = self.connect(isolation_level=None, timeout=0.3)
        began = time.monotonic()
        with self.assertRaisesRegex(sqlite3.OperationalError, "database is locked"):
            other.execute("INSERT INTO t (name) VALUES ('x')")
        self.assertLess(time.monotonic() - began, 2.0)
        holder.execute("COMMIT")
        other.execute("INSERT INTO t (name) VALUES ('x')")                 # (its turn now)
        self.assertEqual(self.count(), 1)

    def _idle_rules(self, limit=0.4):
        for p in (mock.patch.object(db_server, "IDLE_LIMIT", limit), mock.patch.object(db_server, "MONITOR_TICK", 0.05)):
            p.start()
            self.addCleanup(p.stop)

    def test_an_idle_transaction_others_wait_for_is_rolled_back_and_its_client_told(self):
        self._idle_rules()
        holder = self.connect(isolation_level=None)
        holder.execute("BEGIN IMMEDIATE")
        holder.execute("INSERT INTO t (name) VALUES ('held')")
        other = self.connect(isolation_level=None, timeout=10)
        began = time.monotonic()
        other.execute("INSERT INTO t (name) VALUES ('waited')")            # (its turn once the idle one is let go)
        self.assertLess(time.monotonic() - began, 3.0)
        with self.assertRaisesRegex(db.TransactionLost, "no statement while 1 other session"):
            holder.execute("COMMIT")
        self.assertFalse(holder.in_transaction)
        self.assertEqual((self.count("name = 'held'"), self.count("name = 'waited'")), (0, 1))
        holder.execute("INSERT INTO t (name) VALUES ('again')")             # (and it goes on)
        self.assertEqual(self.count("name = 'again'"), 1)
        self.assertEqual(db.stats(self.running.path)["rolled_back_idle"], 1)

    def test_kept_an_idle_one_nobody_waits_for_and_a_long_session_s(self):
        self._idle_rules(limit=0.2)
        alone = self.connect(isolation_level=None)
        alone.execute("BEGIN IMMEDIATE")
        alone.execute("INSERT INTO t (name) VALUES ('alone')")
        time.sleep(0.6)                                                     # (idle past the limit, nobody waiting)
        alone.execute("COMMIT")
        long = self.connect(isolation_level=None, long="a migration")
        long.execute("BEGIN IMMEDIATE")
        long.execute("INSERT INTO t (name) VALUES ('long')")
        other = self.connect(isolation_level=None, timeout=0.8)
        with self.assertRaisesRegex(sqlite3.OperationalError, "database is locked"):
            other.execute("INSERT INTO t (name) VALUES ('other')")         # (it waited; the long one was kept)
        long.execute("COMMIT")
        self.assertEqual((self.count("name = 'alone'"), self.count("name = 'long'")), (1, 1))

    def test_a_statement_running_long_is_never_cut(self):
        self._idle_rules(limit=0.1)
        holder = self.connect(isolation_level=None)
        holder.execute("BEGIN IMMEDIATE")
        waiter = []

        def wait():
            c = db.connect(self.path, isolation_level=None, timeout=20)
            c.execute("INSERT INTO t (name) VALUES ('after')")
            waiter.append(time.monotonic())
            c.close()
        t = threading.Thread(target=wait)
        t.start()
        time.sleep(0.1)
        began = time.monotonic()
        holder.execute("WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 8000000) "
                       "INSERT INTO t (name) SELECT 'slow' FROM n WHERE i = 1")       # (a statement of a second)
        ran = time.monotonic() - began
        holder.execute("COMMIT")                                            # (not rolled back: it was running)
        t.join(20)
        self.assertGreater(ran, 0.3)                                        # (three times the limit, and more)
        self.assertEqual((self.count("name = 'slow'"), self.count("name = 'after'")), (1, 1))

    def test_a_client_that_hangs_up_mid_transaction_lets_go_at_once(self):
        script = ("import sys, time; sys.path.insert(0, sys.argv[1]); from lighthouse.core.db import client as db; "
                  "c = db.connect(sys.argv[2], isolation_level=None, socket=sys.argv[3]); "
                  "c.execute('BEGIN IMMEDIATE'); c.execute(\"INSERT INTO t (name) VALUES ('crashed')\"); "
                  "print('held', flush=True); time.sleep(60)")
        p = subprocess.Popen([sys.executable, "-c", script, ROOT, self.path, self.running.path], env=_env(),
                             stdout=subprocess.PIPE, text=True)
        self.assertEqual(p.stdout.readline().strip(), "held")
        p.kill()
        p.wait()
        other = self.connect(isolation_level=None, timeout=5)
        began = time.monotonic()
        other.execute("INSERT INTO t (name) VALUES ('next')")
        self.assertLess(time.monotonic() - began, 2.0)
        self.assertEqual((self.count("name = 'crashed'"), self.count("name = 'next'")), (0, 1))


class BesideOlderCodeTest(InProcess):
    """During an update, processes still on older code open the files themselves: the service writes beside them."""

    def test_writes_beside_a_process_that_opens_the_file(self):
        own = self.connect(isolation_level=None, timeout=10)
        self.assertEqual(own.execute("PRAGMA locking_mode").fetchone(), ("normal",))
        old = sqlite3.connect(self.path, timeout=10, isolation_level=None, check_same_thread=False)
        old.execute("BEGIN IMMEDIATE")                                      # (an older process holds SQLite's lock)
        old.execute("INSERT INTO t (name) VALUES ('old')")
        done = []
        t = threading.Thread(target=lambda: done.append(own.execute("INSERT INTO t (name) VALUES ('new')")))
        t.start()
        time.sleep(0.3)
        self.assertEqual(done, [])                                          # (waited, as SQLite waits)
        old.execute("COMMIT")
        t.join(10)
        self.assertEqual(len(done), 1)
        own.execute("BEGIN IMMEDIATE")
        own.execute("INSERT INTO t (name) VALUES ('new2')")
        got = []
        t = threading.Thread(target=lambda: got.append(old.execute("INSERT INTO t (name) VALUES ('old2')")))
        t.start()
        time.sleep(0.3)
        self.assertEqual(got, [])
        own.execute("COMMIT")
        t.join(10)
        old.close()
        self.assertEqual(self.count(), 4)

    def test_followed_whoever_commits(self):
        seen = []
        f = db.follow(self.running.path, [self.path], seen.append)
        self.addCleanup(f.close)
        deadline = time.monotonic() + 5
        while not seen and time.monotonic() < deadline:
            time.sleep(0.02)
        first = seen[-1]["version"]

        def moved_past(version):
            deadline = time.monotonic() + 5
            while seen[-1]["version"] <= version and time.monotonic() < deadline:
                time.sleep(0.02)
            return seen[-1]["version"]
        c = self.connect(isolation_level=None)
        c.execute("INSERT INTO t (name) VALUES ('own')")                    # (a session's commit)
        after_own = moved_past(first)
        self.assertGreater(after_own, first)
        old = sqlite3.connect(self.path)                                    # (another process's, on the file)
        old.execute("INSERT INTO t (name) VALUES ('old')")
        old.commit()
        old.close()
        self.assertGreater(moved_past(after_own), after_own)
        self.assertEqual({s["db"] for s in seen}, {self.path})

    def test_backup_and_check(self):
        c = self.connect(isolation_level=None)
        c.execute("INSERT INTO t (name) VALUES ('kept')")
        to = os.path.join(self.home, "lighthouse.db.v9-backup")
        self.assertGreater(db.backup(self.path, to)["pages"], 0)
        self.assertEqual(sqlite3.connect(to).execute("SELECT name FROM t").fetchall(), [("kept",)])
        self.assertEqual(db.check(self.path), {"ok": True, "problems": []})
        with self.assertRaises(sqlite3.OperationalError):
            db.backup(self.path, "/tmp/outside.db", home=self.home)


class KilledTest(unittest.TestCase):
    """The service killed: between a commit and its answer, before a commit, and down a while."""

    def setUp(self):
        own_service(self)
        self.home = tempfile.mkdtemp(prefix="dbkill-")
        self.mark = os.path.join(self.home, "exit-mark")
        self.proc = None
        self.addCleanup(self._end)
        self.path = os.path.join(self.home, "agents", "agents.db")
        os.makedirs(os.path.dirname(self.path))

    def _end(self):
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            self.proc.wait(10)

    def _start(self, point=None):
        self.proc = start_service(self.home, {db_server.TEST_EXIT: point, db_server.TEST_EXIT_MARK: self.mark}
                                  if point else None)
        c = db.connect(self.path, isolation_level=None)
        c.execute("CREATE TABLE IF NOT EXISTS t (id INTEGER PRIMARY KEY, name TEXT)")
        return c

    def _restarted_once_it_dies(self):
        def again():
            self.proc.wait()
            time.sleep(0.3)
            self.proc = start_service(self.home)
        t = threading.Thread(target=again)
        t.start()
        return t

    def _count(self, name):
        conn = sqlite3.connect(self.path)
        try:
            return conn.execute("SELECT count(*) FROM t WHERE name = ?", (name,)).fetchone()[0]
        finally:
            conn.close()

    def _arm(self):
        open(self.mark, "w").close()

    def test_a_write_on_its_own_killed_between_its_commit_and_its_answer_lands_once(self):
        c = self._start("after_commit")
        self._arm()
        t = self._restarted_once_it_dies()
        cur = c.execute("INSERT INTO t (name) VALUES ('once')")
        t.join(30)
        self.assertEqual(self._count("once"), 1)
        self.assertEqual(cur.rowcount, 1)
        self.assertEqual(cur.lastrowid, 1)                                  # (what the service recorded with it)
        c.execute("INSERT INTO t (name) VALUES ('after')")                 # (and the connection goes on)
        self.assertEqual(self._count("after"), 1)

    def test_a_transaction_killed_between_its_commit_and_its_answer_is_committed_once(self):
        c = self._start("after_commit")
        c.execute("BEGIN IMMEDIATE")
        c.execute("INSERT INTO t (name) VALUES ('tx')")
        c.execute("INSERT INTO t (name) VALUES ('tx')")
        self._arm()
        t = self._restarted_once_it_dies()
        c.execute("COMMIT")                                                 # (answered as committed: it was)
        t.join(30)
        self.assertFalse(c.in_transaction)
        self.assertEqual(self._count("tx"), 2)

    def test_killed_before_its_commit_a_transaction_is_lost_and_run_again_once(self):
        c = self._start("before_commit")
        c.execute("BEGIN IMMEDIATE")
        c.execute("INSERT INTO t (name) VALUES ('tx')")
        self._arm()
        t = self._restarted_once_it_dies()
        with self.assertRaises(db.TransactionLost):
            c.execute("COMMIT")
        t.join(30)
        self.assertEqual(self._count("tx"), 0)
        c.execute("BEGIN IMMEDIATE")                                        # (run again, as the helpers do)
        c.execute("INSERT INTO t (name) VALUES ('tx')")
        c.execute("COMMIT")
        self.assertEqual(self._count("tx"), 1)

    def test_killed_before_its_commit_a_write_on_its_own_is_run_again_by_the_client_once(self):
        c = self._start("before_commit")
        self._arm()
        t = self._restarted_once_it_dies()
        c.execute("INSERT INTO t (name) VALUES ('once')")
        t.join(30)
        self.assertEqual(self._count("once"), 1)

    def test_down_said_plainly_then_working_again(self):
        c = self._start()
        c.execute("INSERT INTO t (name) VALUES ('before')")
        self.proc.terminate()
        self.proc.wait(10)
        began = time.monotonic()
        with self.assertRaisesRegex(db.DbDown, "the database service does not answer .* it is not running, or is "
                                               "starting again"):
            c.execute("SELECT count(*) FROM t")
        self.assertLess(time.monotonic() - began, db.RECONNECT_WAIT + 2.0)   # (said, not hung)
        self.proc = start_service(self.home)
        self.assertEqual(c.execute("SELECT count(*) FROM t").fetchone(), (1,))   # (the same connection, again)
        c.execute("INSERT INTO t (name) VALUES ('after')")
        self.assertEqual(self._count("after"), 1)

    def test_restarted_under_a_reader_in_the_middle_of_its_rows(self):
        c = self._start()
        c.executemany("INSERT INTO t (name) VALUES (?)", [(str(i),) for i in range(db_server.PAGE + 10)])
        cur = c.execute("SELECT id FROM t")
        cur.fetchone()
        self.proc.terminate()
        self.proc.wait(10)
        self.proc = start_service(self.home)
        with self.assertRaisesRegex(sqlite3.OperationalError, "lost this cursor's rows"):
            cur.fetchall()
        self.assertEqual(c.execute("SELECT count(*) FROM t").fetchone(), (db_server.PAGE + 10,))


class BesideTheLogTest(unittest.TestCase):
    """The service in the log service's process never in the log's way (server.py's Beside): one that cannot start is
    said in the log, the log taking writes meanwhile, and started once it can be; a session's failure is its answer
    alone, the log and the service going on."""

    def setUp(self):
        own_service(self)
        self.home = tempfile.mkdtemp(prefix="dbbeside-")
        self.proc = None
        self.addCleanup(self._end)

    def _end(self):
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            self.proc.wait(10)

    def _log_service(self):
        self.out = os.path.join(self.home, "service.log")
        log = open(self.out, "w")
        self.addCleanup(log.close)
        self.proc = subprocess.Popen([sys.executable, "-P", "-m", "lighthouse.core.log.service", "--home", self.home],
                                     cwd=ROOT, env=_env(), stdin=subprocess.DEVNULL, stdout=log,
                                     stderr=subprocess.STDOUT)
        self.assertTrue(log_client.wait_for(homes.log_socket(self.home), 15), "no log service")

    def _said(self):
        with open(self.out, encoding="utf-8") as fh:
            return fh.read()

    def _log_takes_writes(self, n):
        """An event written to the log through the service, and counted: the log going on."""
        c = log_client.Client(homes.log_socket(self.home))
        try:
            dbfile = os.path.join(self.home, "log.db")
            c.call("open", db=dbfile, create=True)
            c.call("declare", db=dbfile, types=[{"name": "note", "properties": [{"name": "n"}]}])
            got = c.call("insert", db=dbfile, add_types=True, events=[{"type": "note", "payload": {"n": n},
                                                                          "properties": {"n": str(n)}}])
            self.assertEqual(len(got["rows"]), 1)
        finally:
            c.close()

    def test_a_service_that_cannot_start_leaves_the_log_going_and_starts_once_it_can(self):
        sock = homes.db_socket(self.home)
        os.makedirs(os.path.join(sock, "in-the-way"))   # (its socket's place taken: not to be removed nor bound)
        self._log_service()
        self._log_takes_writes(1)
        self.assertIn("the database service could not start", self._said())
        self.assertIsNone(self.proc.poll())
        with self.assertRaises(db.DbDown):
            db.connect(os.path.join(self.home, "lighthouse.db"), socket=sock)
        shutil.rmtree(sock)                             # (out of the way: tried again within DB_RETRY seconds)
        self.assertTrue(db.wait_for(sock, db_server.DB_RETRY + 10), "the database service never started")
        c = db.connect(os.path.join(self.home, "lighthouse.db"), isolation_level=None, socket=sock)
        c.execute("CREATE TABLE t (x)")
        c.execute("INSERT INTO t VALUES (1)")
        self.assertEqual(c.execute("SELECT x FROM t").fetchall(), [(1,)])
        c.close()
        self.assertIn("the database service started", self._said())
        self._log_takes_writes(2)

    def test_a_failing_session_is_its_answer_alone(self):
        self._log_service()
        sock = homes.db_socket(self.home)
        self.assertTrue(db.wait_for(sock, 15))
        path = os.path.join(self.home, "lighthouse.db")
        raw = rpc.Client(sock, interface=db.INTERFACE, version=db.VERSION)
        try:
            sid = raw.call("open", {"db": path, "write": True, "attach": [], "long": "", "timeout": 2.0,
                                    "name": "failing"})["session"]
            with self.assertRaises(rpc.Error):          # (a value the service cannot read: an error of its own)
                raw.call("run", {"session": sid, "sql": "SELECT ?", "params": [{"$f": "not a number"}],
                                 "many": False, "script": False, "txid": None, "page": 10})
            with self.assertRaises(rpc.Error):          # (a session it does not have)
                raw.call("run", {"session": 999999, "sql": "SELECT 1", "params": [], "many": False,
                                 "script": False, "txid": None, "page": 10})
        finally:
            raw.close()
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)   # (not a frame at all: that connection ended)
        s.connect(sock)
        s.sendall(b"this is not a frame\n" + b"\x00" * 64)
        s.close()
        self._log_takes_writes(1)
        c = db.connect(path, isolation_level=None)      # (the service goes on, for every other session)
        c.execute("CREATE TABLE t (x)")
        c.execute("INSERT INTO t VALUES (1)")
        self.assertEqual(c.execute("SELECT count(*) FROM t").fetchone(), (1,))
        c.close()
        self.assertIsNone(self.proc.poll())


if __name__ == "__main__":
    unittest.main()
