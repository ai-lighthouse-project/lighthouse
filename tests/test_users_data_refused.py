"""Under tests a home's data in the user's own Lighthouse folder is refused (lighthouse/core/home.py's UNDER TESTS): the slip
it stops (2026-12-10) -- a rehearsal copied ~/.lighthouse to a scratch home and ran it with lighthouse.testing.Platform; its
data.json still named ~/.lighthouse-server, so its services wrote the user's live agents.db and started a router under the
user's own server's supervisor. Replayed with HOME a folder of the test's own, its .lighthouse-server the user's stood in
for: the scratch home's data refused, said with data.json's path and the folder it names; its sockets -- the
supervisor's, the database service's, the log's, the router's -- refused; a socket a variable names there refused;
lighthouse.testing.Platform marks what it starts as under tests and refuses such a home before anything starts; nothing
is made in the stand-in. A home whose data is a test's own, and the user's own where a test means it, kept."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.core import home as homes  # noqa: E402
from lighthouse.core.clients import log as log_client  # noqa: E402
from lighthouse.core.clients import supervisor as sv  # noqa: E402
from lighthouse.core.db import client as db  # noqa: E402


class DataRefusedTest(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="gx-ud-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.user = os.path.join(self.tmp, "user")
        self.server = os.path.join(self.user, ".lighthouse-server")          # the user's server, stood in for
        os.makedirs(os.path.join(self.server, "run"))
        homes.mark_server(self.server)
        env = unittest.mock.patch.dict(os.environ, {"HOME": self.user, homes.TESTING_ENV: "1"})
        env.start()
        self.addCleanup(env.stop)
        for k in (homes.DEFAULT_HOME_ENV, db.ENV, log_client.ENV, "LIGHTHOUSE_SUPERVISOR", "LIGHTHOUSE_SUPERVISOR_TOKEN"):
            os.environ.pop(k, None)
        self.copy = os.path.join(self.tmp, "rehearsal", "home")              # a scratch copy of ~/.lighthouse
        os.makedirs(self.copy)
        with open(os.path.join(self.copy, homes.DATA_FILE), "w") as f:
            json.dump({"folder": self.server}, f)
        self.before = sorted(os.listdir(self.server))

    def test_the_copy_s_data_and_sockets_refused_said_with_their_paths(self):
        with self.assertRaises(homes.UsersHome) as said:
            homes.data(self.copy)
        self.assertIn(os.path.join(self.copy, homes.DATA_FILE), str(said.exception))
        self.assertIn(self.server, str(said.exception))
        with self.assertRaises(homes.UsersHome):
            homes.data(self.copy)                        # (read again from what it kept: refused all the same)
        for sock in (homes.db_socket, homes.log_socket, homes.router_socket, homes.agents_db, homes.log_db):
            with self.assertRaises(homes.UsersHome, msg=sock.__name__):
                sock(self.copy)
        for sock in (homes.supervisor_socket, homes.db_socket, homes.log_socket, homes.router_socket):
            with self.assertRaises(homes.UsersHome, msg=sock.__name__):
                sock(self.server)                        # (the server's own folder, given as a home)
        self.assertEqual(sorted(os.listdir(self.server)), self.before)

    def test_a_socket_a_variable_names_there_refused(self):
        there = os.path.join(self.server, "run", "db.sock")
        with self.assertRaises(homes.UsersHome) as said:
            db.socket_for(os.path.join(self.tmp, "x.db"), env={db.ENV: there})
        self.assertIn(db.ENV, str(said.exception))
        with self.assertRaises(homes.UsersHome):
            log_client.socket_of({log_client.ENV: os.path.join(self.server, "run", "log.sock")})
        with self.assertRaises(sv.UsersHome):
            sv.supervised({"LIGHTHOUSE_SUPERVISOR": os.path.join(self.server, "run", "supervisor.sock"),
                           "LIGHTHOUSE_SUPERVISOR_TOKEN": "t"})
        with self.assertRaises(sv.UsersHome):
            sv.connect(self.server, token="t")           # (dialed: refused before it is reached)
        with self.assertRaises(sv.UsersHome):
            sv.raw(os.path.join(self.server, "run", "supervisor.sock"), "t", "stream")

    def test_a_test_s_own_data_and_the_meant_user_s_kept(self):
        mine = os.path.join(self.tmp, "server")
        os.makedirs(mine)
        with open(os.path.join(self.copy, homes.DATA_FILE), "w") as f:
            json.dump({"folder": mine}, f)
        os.utime(os.path.join(self.copy, homes.DATA_FILE), (1, 1))
        self.assertEqual(homes.data(self.copy), mine)
        self.assertEqual(homes.db_socket(self.copy), homes.socket_path(mine, homes.DB_SOCKET))
        with open(os.path.join(self.copy, homes.DATA_FILE), "w") as f:
            json.dump({"folder": self.server}, f)
        os.utime(os.path.join(self.copy, homes.DATA_FILE), (2, 2))
        with unittest.mock.patch.dict(os.environ, {homes.DEFAULT_HOME_ENV: "1"}):
            self.assertEqual(homes.data(self.copy), self.server)
        with unittest.mock.patch.dict(os.environ, {homes.TESTING_ENV: "0"}):
            self.assertEqual(homes.data(self.copy), self.server)
        self.assertEqual(sv.refused(os.path.join(mine, "run", "supervisor.sock")),
                         os.path.join(mine, "run", "supervisor.sock"))

    def test_the_slip_replayed_lighthouse_testing_platform_refuses_it_before_anything_starts(self):
        """In a process of its own, as the rehearsal ran it: no GX_TESTING set by the caller, LIGHTHOUSE_* stripped."""
        env = {k: v for k, v in os.environ.items() if not k.startswith(("LIGHTHOUSE_", "AG_", "GX_"))}
        env.update(HOME=self.user, PYTHONPATH=ROOT)
        script = ("import sys\nfrom lighthouse.testing.platform import Platform\n"
                  "try:\n    Platform(home=sys.argv[1])\nexcept Exception as e:\n    print('REFUSED', e)\n"
                  "else:\n    print('STARTED')\n")
        out = subprocess.run([sys.executable, "-c", script, self.copy], env=env, cwd=ROOT, capture_output=True,
                             text=True, timeout=120)
        self.assertIn("REFUSED", out.stdout, out.stdout + out.stderr)
        self.assertIn(self.server, out.stdout)
        self.assertEqual(sorted(os.listdir(self.server)), self.before, "nothing made in the user's server")
        self.assertFalse(os.path.exists(os.path.join(self.copy, "run")), "nothing started for the copy")


    def test_update_plan_refused_in_one_line_and_given_a_clients_folder_of_its_own(self):
        """(2026-12-10, the conformance gate's update.plan) `lighthouse update --plan` under tests with no clients' folder
        of its own reads the user's ~/.lighthouse-clients: refused, in one line naming GX_TESTING_DEFAULT_HOME -- not a
        traceback, whose source line showed {DEFAULT_HOME_ENV} -- and with one of its own, a plan."""
        env = {k: v for k, v in os.environ.items() if not k.startswith(("LIGHTHOUSE_", "AG_", "GX_"))}
        env.update(HOME=self.user, PYTHONPATH=ROOT, GX_TESTING="1")
        mine = os.path.join(self.tmp, "home")
        cmd = [sys.executable, "-m", "lighthouse.cli.update", "--home", mine, "--plan", "--json", "--no-fetch"]
        out = subprocess.run(cmd, env=env, cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual(out.returncode, 2, out.stdout + out.stderr)
        self.assertNotIn("Traceback", out.stderr)
        self.assertEqual(len(out.stderr.strip().splitlines()), 1, out.stderr)
        self.assertIn(homes.own_folder(".lighthouse-clients", self.user), out.stderr)   # (here: ~/.lighthouse-clients)
        self.assertIn("GX_TESTING_DEFAULT_HOME=1", out.stderr)
        env["LIGHTHOUSE_CLIENTS"] = os.path.join(self.tmp, "clients")
        out = subprocess.run(cmd, env=env, cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertNotIn("is the user's own", out.stderr)
        self.assertNotIn("Traceback", out.stderr)

    def test_lighthouse_testing_platform_gives_a_clients_folder_of_its_own(self):
        from lighthouse.testing import platform as tp
        own = os.path.join(self.tmp, "srv-dir")
        with unittest.mock.patch.dict(os.environ):
            os.environ.pop(tp.CLIENTS_ENV, None)                    # (the suite's own: not what this asks)
            self.assertEqual(tp._clients_folder(own), os.path.join(own, "clients"))
        with unittest.mock.patch.dict(os.environ, {tp.CLIENTS_ENV: os.path.join(self.user, ".lighthouse-clients")}):
            self.assertEqual(tp._clients_folder(own), os.path.join(own, "clients"))      # (the user's: never)
        with unittest.mock.patch.dict(os.environ, {tp.CLIENTS_ENV: os.path.join(self.tmp, "c")}):
            self.assertEqual(tp._clients_folder(own), os.path.join(self.tmp, "c"))


if __name__ == "__main__":
    unittest.main()
