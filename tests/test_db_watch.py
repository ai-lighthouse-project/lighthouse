"""The database service's watch (lighthouse/core/db/watch.py): what it asks and when it has the log service's process
started again -- `ask` against no socket, a socket that takes a connection and answers nothing, and a real database
service; the watch's rounds against a supervisor and asks of the test's making. The drill on a whole home (SIGSTOP of
the log service's process) and the check under load: DESIGN.md, step 38."""

import os
import shutil
import socket
import sqlite3
import sys
import tempfile
import threading
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.core.db import server as db_server  # noqa: E402
from lighthouse.core.db import watch  # noqa: E402


class AskTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="dbw-")
        self.sock = os.path.join(self.dir, "db.sock")

    def test_nothing_there_is_down(self):
        self.assertEqual(watch.ask(self.sock, os.path.join(self.dir, "lighthouse.db"), 0.5), "down")

    def test_a_socket_that_takes_a_connection_and_answers_nothing_is_silent(self):
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        listener.bind(self.sock)
        listener.listen(8)                          # (never accepted: the kernel takes the connection, nothing answers)
        try:
            began = time.monotonic()
            self.assertEqual(watch.ask(self.sock, os.path.join(self.dir, "lighthouse.db"), 0.5), "silent")
            self.assertLess(time.monotonic() - began, 1.5)
        finally:
            listener.close()

    def test_a_refused_socket_is_down(self):
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        listener.bind(self.sock)
        listener.close()                            # (the file left, nothing listening: refused)
        self.assertEqual(watch.ask(self.sock, os.path.join(self.dir, "lighthouse.db"), 0.5), "down")

    def test_the_database_service_answers_with_or_without_lighthouse_db(self):
        stopping = threading.Event()
        running = db_server.start(self.dir, stopping, self.sock)
        try:
            self.assertEqual(watch.ask(self.sock, os.path.join(self.dir, "lighthouse.db"), 2.0), "answered")  # (none yet)
            sqlite3.connect(os.path.join(self.dir, "lighthouse.db")).close()
            self.assertEqual(watch.ask(self.sock, os.path.join(self.dir, "lighthouse.db"), 2.0), "answered")
            end = time.monotonic() + 3.0                # (its probe's session closed: its close, or its connection's end)
            while running.service.counts()["open_sessions"] and time.monotonic() < end:
                time.sleep(0.02)
            self.assertEqual(running.service.counts()["open_sessions"], 0)
        finally:
            stopping.set()
            running.stop()


class Supervisor:
    """A supervisor as the watch asks it: its list (the log service's process), signal and restart told."""

    def __init__(self, pid=100, started=0.0, state="running"):
        self.proc = {"name": "log", "pid": pid, "started": started, "state": state}
        self.told = []
        self.lost = None

    def list(self):
        return [{"name": "web", "pid": 1, "state": "running"}, dict(self.proc)]

    def signal(self, name, sig, group=True):
        self.told.append(("signal", name, sig))

    def restart(self, name, spec=None):
        self.told.append(("restart", name))
        self.proc = {**self.proc, "pid": self.proc["pid"] + 1, "started": time.time()}
        return {"pid": self.proc["pid"]}


