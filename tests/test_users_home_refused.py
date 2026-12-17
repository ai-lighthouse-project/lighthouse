"""Under tests the user's own home is refused (lighthouse/core/home.py's UNDER TESTS): the suite marked (GX_TESTING, set by
its guard: a name the tests' stripping of LIGHTHOUSE_* and AG_* leaves), and wherever a command or a service picks its home
-- core's lighthouse_home, point_at and the home kept to, the context side's paths, the CLI, the clients' folder, a
machine's home that defaults to ~/.lighthouse, the SDK's dial -- one of the user's own Lighthouse folders refused, said with
its path, unless the test means it (GX_TESTING_DEFAULT_HOME). The slip it stops (2026-12-09: a test's `lighthouse client
connect` joined the user's own ~/.lighthouse): the command in a process of its own, LIGHTHOUSE_* stripped and no --home,
refused before anything is made or reached. Each test runs with HOME a folder of its own: a guard with a hole would
reach that, never the user's."""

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


class MarkedTest(unittest.TestCase):
    def test_the_suite_is_marked_and_its_clients_folder_moved_off_the_user_s(self):
        self.assertEqual(os.environ.get(homes.TESTING_ENV), "1")
        self.assertTrue(_suite_home.temporary(os.environ["LIGHTHOUSE_CLIENTS"]), os.environ["LIGHTHOUSE_CLIENTS"])


class Base(unittest.TestCase):
    """HOME a folder of the test's own, the user's stood in for; under tests, nothing meant."""

    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="gx-uh-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.user = os.path.join(self.tmp, "user")
        os.makedirs(self.user)
        env = unittest.mock.patch.dict(os.environ, {"HOME": self.user, homes.TESTING_ENV: "1"})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop(homes.DEFAULT_HOME_ENV, None)
        # (the user's own home and clients' folder as Lighthouse takes them where none is said: here, in the stood-in
        # home, ~/.lighthouse and ~/.lighthouse-clients -- core/home.py's own_folder)
        self.own = homes.own_folder(".lighthouse", self.user)
        self.clients = homes.own_folder(".lighthouse-clients", self.user)

    def made_there(self):
        """The Lighthouse folders made in the stood-in home: none, whatever ran."""
        return sorted(n for n in os.listdir(self.user) if n.startswith(".lighthouse"))


class RefusedTest(Base):
    def test_the_user_s_own_folders_refused_said_with_their_path_a_test_s_kept(self):
        for folder in (self.own, self.own + "-server", os.path.join(self.user, ".lighthouse-clients", "srv"),
                       os.path.join(self.own, "agents")):
            with self.assertRaises(homes.UsersHome) as said:
                homes.refused(folder)
            self.assertIn(folder, str(said.exception))
        for kept in (os.path.join(self.tmp, "home"), os.path.join(self.user, ".lighthouse-node"),
                     os.path.join(self.user, ".lighthousex")):
            self.assertEqual(homes.refused(kept), kept)

    def test_the_account_s_own_home_whatever_home_says(self):
        import pwd
        with self.assertRaises(homes.UsersHome):
            homes.refused(os.path.join(pwd.getpwuid(os.getuid()).pw_dir, ".lighthouse"))    # (its path alone, nothing read)

    def test_meant_or_not_under_tests_the_default_is_given(self):
        with unittest.mock.patch.dict(os.environ, {homes.DEFAULT_HOME_ENV: "1"}):
            self.assertEqual(homes.lighthouse_home({}), self.own)
        with unittest.mock.patch.dict(os.environ, {homes.TESTING_ENV: "0"}):
            self.assertEqual(homes.lighthouse_home({}), self.own)

    def test_refused_wherever_a_home_is_picked(self):
        with self.assertRaises(homes.UsersHome):
            homes.lighthouse_home({})
        self.assertEqual(homes.lighthouse_home({"LIGHTHOUSE_HOME": self.tmp}), self.tmp)
        was = homes.lighthouse()
        with self.assertRaises(homes.UsersHome):
            homes.point_at(self.own)
        self.assertEqual(homes.lighthouse(), was, "the home kept to as it was")
        with unittest.mock.patch.object(homes, "HOME", self.own), unittest.mock.patch.object(homes, "LIGHTHOUSE", self.own):
            for picked in (homes.lighthouse, homes.groups_dir, homes.agent_folder, homes.agent_database):   # (the
                with self.assertRaises(homes.UsersHome, msg=picked.__name__):                           # default
                    picked()                                                                             # read at import)
        from lighthouse.agents.context.store import paths
        with unittest.mock.patch.object(paths, "TRACE_DIR", os.path.join(self.own, "groups")):
            with self.assertRaises(homes.UsersHome):
                paths.context_db()
        from lighthouse.cli import config
        from lighthouse.core.machines import client as C
        with unittest.mock.patch.dict(os.environ):
            os.environ.pop("LIGHTHOUSE_HOME", None)
            os.environ.pop(C.ENV, None)
            with self.assertRaises(homes.UsersHome):
                config.home()
            with self.assertRaises(homes.UsersHome) as said:
                C.folder_of("srv")
            self.assertIn(self.clients, str(said.exception))
        self.assertEqual(self.made_there(), [])

    def test_a_machine_s_home_that_defaults_to_the_user_s_own_refused_as_said(self):
        from lighthouse.core.machines import servers
        from lighthouse.utils import rpc
        for none_said in (None, "", "~/.lighthouse"):
            with self.assertRaises(rpc.Invalid) as said:
                servers._home_there(none_said)
            self.assertIn(os.path.join(self.user, ".lighthouse"), str(said.exception))   # (another machine's default)
        self.assertEqual(servers._home_there("/srv/.lighthouse"), "/srv/.lighthouse")

    def test_the_sdk_s_dial_never_reads_the_user_s_own_and_dials_no_more(self):
        from lighthouse_app import dial
        os.makedirs(os.path.join(self.own, "run"))
        with open(os.path.join(self.own, "run", "address.json"), "w") as fh:
            fh.write('{"url": "http://127.0.0.1:9"}')
        with unittest.mock.patch.dict(os.environ):
            for name in (dial.HOME_ENV, dial.URL_ENV):
                os.environ.pop(name, None)
            with self.assertRaises(dial.UsersHome) as said:
                dial.address()
            self.assertIn(self.own, str(said.exception))
            told = []
            dialer = dial.Dialer(None, lambda reader, writer: True, told.append)
            self.assertFalse(dialer.dial())
            self.assertTrue(dialer.stopped.is_set())
            self.assertIn(self.own, told[0])
            with unittest.mock.patch.dict(os.environ, {dial.DEFAULT_HOME_ENV: "1"}):
                self.assertEqual(dial.address(), "http://127.0.0.1:9")


