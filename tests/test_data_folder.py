"""A home's data folder (DESIGN.md, step 42: the home split): core/home.py's `data` and what is found through it --
a home with no data.json whole, as before; one with it, its databases and the log and database services' sockets in
the folder it names."""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.core import home as homes  # noqa: E402
from lighthouse.core.clients import log as log_client  # noqa: E402
from lighthouse.core.db import client as db  # noqa: E402


class DataFolderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = os.path.join(self.tmp.name, "h")
        self.server = os.path.join(self.tmp.name, "h-server")
        os.makedirs(self.home)

    def tearDown(self):
        self.tmp.cleanup()

    def test_a_whole_home_keeps_everything_where_it_was(self):
        h = self.home
        self.assertEqual(homes.data(h), h)
        self.assertFalse(homes.is_instance(h))
        self.assertEqual(homes.log_db(h), os.path.join(h, "log.db"))
        self.assertEqual(homes.context_db(h), os.path.join(h, "agents", "context.db"))
        self.assertEqual(homes.agents_db(h), os.path.join(h, "agents", "agents.db"))
        self.assertEqual(homes.log_socket(h), homes.socket_path(h, "log.sock"))
        self.assertEqual(homes.db_socket(h), homes.socket_path(h, "db.sock"))
        self.assertEqual(homes.log_lock(h), os.path.join(h, "run", "log.lock"))

    def test_an_instance_finds_its_data_in_its_servers_folder(self):
        homes.point_data(self.home, self.server)
        h, s = self.home, self.server
        self.assertTrue(homes.is_instance(h))
        self.assertEqual(homes.data(h), s)
        self.assertEqual(homes.log_db(h), os.path.join(s, "log.db"))
        self.assertEqual(homes.context_db(h), os.path.join(s, "agents", "context.db"))
        self.assertEqual(homes.agents_db(h), os.path.join(s, "agents", "agents.db"))
        self.assertEqual(homes.log_socket(h), homes.socket_path(s, "log.sock"))
        self.assertEqual(homes.db_socket(h), homes.socket_path(s, "db.sock"))
        self.assertEqual(homes.log_lock(h), os.path.join(s, "run", "log.lock"))
        # what the instance keeps of its own stays in it
        self.assertEqual(homes.agents_socket(h), homes.socket_path(h, "lighthouse.sock"))
        self.assertEqual(homes.supervisor_socket(h), homes.socket_path(h, "supervisor.sock"))
        self.assertEqual(homes.context_socket(h), homes.socket_path(h, "context.sock"))
        # the server's own folder is whole to itself
        self.assertEqual(homes.data(s), s)

    def test_a_relative_folder_is_the_homes(self):
        with open(os.path.join(self.home, homes.DATA_FILE), "w") as f:
            json.dump({"folder": "../h-server"}, f)
        self.assertEqual(homes.data(self.home), self.server)

    def test_a_change_to_data_json_is_seen(self):
        homes.point_data(self.home, self.server)
        self.assertEqual(homes.data(self.home), self.server)
        other = os.path.join(self.tmp.name, "elsewhere")
        homes.point_data(self.home, other)
        self.assertEqual(homes.data(self.home), other)
        homes.point_data(self.home, None)
        self.assertEqual(homes.data(self.home), self.home)
        self.assertFalse(homes.is_instance(self.home))

    def test_a_data_json_that_cant_be_read_is_an_error_not_a_whole_home(self):
        path = os.path.join(self.home, homes.DATA_FILE)
        for text in ("{not json", json.dumps({"folder": ""}), json.dumps(["x"])):
            with open(path, "w") as f:
                f.write(text)
            os.utime(path, ns=(1, len(text)))           # (another key than the last: read again)
            with self.assertRaises(RuntimeError) as got:
                homes.data(self.home)
            self.assertIn(path, str(got.exception))

    def test_a_server_folder_is_marked(self):
        self.assertFalse(homes.is_server(self.server))
        homes.mark_server(self.server)
        self.assertTrue(homes.is_server(self.server))
        self.assertFalse(homes.is_instance(self.server))
        self.assertEqual(homes.server_folder(self.home), self.server)
        self.assertEqual(homes.server_folder(self.home + os.sep), self.server)

    def test_a_long_server_folder_moves_its_sockets_as_a_homes(self):
        deep = os.path.join(self.tmp.name, *(["d" * 30] * 5))
        homes.point_data(self.home, deep)
        sock = homes.db_socket(self.home)
        self.assertEqual(sock, homes.socket_path(deep, "db.sock"))
        self.assertLess(len(sock.encode()), homes.SOCKET_MAX)