class WatchTest(unittest.TestCase):
    def make(self, heard, sup):
        said = []
        w = watch.Watch(tempfile.mkdtemp(prefix="dbw-"), "log", supervisor=lambda: sup,
                        asking=lambda path, db, wait: heard[0], told=said.append, silent=30.0, grace=60.0, wait=2.0,
                        restart_wait=1.0)
        return w, said

    def test_silent_thirty_seconds_while_its_process_runs_restarts_it_and_says_so_once(self):
        sup = Supervisor(pid=4242, started=1000.0)
        heard = ["silent"]
        w, said = self.make(heard, sup)
        t = 5000.0
        for step in range(6):                       # (asked every 5 s: 0 .. 25 s, and 2 s of the first ask's wait)
            self.assertEqual(w.once(t + 5 * step), "silent")
        self.assertEqual(sup.told, [])
        self.assertEqual(w.once(t + 30), "restarted")
        self.assertEqual(sup.told, [("signal", "log", "CONT"), ("restart", "log")])
        self.assertEqual(len(said), 1)
        self.assertRegex(said[0], r"the log service's process \(pid 4242\), the database service in it, answered "
                                  r"nothing for 32 s while it ran: restarted it through the supervisor -- it runs "
                                  r"again as pid 4243")
        st = w.status()
        self.assertEqual(st["restarts"][0]["pid"], 4242)
        self.assertEqual((st["asked"], st["heard"]["silent"], st["heard"]["answered"]), (7, 7, 0))
        self.assertEqual(w.once(t + 35), "silent")  # (its new process just started: not counted for GRACE)
        self.assertEqual(w.once(t + 70), "silent")
        self.assertEqual(sup.told[-1], ("restart", "log"))
        self.assertEqual(len(sup.told), 2)

    def test_an_answer_or_a_service_down_starts_the_count_again(self):
        sup = Supervisor(started=1000.0)
        heard = ["silent"]
        w, _ = self.make(heard, sup)
        for step in range(5):
            w.once(5000.0 + 5 * step)
        heard[0] = "answered"
        w.once(5025.0)
        heard[0] = "silent"
        for step in range(6):
            self.assertEqual(w.once(5030.0 + 5 * step), "silent")
        heard[0] = "down"
        self.assertEqual(w.once(5060.0), "down")
        heard[0] = "silent"
        self.assertEqual(w.once(5065.0), "silent")
        self.assertEqual(sup.told, [])

    def test_never_counted_while_its_process_is_just_started_not_running_or_another(self):
        heard = ["silent"]
        sup = Supervisor(started=4990.0)            # (started 10 s before: its log opening)
        w, _ = self.make(heard, sup)
        for step in range(12):
            w.once(5000.0 + 5 * step)               # (to 5055 s: within its GRACE throughout)
        self.assertEqual(sup.told, [])
        sup = Supervisor(started=1000.0, state="stopping")
        w, _ = self.make(heard, sup)
        for step in range(12):
            w.once(5000.0 + 5 * step)
        self.assertEqual(sup.told, [])
        sup = Supervisor(started=1000.0)
        w, _ = self.make(heard, sup)
        for step in range(12):
            if step % 3 == 2:
                sup.proc["pid"] += 10               # (started again by someone else meanwhile: another process)
            w.once(5000.0 + 5 * step)
        self.assertEqual(sup.told, [])

    def test_a_supervisor_that_cannot_be_asked_is_said_once(self):
        said = []

        def no_supervisor():
            raise ConnectionRefusedError("no supervisor")
        w = watch.Watch(tempfile.mkdtemp(prefix="dbw-"), "log", supervisor=no_supervisor,
                        asking=lambda path, db, wait: "silent", told=said.append)
        for step in range(10):
            self.assertEqual(w.once(5000.0 + 5 * step), "silent")
        self.assertEqual(len(said), 1)
        self.assertIn("the supervisor could not be asked", said[0])

    def test_declared_as_a_service_of_its_own_watching_the_log_service(self):
        from lighthouse.cli import supervised
        from lighthouse.core.log import service as log
        d = watch.declared(log.NAME)
        self.assertEqual((d.name, d.run, d.socket, d.restart), ("db-watch", "lighthouse.core.db.watch", "db-watch.sock",
                                                                  "always"))
        self.assertEqual(d.args, ("--service", "log"))
        names = [s.name for s in supervised.declared(tempfile.mkdtemp(prefix="dbw-"))]
        self.assertEqual(names[:2], ["log", "db-watch"])

    def test_a_change_to_the_database_service_restarts_its_watch_and_never_the_whole_supervisor(self):
        from lighthouse.core import restarts
        names = [s[0] for s in restarts.SERVICES]
        self.assertIn("db-watch", names)
        self.assertEqual(restarts.in_order(["web", "db-watch", "log"]), ["log", "db-watch", "web"])
        self.assertNotIn("lighthouse/core/db/", restarts.SUPERVISOR_PATHS)




class WatchStopTest(unittest.TestCase):
    """The service's watch connection is never closed under a statement of its watch thread's: a stop that comes while
    the watch reads waits for the read, then closes -- SQLite's connection closed from one thread while another runs
    a statement on it ends the process (the suite's own runner, which starts and stops many services, died so)."""

    class Held:
        """A watch connection whose read is held until let go; whether it was closed while it read."""

        def __init__(self):
            self.reading, self.go_on = threading.Event(), threading.Event()
            self.in_read = False
            self.closed = self.closed_while_reading = False

        def execute(self, sql):
            self.in_read = True
            self.reading.set()
            try:
                assert self.go_on.wait(20)
                return self
            finally:
                self.in_read = False

        def fetchone(self):
            return (1,)

        def close(self):
            self.closed = True
            self.closed_while_reading = self.closed_while_reading or self.in_read

    def setUp(self):
        self.dir = os.path.realpath(tempfile.mkdtemp(prefix="dbw-"))
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.path = os.path.join(self.dir, "lighthouse.db")
        made = sqlite3.connect(self.path)
        made.execute("CREATE TABLE t (x)")
        made.commit()
        made.close()
        self.service = db_server.Service(self.dir, threading.Event(), None)
        self.addCleanup(self.service.stop)
        self.db = self.service.database(self.path)

    def test_a_stop_while_the_watch_reads_waits_for_the_read_before_closing_its_connection(self):
        held = self.db.watch = self.Held()
        self.addCleanup(held.go_on.set)              # (let go whatever the test comes to: no thread left in its read)
        watching = threading.Thread(target=self.service._watch_once, daemon=True)
        watching.start()
        self.assertTrue(held.reading.wait(10), "the watch is in its read")
        self.service.stopping.set()
        stopping = threading.Thread(target=self.service.stop, daemon=True)
        stopping.start()
        stopping.join(0.5)
        self.assertTrue(stopping.is_alive(), "the stop waits for the read")
        self.assertFalse(held.closed)
        held.go_on.set()
        watching.join(10)
        stopping.join(10)
        self.assertFalse(watching.is_alive() or stopping.is_alive())
        self.assertTrue(held.closed)
        self.assertFalse(held.closed_while_reading)
        self.assertIsNone(self.db.watch)

    def test_once_stopping_the_watch_opens_no_connection_again(self):
        self.service.stopping.set()
        self.service._watch_once()
        self.assertIsNone(self.db.watch)
        self.service.stopping.clear()                # (and, not stopping, it does: the file holds a database)
        self.service._watch_once()
        self.assertIsNotNone(self.db.watch)


if __name__ == "__main__":
    unittest.main()
