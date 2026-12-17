"""The suite never writes the user's own home (tests/_suite_home): run as CI and the usual command run it, with
LIGHTHOUSE_HOME naming a stand-in for the user's real ~/.lighthouse, the tests that wrote into the default home before leave it
byte for byte as it was -- the recorded runs' replays (chat_replay.py), whose views
kept what git did in the home's database (the platform's then, the agent layer's now), and the state follower's, whose
thread kept its states on in the home its test had put back; and the guard runs before any test module is imported.
Run on its own -- by name from the repository's root or from tests/, as a script -- a test module is guarded the same
(each imports the guard first: tests/selection/checks.py checks it)."""

import ast
import hashlib
import os
import sqlite3
import subprocess
import sys
import tempfile
import textwrap
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TESTS)
sys.path.insert(0, ROOT)
sys.path.insert(0, TESTS)

import _suite_home  # noqa: E402
from _suite_home import files  # noqa: E402

#: The test modules that wrote into the default home.
WROTE_THE_HOME = ("test_chat_runs", "test_chat_view", "test_state_follow")


def contents(folder: str) -> dict:
    """Every file and folder under `folder`: {its path in it: its bytes' hash, or None for a folder}."""
    out = {}
    for parent, folders, files in os.walk(folder):
        for name in folders:
            out[os.path.relpath(os.path.join(parent, name), folder)] = None
        for name in files:
            path = os.path.join(parent, name)
            with open(path, "rb") as fh:
                out[os.path.relpath(path, folder)] = hashlib.sha256(fh.read()).hexdigest()
    return out


def lighthouse_stand_in(folder: str) -> str:
    """A Lighthouse home laid out as a user's is -- its settings, a group's, the agent layer's database with a row of its
    own, an app's data, the platform's database -- at `folder`."""
    os.makedirs(os.path.join(folder, "groups"))
    with open(os.path.join(folder, "config.toml"), "w") as fh:
        fh.write('[context.model]\nmodel = "claude-code/sonnet"\n')
    with open(os.path.join(folder, "groups", "g.toml"), "w") as fh:
        fh.write('policy = "proactive_context_manager"\n')
    os.makedirs(os.path.join(folder, "agents"))
    conn = sqlite3.connect(os.path.join(folder, "agents", "agents.db"))
    conn.execute("CREATE TABLE git_read (db TEXT PRIMARY KEY, last INTEGER NOT NULL, mark TEXT NOT NULL, "
                 "rules INTEGER NOT NULL)")
    conn.execute("INSERT INTO git_read VALUES ('/the/user/s/own.db', 1, 'm', 1)")
    conn.commit()
    conn.close()
    os.makedirs(os.path.join(folder, "apps", "notes", "data"))
    with open(os.path.join(folder, "apps", "notes", "data", "page.md"), "w") as fh:
        fh.write("- milk\n")
    conn = sqlite3.connect(os.path.join(folder, "lighthouse.db"))
    conn.execute("CREATE TABLE saved (group_name TEXT NOT NULL, channel TEXT NOT NULL, at TEXT NOT NULL)")
    conn.execute("INSERT INTO saved VALUES ('g', 'c1', 'then')")
    conn.commit()
    conn.close()
    return folder


def unittest_run(env: dict, *args: str) -> subprocess.CompletedProcess:
    """`python -m unittest <args>` in tests/, on `env`'s LIGHTHOUSE_HOME."""
    env = dict(env, PYTHONPATH=os.pathsep.join(p for p in (os.path.dirname(TESTS), env.get("PYTHONPATH")) if p))
    for name in ("LIGHTHOUSE_PLATFORM", "LIGHTHOUSE_AGENT"):
        env.pop(name, None)
    return subprocess.run([sys.executable, "-m", "unittest", *args], cwd=TESTS, env=env, capture_output=True, text=True,
                          timeout=600)


class GuardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_the_tests_that_wrote_the_default_home_leave_a_user_s_home_as_it_was(self):
        """As the suite is run -- `discover -s . -t .` -- for each of them (`-p`): the user's ~/.lighthouse."""
        lighthouse = lighthouse_stand_in(os.path.join(self.tmp.name, "user", ".lighthouse"))
        before = contents(lighthouse)
        for module in WROTE_THE_HOME:
            ran = unittest_run(dict(os.environ, LIGHTHOUSE_HOME=lighthouse, **{_suite_home.NOT_TEMPORARY: lighthouse}),
                               "discover", "-s", ".", "-t", ".", "-p", module + ".py")
            self.assertEqual(ran.returncode, 0, ran.stderr[-3000:])
            self.assertRegex(ran.stderr, r"Ran [1-9]\d* tests")
            self.assertEqual(ran.stderr.count(f"LIGHTHOUSE_HOME ({lighthouse}) is not a temporary folder"), 1)   # said once
        self.assertEqual(contents(lighthouse), before)

    def test_run_by_name_on_a_temporary_home_they_keep_to_it(self):
        """By their names, not discovered: LIGHTHOUSE_HOME a temporary home of the test's, which the guard keeps as it is
        (saying nothing) and they leave as it was."""
        lighthouse = lighthouse_stand_in(os.path.join(self.tmp.name, "lighthouse"))
        before = contents(lighthouse)
        ran = unittest_run(dict(os.environ, LIGHTHOUSE_HOME=lighthouse), *WROTE_THE_HOME)
        self.assertEqual(ran.returncode, 0, ran.stderr[-3000:])
        self.assertNotIn("_suite_home", ran.stderr)
        self.assertEqual(contents(lighthouse), before)

    def test_unset_the_suite_runs_on_a_home_of_its_own_gone_after(self):
        env = {k: v for k, v in os.environ.items() if k != "LIGHTHOUSE_HOME"}
        ran = subprocess.run([sys.executable, "-c", "import os, _suite_home; print(os.environ['LIGHTHOUSE_HOME'])"],
                             cwd=TESTS, env=env, capture_output=True, text=True, timeout=60)
        home = ran.stdout.strip()
        self.assertTrue(_suite_home.temporary(home), home)
        self.assertEqual(ran.stderr, f"tests: LIGHTHOUSE_HOME is not set: the suite runs on a home of its own, {home}\n")
        self.assertFalse(os.path.exists(home))                              # removed as the process exited

    def test_a_temporary_home_is_kept(self):
        home = os.path.join(self.tmp.name, "lighthouse")
        ran = subprocess.run([sys.executable, "-c", "import os, _suite_home; print(os.environ['LIGHTHOUSE_HOME'])"],
                             cwd=TESTS, env=dict(os.environ, LIGHTHOUSE_HOME=home), capture_output=True,
                             text=True, timeout=60)
        self.assertEqual((ran.stdout.split(), ran.stderr), ([home], ""))

    def test_what_is_temporary(self):
        self.assertTrue(_suite_home.temporary(self.tmp.name))
        # the temporary folder itself is not a home in it: this process's (in a test run, the run's own folder, which
        # is in the system's: tests/selection/runfolder.py), nor the system's it was made in
        system = os.environ.get("LIGHTHOUSE_TESTS_TMP_ROOT") or tempfile.gettempdir()
        self.assertFalse(_suite_home.temporary(tempfile.gettempdir()))
        self.assertFalse(_suite_home.temporary(system))
        self.assertFalse(_suite_home.temporary("/no-such-user/.ag"))
        self.assertFalse(_suite_home.temporary(os.path.join(system, "..", "elsewhere")))
        os.symlink("/no-such-user/.ag", os.path.join(self.tmp.name, "link"))
        self.assertFalse(_suite_home.temporary(os.path.join(self.tmp.name, "link")))     # a link out of it
        os.environ[_suite_home.NOT_TEMPORARY] = os.pathsep.join([self.tmp.name, "/elsewhere"])
        self.addCleanup(os.environ.pop, _suite_home.NOT_TEMPORARY)
        self.assertFalse(_suite_home.temporary(self.tmp.name))

    def test_the_guard_is_the_first_thing_discover_imports(self):
        """discover imports, in sorted order, this folder's packages (any name) and its modules named test*.py."""
        first = next(name for name in sorted(os.listdir(TESTS))
                     if os.path.isfile(os.path.join(TESTS, name, "__init__.py"))
                     or (name.startswith("test") and name.endswith(".py")))
        self.assertEqual(first, "_suite_home")