class HomeBaseEndsTest(Base):
    """An app's own tests, run as its repository's CI runs them -- LIGHTHOUSE_HOME not set, so the home kept to as Lighthouse
    was imported is the user's own: a HomeBase test runs on its home, and ends with the process kept to the home before
    it again, as it was -- not refused, nothing of it opened or made. (2026-12-10: every app repository's CI failed its
    first HomeBase test so, its tearDown pointing back at ~/.lighthouse under GX_TESTING.)"""

    def test_a_home_base_test_ends_kept_to_the_home_before_it(self):
        from lighthouse.testing import HomeBase
        seen = []

        class Inner(HomeBase):
            def test_on_its_own(inner):
                seen.append((homes.lighthouse(), inner.home))

        kept = unittest.mock.patch.object(homes, "LIGHTHOUSE", self.own)
        with kept, unittest.mock.patch.object(homes, "HOME", self.own):
            result = unittest.TestResult()
            unittest.defaultTestLoader.loadTestsFromTestCase(Inner).run(result)
            self.assertEqual([str(e) for _, e in result.errors + result.failures], [])
            self.assertEqual((homes.LIGHTHOUSE, homes.HOME), (self.own, self.own))
        ((kept_in_it, its), ) = seen
        self.assertEqual(kept_in_it, its)
        self.assertFalse(homes.users_own(its), its)
        self.assertEqual(self.made_there(), [])

class CommandTest(Base):
    """The slip of 2026-12-09, again: `lighthouse client connect` in a process of its own, LIGHTHOUSE_* and AG_* stripped (as
    the tests strip them), no --home -- refused, ~/.lighthouse said, before anything is made or reached."""

    def run_lighthouse(self, *argv, **env):
        clean = {k: v for k, v in os.environ.items() if not k.startswith(("LIGHTHOUSE_", "AG_"))}
        clean.update(PYTHONPATH=ROOT, HOME=self.user, **{homes.TESTING_ENV: "1"}, **env)
        return subprocess.run([sys.executable, "-P", "-m", "lighthouse.cli", *argv], env=clean, cwd=self.tmp,
                              capture_output=True, text=True, timeout=120)

    def setUp(self):
        super().setUp()
        self.reached = os.path.join(self.tmp, "reached")
        self.ssh = os.path.join(self.tmp, "ssh")              # (the server's machine, reached: said in `reached`)
        with open(self.ssh, "w") as fh:
            fh.write(f"#!/bin/sh\ntouch {self.reached}\nexit 1\n")
        os.chmod(self.ssh, 0o755)

    def test_no_home_said_refused_nothing_made_or_reached(self):
        got = self.run_lighthouse("client", "connect", "srv", self.ssh, "srv", "python3")
        self.assertEqual(got.returncode, 1, got)
        self.assertIn(f"lighthouse: {self.own} is the user's own Lighthouse folder", got.stderr)
        self.assertEqual(self.made_there(), [], "nothing made in the user's home")
        self.assertFalse(os.path.exists(self.reached), "the server's machine never reached")

    def test_its_home_said_and_the_clients_folder_not_refused_there_too(self):
        home = os.path.join(self.tmp, "home")
        os.makedirs(home)
        got = self.run_lighthouse("client", "connect", "srv", self.ssh, "srv", "python3", LIGHTHOUSE_HOME=home)
        self.assertEqual(got.returncode, 1, got)
        self.assertIn(f"lighthouse: {self.clients} is the user's own Lighthouse folder", got.stderr)
        self.assertEqual(self.made_there(), [])
        self.assertFalse(os.path.exists(self.reached))

    def test_help_is_no_home_s(self):
        got = self.run_lighthouse("--help")
        self.assertEqual(got.returncode, 0, got)


if __name__ == "__main__":
    unittest.main()
