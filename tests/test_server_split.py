"""`lighthouse server split` and `join` (DESIGN.md, step 42; lighthouse/cli/split.py): a whole home's databases moved to its
server's folder and back, with their WAL; what runs asked to stop and start in that order; what is refused, and a split
that fails part way undone. And on a running home -- a real supervisor running its log service and db-watch, no
platform -- split and joined by the command (`LiveTest`): the server's supervisor started with the data, the home's no
longer running the log service, what was written read back through the database service either way."""

import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401
from lighthouse.cli import server, split, supervised  # noqa: E402
from lighthouse.core import home as homes, services  # noqa: E402
from lighthouse.core.clients import supervisor as sv  # noqa: E402
from lighthouse.core.db import client as db  # noqa: E402

ENV = {k: v for k, v in os.environ.items() if not k.startswith(("LIGHTHOUSE_", "AG_")) and k != "PYTHONPATH"}


class Live:
    def __init__(self, running=True, fail_on=None):
        self.running, self.calls, self.fail_on = running, [], fail_on

    def runs(self, home):
        return self.running

    def stop_data(self, folder):
        self.calls.append(("stop_data", folder))

    def start_data(self, folder):
        self.calls.append(("start_data", folder))

    def restart_instance(self, home):
        self.calls.append(("restart_instance", home))