#: A module of the ones that wrote the default home which puts only the root on its path -- run from the root, it finds
#: the guard by tests/__init__.py -- and one of tests/context/'s, which does the same.
ALONE = "test_state_follow"
ALONE_CONTEXT = "context.test_home"


def python_run(env: dict, cwd: str, *args: str) -> subprocess.CompletedProcess:
    """`python <args>` in `cwd`, on `env` (the root on PYTHONPATH, as an editable install has it; tests/ not)."""
    env = dict(env, PYTHONPATH=os.pathsep.join(p for p in (ROOT, env.get("PYTHONPATH")) if p))
    for name in ("LIGHTHOUSE_PLATFORM", "LIGHTHOUSE_AGENT"):
        env.pop(name, None)
    return subprocess.run([sys.executable, *args], cwd=cwd, env=env, capture_output=True, text=True, timeout=600)


class RunAloneTest(unittest.TestCase):
    """One test module run on its own, each way an agent runs one: guarded as the suite is."""

    WAYS = (("by name from the root", ROOT, ("-m", "unittest", "tests." + ALONE)),
            ("by name from tests/", TESTS, ("-m", "unittest", ALONE)),
            ("as a script", ROOT, (os.path.join("tests", ALONE + ".py"),)),
            ("a context module by name from the root", ROOT, ("-m", "unittest", "tests." + ALONE_CONTEXT)),
            ("a context module by name from tests/", TESTS, ("-m", "unittest", ALONE_CONTEXT)))

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_on_the_user_s_home_it_runs_on_one_of_its_own(self):
        """LIGHTHOUSE_HOME the user's (a stand-in): the guard says once that it moved the run, which leaves the user's
        home byte for byte as it was."""
        lighthouse = lighthouse_stand_in(os.path.join(self.tmp.name, "user", ".lighthouse"))
        before = contents(lighthouse)
        env = dict(os.environ, LIGHTHOUSE_HOME=lighthouse, **{_suite_home.NOT_TEMPORARY: lighthouse})
        for way, cwd, args in self.WAYS:
            with self.subTest(way):
                ran = python_run(env, cwd, *args)
                self.assertEqual(ran.returncode, 0, ran.stderr[-3000:])
                self.assertRegex(ran.stderr, r"Ran [1-9]\d* tests")
                self.assertEqual(ran.stderr.count(f"LIGHTHOUSE_HOME ({lighthouse}) is not a temporary folder"), 1)
        self.assertEqual(contents(lighthouse), before)

    def test_unset_the_default_home_is_never_made(self):
        """LIGHTHOUSE_HOME unset, HOME a stand-in for the user's: no ~/.lighthouse is made there."""
        user = os.path.join(self.tmp.name, "user")
        os.makedirs(user)
        env = {k: v for k, v in os.environ.items() if k != "LIGHTHOUSE_HOME"}
        env["HOME"] = user
        for way, cwd, args in self.WAYS:
            with self.subTest(way):
                ran = python_run(env, cwd, *args)
                self.assertEqual(ran.returncode, 0, ran.stderr[-3000:])
                self.assertEqual(ran.stderr.count("tests: LIGHTHOUSE_HOME is not set"), 1)
        self.assertFalse(os.path.exists(os.path.join(user, ".lighthouse")))

    def test_a_context_module_run_as_a_script_stops_before_reading_a_home(self):
        """No tests/ on its path: it stops at the guard's import, the first of anything outside the standard
        library, so nothing has read the default home."""
        user = os.path.join(self.tmp.name, "user")
        os.makedirs(user)
        env = {k: v for k, v in os.environ.items() if k != "LIGHTHOUSE_HOME"}
        env["HOME"] = user
        ran = python_run(env, ROOT, os.path.join("tests", *ALONE_CONTEXT.split(".")) + ".py")
        self.assertNotEqual(ran.returncode, 0)
        self.assertIn("No module named '_suite_home'", ran.stderr)
        self.assertFalse(os.path.exists(os.path.join(user, ".lighthouse")))


