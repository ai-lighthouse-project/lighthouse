"""The names since the rename to Lighthouse, beside those before it (RENAME.md, stage C1): a setting given as
LIGHTHOUSE_<X> read as GALAXIA_<X> (galaxia/__init__.py), and the user's own folders -- ~/.galaxia where that is a folder
of its own from before, else ~/.lighthouse -- wherever a default is taken (core/home.py's `own_folder` and its
standard-library copies: agapps, the file rules, the Python SDK's dial)."""

import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from galaxia.cli.pylib import agapps  # noqa: E402
from galaxia.core import home  # noqa: E402
from galaxia.utils.files import rules  # noqa: E402
from galaxia_app import dial  # noqa: E402


def settings_seen(**env: str) -> str:
    """What a process that imports galaxia sees of GALAXIA_HOME and LIGHTHOUSE_HOME, started with `env` (no other
    GALAXIA_ or LIGHTHOUSE_ setting)."""
    clean = {k: v for k, v in os.environ.items() if not k.startswith(("GALAXIA_", "LIGHTHOUSE_"))}
    got = subprocess.run([sys.executable, "-c", "import galaxia, os; "
                          "print(os.environ.get('GALAXIA_HOME'), os.environ.get('LIGHTHOUSE_HOME'))"],
                         env={**clean, "PYTHONPATH": ROOT, **env}, capture_output=True, text=True, timeout=60)
    assert got.returncode == 0, got.stderr
    return got.stdout.strip()


class SettingsTest(unittest.TestCase):
    def test_a_setting_by_its_new_name_is_read_as_the_old_and_given_no_process_after(self):
        self.assertEqual(settings_seen(LIGHTHOUSE_HOME="/h/new"), "/h/new None")
        self.assertEqual(settings_seen(GALAXIA_HOME="/h/old"), "/h/old None")

    def test_both_given_the_old_name_s_is_kept(self):
        # what the platform or a test set for the process it starts, never outweighed by one inherited
        self.assertEqual(settings_seen(GALAXIA_HOME="/h/test", LIGHTHOUSE_HOME="/h/user"), "/h/test None")


class OwnFolderTest(unittest.TestCase):
    def setUp(self):
        self.user = tempfile.mkdtemp(prefix="gx-own-")
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", self.user], check=False))

    def folder(self, name: str) -> str:
        return os.path.join(self.user, name)

    def test_the_folder_of_before_while_it_is_one_of_its_own_else_its_name_now(self):
        own = home.own_folder
        self.assertEqual(own(".galaxia", self.user), self.folder(".lighthouse"))          # none: its name now
        os.mkdir(self.folder(".lighthouse"))
        self.assertEqual(own(".galaxia", self.user), self.folder(".lighthouse"))
        os.mkdir(self.folder(".galaxia"))
        self.assertEqual(own(".galaxia", self.user), self.folder(".galaxia"))             # the user's of before: it
        self.assertEqual(own(".galaxia-server", self.user), self.folder(".lighthouse-server"))
        self.assertEqual(own(".galaxia-clients", self.user), self.folder(".lighthouse-clients"))
        os.rmdir(self.folder(".galaxia"))
        os.symlink(self.folder(".lighthouse"), self.folder(".galaxia"))                     # moved, a link left
        self.assertEqual(own(".galaxia", self.user), self.folder(".lighthouse"))

    def test_the_user_s_own_folders_by_both_names_are_refused_under_tests(self):
        for name in (".galaxia", ".lighthouse", ".galaxia-server", ".lighthouse-server", ".galaxia-clients",
                     ".lighthouse-clients"):
            self.assertIn(name, home.OWN_FOLDERS)

    def test_each_copy_of_the_rule_takes_the_same(self):
        """agapps', the file rules' and the Python SDK's (standard library only: no import of core), each as `own_folder`
        takes it, with $HOME the test's own folder; and a home named by the setting, by either of its names."""
        with mock.patch.dict(os.environ, {"HOME": self.user}):
            for galaxia in (False, True):
                if galaxia:
                    os.mkdir(self.folder(".galaxia"))
                want = home.own_folder(".galaxia", self.user)
                with mock.patch.dict(os.environ, {}, clear=False):
                    for name in ("GALAXIA_HOME", "LIGHTHOUSE_HOME"):
                        os.environ.pop(name, None)
                    self.assertEqual(agapps._home(), want)
                    self.assertEqual(rules.galaxia_home(), want)
                    self.assertEqual(dial.home_folder(), want)
            with mock.patch.dict(os.environ, {"LIGHTHOUSE_HOME": "/h/new"}):
                os.environ.pop("GALAXIA_HOME", None)
                self.assertEqual(agapps._home(), "/h/new")
                self.assertEqual(dial.home_folder(), "/h/new")
            with mock.patch.dict(os.environ, {"LIGHTHOUSE_URL": "http://127.0.0.1:1/"}):
                os.environ.pop("GALAXIA_URL", None)
                self.assertEqual(dial.address(), "http://127.0.0.1:1")


if __name__ == "__main__":
    unittest.main()
