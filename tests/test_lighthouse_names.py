"""The names since the rename to Lighthouse (DESIGN.md, "Lighthouse, not Galaxia"), one each: no tracked path or text is
moved or changed by the rename's last pass (tools/rename/rename_c2.py, rerunnable: a branch made before it is brought up
to date by running it), and the user's own folders -- ~/.lighthouse, else LIGHTHOUSE_HOME -- wherever a default is
taken (core/home.py's `own_folder` and its standard-library copies: agapps, the file rules, the Python SDK's dial)."""

import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.cli.pylib import agapps  # noqa: E402
from lighthouse.core import home  # noqa: E402
from lighthouse.utils.files import rules  # noqa: E402
from lighthouse_app import dial  # noqa: E402


def rename_c2():
    spec = importlib.util.spec_from_file_location("rename_c2", os.path.join(ROOT, "tools", "rename", "rename_c2.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class RenamedTest(unittest.TestCase):
    def test_the_rename_s_last_pass_changes_nothing_here(self):
        r = rename_c2()
        files = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout.decode()
        moved, changed = [], []
        for path in filter(None, files.split("\0")):
            if r.SKIP.search(path):
                continue
            if r.moved_to(path) != path:
                moved.append(path)
            if path in r.KEEP_FILES or not os.path.isfile(os.path.join(ROOT, path)):
                continue
            try:
                with open(os.path.join(ROOT, path), encoding="utf-8", newline="") as fh:
                    text = fh.read()
            except (UnicodeDecodeError, OSError):
                continue
            if r.renamed_file(path, text) != text:
                changed.append(path)
        self.assertEqual((moved, changed), ([], []),
                         "named as before the rename: run `python3 tools/rename/rename_c2.py` from the checkout's root")

    def test_what_it_keeps_is_the_old_name_s_on_purpose(self):
        r = rename_c2()
        self.assertEqual(r.renamed("https://ai-lighthouse-project.github.io/posts/galaxia/ galaxia-hq"),
                         "https://ai-lighthouse-project.github.io/posts/lighthouse/ galaxia-hq")   # (the site's too)
        self.assertEqual(r.renamed("import galaxia_app; GALAXIA_HOME; FakeGalaxia; @galaxia/ui; ~/.galaxia-server"),
                         "import lighthouse_app; LIGHTHOUSE_HOME; FakeLighthouse; @lighthouse/ui; ~/.lighthouse-server")


class OwnFolderTest(unittest.TestCase):
    def setUp(self):
        self.user = tempfile.mkdtemp(prefix="lh-own-")
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", self.user], check=False))

    def test_the_user_s_own_folders(self):
        self.assertEqual(home.own_folder(".lighthouse", self.user), os.path.join(self.user, ".lighthouse"))
        self.assertEqual(home.OWN_FOLDERS, (".lighthouse", ".lighthouse-server", ".lighthouse-clients"))

    def test_each_copy_of_the_rule_takes_the_same(self):
        """agapps', the file rules' and the Python SDK's (standard library only: no import of core), each as `own_folder`
        takes it, with $HOME the test's own folder; and a home named by the setting."""
        with mock.patch.dict(os.environ, {"HOME": self.user}):
            want = home.own_folder(".lighthouse", self.user)
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("LIGHTHOUSE_HOME", None)
                self.assertEqual(agapps._home(), want)
                self.assertEqual(rules.lighthouse_home(), want)
                self.assertEqual(dial.home_folder(), want)
            with mock.patch.dict(os.environ, {"LIGHTHOUSE_HOME": "/h/new"}):
                self.assertEqual(agapps._home(), "/h/new")
                self.assertEqual(rules.lighthouse_home(), "/h/new")
                self.assertEqual(dial.home_folder(), "/h/new")
            with mock.patch.dict(os.environ, {"LIGHTHOUSE_URL": "http://127.0.0.1:1/"}):
                self.assertEqual(dial.address(), "http://127.0.0.1:1")


if __name__ == "__main__":
    unittest.main()