#: Test modules of a folder of the test's (FilesLeftTest), each importing the guard as every module of the suite does.
LEAVING = {
    "test_leaves_twenty": """
        import _suite_home  # noqa: F401
        import os, unittest
        KEPT = []
        class T(unittest.TestCase):
            def test_it(self):
                KEPT.extend(open(os.devnull) for _ in range(20))
        """,
    "test_leaves_two": """
        import _suite_home  # noqa: F401
        import os, unittest
        KEPT = []
        def setUpModule():
            KEPT.append(open(os.devnull))
        class T(unittest.TestCase):
            def test_it(self):
                KEPT.append(open(os.devnull))
            def test_closed(self):
                with open(os.devnull):
                    pass
        """,
    "test_set_up_closed": """
        import _suite_home  # noqa: F401
        import os, unittest
        KEPT = []
        def setUpModule():
            KEPT.extend(open(os.devnull) for _ in range(30))
        def tearDownModule():
            for f in KEPT:
                f.close()
        class T(unittest.TestCase):
            def test_it(self):
                pass
        """,
    "test_set_up_kept": """
        import _suite_home  # noqa: F401
        import os, unittest
        KEPT = []
        def setUpModule():
            KEPT.extend(open(os.devnull) for _ in range(30))
        class T(unittest.TestCase):
            def test_it(self):
                pass
        """,
}


class FilesLeftTest(unittest.TestCase):
    """The files each module leaves open, counted as its tests end (tests/_suite_home/files.py): a module leaving more
    than FILES_LEFT fails, whichever way the tests run; and on this Python's unittest the count is on, never off."""

    def test_this_python_s_unittest_has_the_check_on(self):
        self.assertEqual(files.NOT_COUNTED, "")
        self.assertTrue(getattr(unittest.suite.TestSuite, "_lighthouse_files_counted", False))

    def test_on_a_python_without_unittest_s_names_it_says_so_and_this_test_fails(self):
        """A unittest without TestSuite's module fixtures (a later Python's, say): nothing is counted, said as the guard
        is imported, and the test above fails -- the check never goes off quietly."""
        code = ("import sys, unittest, unittest.suite\n"         # a TestSuite with no module fixtures of its own
                "unittest.suite.TestSuite = type('TestSuite', (unittest.suite.BaseTestSuite,), {})\n"
                "import _suite_home\n"
                "from _suite_home import files\n"
                "print(repr(files.NOT_COUNTED))\n"
                "import test_suite_home\n"
                "ran = unittest.TextTestRunner(stream=sys.stdout).run(unittest.defaultTestLoader.loadTestsFromName("
                "'test_suite_home.FilesLeftTest.test_this_python_s_unittest_has_the_check_on'))\n"
                "sys.exit(0 if ran.failures else 3)\n")
        env = {k: v for k, v in os.environ.items() if k != "LIGHTHOUSE_HOME"}
        with tempfile.TemporaryDirectory() as folder:
            env.update(LIGHTHOUSE_HOME=os.path.join(folder, "home"),
                       PYTHONPATH=os.pathsep.join(p for p in (TESTS, ROOT, env.get("PYTHONPATH")) if p))
            ran = subprocess.run([sys.executable, "-c", code], cwd=TESTS, env=env, capture_output=True, text=True,
                                 timeout=300)
        self.assertEqual(ran.returncode, 0, ran.stdout[-2000:] + ran.stderr[-2000:])      # the test failed
        self.assertIn("has no TestSuite._handleModuleFixture, TestSuite._handleModuleTearDown, "
                      "TestSuite._get_previous_module, TestSuite._createClassOrModuleLevelException: the files a module "
                      "leaves open are not counted", ran.stderr)

    def run_them(self, *args) -> subprocess.CompletedProcess:
        with tempfile.TemporaryDirectory() as folder:
            for name, text in LEAVING.items():
                with open(os.path.join(folder, name + ".py"), "w") as fh:
                    fh.write(textwrap.dedent(text))
            env = {k: v for k, v in os.environ.items() if k != "LIGHTHOUSE_HOME"}
            env.update(LIGHTHOUSE_HOME=os.path.join(folder, "home"),
                       PYTHONPATH=os.pathsep.join(p for p in (TESTS, ROOT, env.get("PYTHONPATH")) if p))
            return subprocess.run([sys.executable, "-m", "unittest", *args], cwd=folder, env=env, capture_output=True,
                                  text=True, timeout=300)

    def test_a_module_leaving_too_many_fails_and_says_what_it_left(self):
        for way in (("by name", sorted(LEAVING)), ("discovered", ["discover", "-s", "."])):
            with self.subTest(way[0]):
                ran = self.run_them(*way[1])
                self.assertIn("Ran 5 tests", ran.stderr)
                failed = sorted(line.split("(")[1].rstrip(")") for line in ran.stderr.splitlines()
                                if line.startswith("ERROR: tearDownModule"))
                self.assertEqual(failed, ["test_leaves_twenty", "test_set_up_kept"], ran.stderr[-3000:])
                self.assertIn(f"test_leaves_twenty left 20 files open (a module may leave {files.FILES_LEFT})",
                              ran.stderr)
                self.assertIn("/dev/null", ran.stderr)                                     # what it left, named
                self.assertIn("test_set_up_kept left 30 files open", ran.stderr)