class InstanceServicesTest(unittest.TestCase):
    """The log service (and the database service in its process) started for an instance -- with its --home, as a
    test's harness may -- serves the server's folder: its sockets, its lock and every database there, nothing in the
    instance."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = os.path.join(self.tmp.name, "h")
        self.server = homes.server_folder(self.home)
        os.makedirs(self.home)
        homes.mark_server(self.server)
        homes.point_data(self.home, self.server)
        patch = mock.patch.dict(os.environ)             # (this test's service, found by its home: not the suite's)
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop(db.ENV, None)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("LIGHTHOUSE_", "AG_")) and k != "PYTHONPATH"}
        env["PYTHONPATH"] = ROOT
        self.out = open(os.path.join(self.tmp.name, "service.log"), "w")
        self.addCleanup(self.out.close)
        self.proc = subprocess.Popen([sys.executable, "-P", "-m", "lighthouse.core.log.service", "--home", self.home],
                                     cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=self.out,
                                     stderr=subprocess.STDOUT)
        self.addCleanup(self._stop)
        self.assertTrue(db.wait_for(homes.db_socket(self.home), 15), "no database service")

    def _stop(self):
        self.proc.terminate()
        try:
            self.proc.wait(10)
        except subprocess.TimeoutExpired:
            self.proc.kill()

    def test_it_serves_the_servers_folder(self):
        self.assertTrue(log_client.wait_for(homes.log_socket(self.home), 15), "no log service")
        self.assertEqual(homes.log_socket(self.home), homes.socket_path(self.server, homes.LOG_SOCKET))
        self.assertTrue(os.path.exists(os.path.join(self.server, "run", homes.LOG_LOCK)))
        os.makedirs(os.path.dirname(homes.agents_db(self.home)), exist_ok=True)     # (as agents/db.py's write does)
        conn = db.connect(homes.agents_db(self.home), home=self.home, isolation_level=None)
        try:
            conn.execute("CREATE TABLE t (x)")
            conn.execute("INSERT INTO t VALUES (1)")
            self.assertEqual(conn.execute("SELECT x FROM t").fetchall(), [(1,)])
        finally:
            conn.close()
        self.assertTrue(os.path.exists(os.path.join(self.server, "agents", "agents.db")))
        for name in ("log.db", "lighthouse.db", os.path.join("agents", "agents.db"), os.path.join("agents", "context.db"),
                     os.path.join("run", homes.LOG_LOCK)):
            self.assertFalse(os.path.exists(os.path.join(self.home, name)), f"{name} made in the instance")


class UnreadableDataJsonTest(unittest.TestCase):
    """An instance's data.json that can't be read, said by the `lighthouse` command in one line -- its path and what is
    wrong -- before any command trips on it (cli/main.py): no traceback, nothing made in the home."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = os.path.join(self.tmp.name, "h")
        os.makedirs(self.home)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("LIGHTHOUSE_", "AG_")) and k != "PYTHONPATH"}
        self.env["PYTHONPATH"] = ROOT

    def test_restart_and_status_say_it_in_one_line(self):
        path = os.path.join(self.home, homes.DATA_FILE)
        for text, said in (("{not json", "can't be read (Expecting property name"),
                           (json.dumps({"folder": ""}), "names no folder"),
                           (json.dumps(["x"]), "can't be read")):
            with open(path, "w") as f:
                f.write(text)
            for command in (["status"], ["restart"], ["server", "status"]):
                with self.subTest(text=text, command=command):
                    got = subprocess.run([sys.executable, "-P", "-m", "lighthouse.cli", "--home", self.home, *command],
                                         cwd=self.tmp.name, env=self.env, capture_output=True, text=True, timeout=60)
                    self.assertEqual(got.returncode, 1, got.stdout + got.stderr)
                    lines = got.stderr.strip().splitlines()
                    self.assertEqual(len(lines), 1, got.stderr)
                    self.assertTrue(lines[0].startswith(f"lighthouse: {path} "), lines[0])
                    self.assertIn(said, lines[0])
                    self.assertNotIn("Traceback", got.stdout + got.stderr)
                    self.assertEqual(os.listdir(self.home), [homes.DATA_FILE])     # (nothing made in the home)


if __name__ == "__main__":
    unittest.main()