def _db(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("CREATE TABLE IF NOT EXISTS t (x)")
    conn.executemany("INSERT INTO t VALUES (?)", [(r,) for r in rows])
    conn.commit()
    conn.close()


def _rows(path):
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        return [r[0] for r in conn.execute("SELECT x FROM t ORDER BY x")]
    finally:
        conn.close()


class FreshHomeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = os.path.join(os.path.realpath(self.tmp.name), "h")
        self.server = homes.server_folder(self.home)

    def test_start_initializes_a_separate_server_before_launching_services(self):
        with mock.patch.object(server, "ensure", return_value=False) as ensure:
            self.assertEqual(supervised.start(self.home, ["--no-open"]), 1)
            ensure.assert_called_once_with(self.server)
        self.assertEqual(homes.data(self.home), self.server)
        self.assertTrue(homes.is_server(self.server))
        self.assertFalse(os.path.exists(homes.log_db(self.server)))

    def test_initialize_accepts_model_setup_and_the_desktop_log(self):
        from lighthouse.agents.context.building import Home

        Home(self.home).ensure()
        logs = os.path.join(self.home, "logs")
        os.mkdir(logs)
        with open(os.path.join(logs, "desktop.log"), "w"):
            pass
        split.initialize_fresh(self.home)
        self.assertEqual(homes.data(self.home), self.server)
        self.assertTrue(os.path.isfile(os.path.join(self.home, "config.toml")))

    def test_initialize_resumes_after_the_server_was_marked(self):
        with mock.patch.object(homes, "point_data", side_effect=OSError("interrupted startup")):
            with self.assertRaisesRegex(OSError, "interrupted startup"):
                split.initialize_fresh(self.home)
        self.assertTrue(homes.is_server(self.server))
        split.initialize_fresh(self.home)
        self.assertEqual(homes.data(self.home), self.server)

    def test_initialize_leaves_existing_data_in_place(self):
        _db(homes.log_db(self.home), [1])
        split.initialize_fresh(self.home)
        self.assertEqual(homes.data(self.home), self.home)
        self.assertFalse(os.path.exists(self.server))
        self.assertEqual(_rows(homes.log_db(self.home)), [1])

    def test_initialize_refuses_a_different_server(self):
        homes.mark_server(self.server)
        with self.assertRaisesRegex(ValueError, "is in use"):
            split.initialize_fresh(self.home)
        self.assertEqual(homes.data(self.home), self.home)
        self.assertTrue(homes.is_server(self.server))


class SplitFilesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = os.path.join(self.tmp.name, "h")
        self.server = homes.server_folder(self.home)
        for i, rel in enumerate(split.DATABASES):
            _db(os.path.join(self.home, rel), [i, i + 10])
        for rel in ("config.toml", os.path.join("apps", "notes", "data", "notes.db"), "lighthouse.db.v2-backup",
                    os.path.join("agents", "coordinator.md")):
            os.makedirs(os.path.dirname(os.path.join(self.home, rel)), exist_ok=True)
            with open(os.path.join(self.home, rel), "w") as f:
                f.write("kept")
        self.said = []

    def test_split_moves_the_databases_and_nothing_else(self):
        self.assertEqual(split.split(self.home, say=self.said.append), 0, self.said)
        self.assertTrue(homes.is_instance(self.home))
        self.assertTrue(homes.is_server(self.server))
        self.assertEqual(homes.data(self.home), self.server)
        for i, rel in enumerate(split.DATABASES):
            self.assertFalse(os.path.exists(os.path.join(self.home, rel)), rel)
            self.assertEqual(_rows(os.path.join(self.server, rel)), [i, i + 10])
        for rel in ("config.toml", os.path.join("apps", "notes", "data", "notes.db"), "lighthouse.db.v2-backup",
                    os.path.join("agents", "coordinator.md")):
            self.assertTrue(os.path.exists(os.path.join(self.home, rel)), f"{rel} moved")
        self.assertEqual(homes.log_db(self.home), os.path.join(self.server, "log.db"))

    def test_join_puts_them_back(self):
        split.split(self.home, say=self.said.append)
        self.assertEqual(split.join(self.home, say=self.said.append), 0, self.said)
        self.assertFalse(homes.is_instance(self.home))
        self.assertFalse(homes.is_server(self.server))
        for i, rel in enumerate(split.DATABASES):
            self.assertEqual(_rows(os.path.join(self.home, rel)), [i, i + 10])
            self.assertFalse(os.path.exists(os.path.join(self.server, rel)))

    def test_what_runs_is_stopped_first_and_started_on_the_server_after(self):
        live = Live()
        split.split(self.home, live=live, say=self.said.append)
        self.assertEqual(live.calls, [("stop_data", self.home), ("start_data", self.server),
                                      ("restart_instance", self.home)])
        live.calls = []
        split.join(self.home, live=live, say=self.said.append)
        self.assertEqual(live.calls, [("stop_data", self.server), ("start_data", self.home),
                                      ("restart_instance", self.home)])

    def test_refused(self):
        os.makedirs(self.server)
        with open(os.path.join(self.server, "x"), "w") as f:
            f.write("x")
        self.assertEqual(split.split(self.home, say=self.said.append), 1)
        self.assertIn("holds something already", self.said[-1])
        self.assertEqual(split.split(self.home, to=os.path.join(self.home, "s"), say=self.said.append), 1)
        self.assertIn("inside the home", self.said[-1])
        other = os.path.join(self.tmp.name, "s2")
        split.split(self.home, to=other, say=self.said.append)
        self.assertEqual(split.split(self.home, say=self.said.append), 1)
        self.assertIn("split already", self.said[-1])
        self.assertEqual(split.split(other, say=self.said.append), 1)
        self.assertIn("server's folder", self.said[-1])
        empty = os.path.join(self.tmp.name, "empty")
        os.makedirs(empty)
        self.assertEqual(split.split(empty, say=self.said.append), 1)
        self.assertIn("no database yet", self.said[-1])
        self.assertEqual(split.join(empty, say=self.said.append), 1)
        self.assertIn("not split", self.said[-1])

    def test_a_split_that_fails_part_way_is_undone(self):
        live = Live()
        real, n = os.rename, [0]

        def rename(a, b):                                             # the third file's rename fails
            n[0] += 1
            if n[0] == 3:
                raise OSError(28, "No space left on device")
            real(a, b)
        with mock.patch.object(split.os, "rename", rename):
            self.assertEqual(split.split(self.home, live=live, say=self.said.append), 1)
        self.assertIn("No space left", self.said[-1])
        self.assertFalse(homes.is_instance(self.home))
        self.assertFalse(homes.is_server(self.server))
        for i, rel in enumerate(split.DATABASES):
            self.assertEqual(_rows(os.path.join(self.home, rel)), [i, i + 10], rel)
        self.assertEqual(live.calls, [("stop_data", self.home), ("start_data", self.home)])


class LiveTest(unittest.TestCase):
    """A whole home whose supervisor runs its log service and db-watch, split and joined by `lighthouse server`."""

    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="gx-split-"))     # (short: the sockets are in the folders)
        self.home = os.path.join(self.tmp, "h")
        self.folder = homes.server_folder(self.home)
        os.makedirs(self.home)
        self.env = dict(ENV, PYTHONPATH=ROOT)
        patch = mock.patch.dict(os.environ)                  # (this home's database service, found by its home)
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop(db.ENV, None)
        sv.start(self.home, env=supervised._env(self.home))
        client = sv.connect(self.home)
        try:
            got = services.start_all(supervised.server_declared(), self.home, client, supervised._env(self.home),
                                     self.home)
        finally:
            client.close()
        self.assertTrue(all(e.answers for e in got), [e.said for e in got])
        self.write(1)

    def tearDown(self):
        for folder in (self.home, self.folder):
            pid = sv.running(folder)
            if pid and pid > 0:
                try:
                    os.killpg(pid, signal.SIGKILL)
                except OSError:
                    pass
        shutil.rmtree(self.tmp, ignore_errors=True)

    def lighthouse(self, *args):
        return subprocess.run([sys.executable, "-P", "-m", "lighthouse.cli", "--home", self.home, *args], cwd=self.tmp,
                              capture_output=True, text=True, timeout=180, env=self.env)

    def write(self, x):
        os.makedirs(os.path.dirname(homes.agents_db(self.home)), exist_ok=True)
        conn = db.connect(homes.agents_db(self.home), home=self.home, isolation_level=None)
        try:
            conn.execute("CREATE TABLE IF NOT EXISTS t (x)")
            conn.execute("INSERT INTO t VALUES (?)", (x,))
        finally:
            conn.close()

    def read(self):
        conn = db.connect(homes.agents_db(self.home), home=self.home, read_only=True)
        try:
            return [r[0] for r in conn.execute("SELECT x FROM t ORDER BY x")]
        finally:
            conn.close()

    def runs_log(self, folder):
        if sv.running(folder) is None:
            return False
        client = sv.connect(folder)
        try:
            return any(p["name"] == "log" and p["state"] in ("running", "waiting") for p in client.list())
        finally:
            client.close()

    def test_split_and_join_while_it_runs(self):
        got = self.lighthouse("server", "split")
        self.assertEqual(got.returncode, 0, got.stderr + got.stdout)
        self.assertTrue(homes.is_instance(self.home))
        self.assertTrue(server.runs(self.folder), "the server's log service does not answer")
        self.assertFalse(self.runs_log(self.home), "the home still runs a log service")
        self.assertIsNotNone(sv.running(self.home), "the home's supervisor ended")
        self.assertTrue(os.path.exists(os.path.join(self.folder, "agents", "agents.db")))
        self.assertEqual(self.read(), [1])
        self.write(2)                                        # (through the server's service now)
        got = self.lighthouse("server", "status")
        self.assertEqual(got.returncode, 0, got.stderr + got.stdout)
        got = self.lighthouse("server", "join")
        self.assertEqual(got.returncode, 0, got.stderr + got.stdout)
        self.assertFalse(homes.is_instance(self.home))
        self.assertTrue(until(lambda: sv.running(self.folder) is None), "the server's supervisor still runs")
        self.assertTrue(until(lambda: self.runs_log(self.home)), "the home's log service did not start again")
        self.assertEqual(self.read(), [1, 2])
        self.assertFalse(os.path.exists(os.path.join(self.folder, "agents", "agents.db")))


def until(test, wait=20.0):
    end = time.time() + wait
    while time.time() < end:
        if test():
            return True
        time.sleep(0.05)
    return bool(test())


if __name__ == "__main__":
    unittest.main()