#: Lighthouse's code: where none may read the user's own ag's home (AG_HOME, ~/.ag), which Lighthouse has nothing of since
#: step 21.
LIGHTHOUSE_CODE = ("application_layer", "lighthouse")


def reads_ag_s_own_home(path: str) -> list:
    """Where the module at `path` reads AG_HOME from the environment (os.environ.get, os.getenv, os.environ[...] read)
    or names ~/.ag: [(line, what)]."""
    with open(path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read(), path)
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant) \
                and node.args[0].value == "AG_HOME" and isinstance(node.func, ast.Attribute) \
                and node.func.attr in ("get", "getenv", "pop", "setdefault"):
            found.append((node.lineno, f"{node.func.attr}(AG_HOME)"))
        elif isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Load) \
                and isinstance(node.slice, ast.Constant) and node.slice.value == "AG_HOME":
            found.append((node.lineno, "[AG_HOME] read"))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and (node.value == "~/.ag"
                                                                                  or node.value.startswith("~/.ag/")):
            found.append((node.lineno, node.value))
    return found


class NeverAgsOwnHomeTest(unittest.TestCase):
    def test_lighthouse_s_code_never_reads_ag_s_home_nor_names_the_user_s_ag(self):
        found = {}
        for top in LIGHTHOUSE_CODE:
            for parent, folders, files in os.walk(os.path.join(ROOT, top)):
                folders[:] = [f for f in folders if f not in ("node_modules", "__pycache__", "dist", "static")]
                for name in files:
                    if name.endswith(".py"):
                        path = os.path.join(parent, name)
                        if reads_ag_s_own_home(path):
                            found[os.path.relpath(path, ROOT)] = reads_ag_s_own_home(path)
        self.assertEqual(found, {})

    def test_the_check_finds_a_read(self):
        path = os.path.join(tempfile.mkdtemp(), "m.py")
        self.addCleanup(os.remove, path)
        with open(path, "w") as fh:
            fh.write('import os\na = os.environ.get("AG_HOME") or "~/.ag"\nb = os.environ["AG_HOME"]\n'
                     'os.environ["AG_HOME"] = "set"\n')
        self.assertEqual(sorted(what for _, what in reads_ag_s_own_home(path)),
                         ["[AG_HOME] read", "get(AG_HOME)", "~/.ag"])


if __name__ == "__main__":
    unittest.main()
