"""`lighthouse`, the platform's one command (lighthouse/cli): its help says what each command does, the platform's;
`lighthouse home` names the homes; with no platform running, `status` says so, `stop` has none to stop and ag's commands
are not run; and a real platform on the test's home, started by `lighthouse start` (its supervisor, the agent service and
the web server), is found by `status`, named where ag finds it (<home>/run/address.json), asked through ag's own
commands (`lighthouse apps list`, `lighthouse ls`), and stopped by `lighthouse stop`, its files taken back. `lighthouse start
[browser | desktop]` shows the platform in the browser (the default) or the desktop app (lighthouse/cli/desktop.py: its
Electron fetched and the app built first where they are not, then run on its own), --no-open nowhere."""
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
import warnings
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.testing import HomeBase  # noqa: E402


def lighthouse(*args, env=None, timeout=120) -> subprocess.CompletedProcess:
    """`lighthouse <args>`, as its console script runs it (this checkout's), in the test's environment."""
    return subprocess.run([sys.executable, "-m", "lighthouse.cli.platform", *args], cwd=ROOT, capture_output=True,
                          text=True, timeout=timeout, env={**os.environ, "PYTHONPATH": ROOT, **(env or {})})


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class HelpTest(unittest.TestCase):
    def test_it_says_its_commands_and_names_itself_the_platform(self):
        got = lighthouse("--help")
        self.assertEqual(got.returncode, 0, got.stderr)
        for command in ("lighthouse [start]", "lighthouse stop", "lighthouse restart", "lighthouse status", "lighthouse apps",
                        "lighthouse agents | ls | groups", "lighthouse home"):
            self.assertIn(command, got.stdout)
        self.assertIn("platform", got.stdout)
        self.assertNotIn("dashboard", got.stdout.lower())                 # its name before, never
        self.assertIn("the platform", lighthouse("stop", "--help").stdout)
        self.assertIn("platform", lighthouse("restart", "--help").stdout)
        got = lighthouse("nonesuch")
        self.assertEqual((got.returncode, got.stderr.split(":")[0]), (2, "lighthouse"))


class ShownTest(unittest.TestCase):
    """Where `lighthouse start` shows the platform: its word among its options, else --open or --no-open, else the
    browser."""

    def test_the_word_is_taken_wherever_it_is_but_never_as_an_option_s_value(self):
        from lighthouse.cli.platform import _shown
        self.assertEqual(_shown(["desktop"]), ("desktop", []))
        self.assertEqual(_shown(["--port", "4300", "browser", "--no-build"]), ("browser", ["--port", "4300",
                                                                                           "--no-build"]))
        self.assertEqual(_shown(["--home", "desktop", "--port", "4300"]), ("", ["--home", "desktop", "--port",
                                                                               "4300"]))
        self.assertEqual(_shown([]), ("", []))

    def test_the_browser_by_default_no_open_nowhere_and_a_word_with_either_refused(self):
        from lighthouse.cli.supervised import where_shown
        self.assertEqual([where_shown("", None), where_shown("", True), where_shown("", False)],
                         ["browser", "browser", ""])
        self.assertEqual([where_shown("desktop", None), where_shown("browser", None)], ["desktop", "browser"])
        for opened in (True, False):
            with self.assertRaises(ValueError):
                where_shown("desktop", opened)

    def test_start_refuses_a_word_with_no_open_before_starting_anything(self):
        with tempfile.TemporaryDirectory() as home:
            got = lighthouse("--home", home, "start", "desktop", "--no-open")
            self.assertEqual(got.returncode, 2, got.stderr)
            self.assertIn("--no-open", got.stderr)
            self.assertEqual(os.listdir(home), [])                  # no supervisor, nothing of the home made
            got = lighthouse("--home", home, "start", "desktop", "--out", os.path.join(home, "page.html"))
            self.assertEqual((got.returncode, "shown nowhere" in got.stderr), (1, True), got.stderr)


class DesktopTest(unittest.TestCase):
    """`lighthouse start desktop`'s app (lighthouse/cli/desktop.py) on a stand-in for frontend/desktop: what is missing is
    installed first, the app built, then run on its own with the home and the platform's port; a run that ends at once
    either showed an open app (0) or failed (its log's end said)."""

    def setUp(self):
        from lighthouse.cli import desktop
        self.desktop = desktop
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.app = os.path.join(self.root, "frontend", "desktop")
        self.home = os.path.join(self.root, "home")
        os.makedirs(os.path.join(self.app, "scripts"))
        with open(os.path.join(self.app, "package.json"), "w") as fh:
            fh.write("{}")
        self.ran = []
        for name, value in (("DESKTOP", self.app), ("ROOT", self.root)):
            patcher = mock.patch.object(desktop, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch.object(desktop, "_pnpm", self.pnpm)
        patcher.start()
        self.addCleanup(patcher.stop)

    def pnpm(self, args, cwd, quiet):
        """The stand-in for `corepack pnpm`: said, and what the real one would leave behind made."""
        self.ran.append((args[0] if args[0] != "run" else args[1], os.path.relpath(cwd, self.root)))
        package = os.path.join(self.app, "node_modules", "electron")
        if args[0] == "install":
            os.makedirs(package, exist_ok=True)
        elif args[:2] == ["run", "postinstall"]:
            os.makedirs(os.path.join(package, "dist"), exist_ok=True)
            with open(os.path.join(package, "path.txt"), "w") as fh:
                fh.write("electron")
            with open(os.path.join(package, "dist", "electron"), "w") as fh:
                fh.write("")
        return subprocess.CompletedProcess(args, 0, "")

    def launcher(self, body: str) -> str:
        """scripts/bundle.mjs, the app's launcher, as `body` (Node); what it was given written to argv.json."""
        said = os.path.join(self.root, "argv.json")
        with open(os.path.join(self.app, "scripts", "bundle.mjs"), "w") as fh:
            fh.write(f'import {{ writeFileSync }} from "node:fs";\n'
                     f'writeFileSync({json.dumps(said)}, JSON.stringify(process.argv.slice(2)));\n{body}\n')
        return said

    def test_what_is_missing_is_installed_then_built_then_run_with_the_home_and_port(self):
        said = self.launcher("process.exit(0);")                     # ended at once, 0: an open app shown
        self.assertEqual(self.desktop.open_on(self.home, "http://127.0.0.1:4731/"), 0)
        self.assertEqual(self.ran, [("install", "."), ("postinstall", "frontend/desktop"),
                                    ("build", "frontend/desktop")])
        with open(said) as fh:
            self.assertEqual(json.load(fh), ["--home", self.home, "--port", "4731"])
        with open(os.path.join(self.home, "logs", self.desktop.LOG)) as fh:
            self.assertIn("lighthouse start desktop, port 4731", fh.read())
        self.ran.clear()                                             # all there now: only built again
        self.assertEqual(self.desktop.open_on(self.home, "http://127.0.0.1:4731/"), 0)
        self.assertEqual(self.ran, [("build", "frontend/desktop")])

    def test_an_app_left_running_is_on_its_own_and_one_that_fails_says_why(self):
        self.launcher("setTimeout(() => {}, 2000);")
        with mock.patch.object(self.desktop, "SETTLE", 0.5), mock.patch("sys.stderr", io.StringIO()), \
                warnings.catch_warnings():
            warnings.simplefilter("ignore", ResourceWarning)        # (left running on purpose: not waited for)
            self.assertEqual(self.desktop.open_on(self.home, "http://127.0.0.1:4731/"), 0)
        self.launcher('console.log("no display here"); process.exit(3);')
        err = io.StringIO()
        with mock.patch("sys.stderr", err):
            self.assertEqual(self.desktop.open_on(self.home, "http://127.0.0.1:4731/"), 1)
        self.assertIn("exit 3", err.getvalue())
        self.assertIn("no display here", err.getvalue())


class OnAHomeTest(HomeBase):
    def setUp(self):
        super().setUp()
        self.extra = {"LIGHTHOUSE_APPS_INDEX": ""}             # no first run's installs

    def address_file(self) -> str:
        """Where the platform serving the home says it listens (core's home.py's `address_file`)."""
        return os.path.join(self.home, "run", "address.json")

    def serves(self, url: str) -> bool:
        """Whether the server at `url` (ending in "/") is the platform of the test's home: its /api/home says so."""
        try:
            with urllib.request.urlopen(url + "api/home", timeout=2) as answer:
                return os.path.realpath(json.load(answer).get("home") or "") == os.path.realpath(self.home)
        except (OSError, ValueError, AttributeError):
            return False

    def test_home_names_lighthouse_s_home(self):
        got = lighthouse("--home", self.home, "home")
        self.assertEqual([line.split("\t")[0] for line in got.stdout.splitlines()], [self.home])    # one home (step 21)
        got = lighthouse("home", env={"LIGHTHOUSE_HOME": self.home, "AG_HOME": "/the/user/s/.ag"})     # never AG_HOME
        self.assertEqual(got.stdout.split("\t")[0], self.home)

    def test_with_none_running_status_says_so_stop_has_none_and_ag_s_commands_are_not_run(self):
        got = lighthouse("status")
        self.assertEqual(got.returncode, 1)
        self.assertIn("platform:      not running", got.stdout)
        got = lighthouse("stop")
        self.assertEqual((got.returncode, got.stderr.strip()), (0, f"lighthouse: no platform runs on {self.home}"))
        got = lighthouse("actors", "--as", "c1")
        self.assertEqual(got.returncode, 1)
        self.assertIn(f"no platform runs on {self.home}", got.stderr)
        self.assertEqual(lighthouse("actors", "--help").returncode, 0)          # its help, all the same

    def test_ag_s_commands_run_this_python_s_ag_in_a_checkout_of_another(self):
        """`lighthouse actors` in a folder holding another ag's package (a checkout of actor-gatherer's): this Python's
        ag runs, as its console script would be run there (-P: no working directory on its path), not that one."""
        other = os.path.join(self.tmp.name, "other")
        imported = os.path.join(self.tmp.name, "imported.log")
        os.makedirs(os.path.join(other, "ag", "cli"))
        for part in (("__init__.py",), ("cli", "__init__.py"), ("cli", "__main__.py")):
            with open(os.path.join(other, "ag", *part), "w") as fh:
                fh.write(f"open({imported!r}, 'a').write(__file__ + '\\n')\nraise SystemExit(7)\n")
        own = subprocess.run([sys.executable, "-E", "-P", "-m", "lighthouse.cli", "actors", "--help"], cwd=self.tmp.name,
                             capture_output=True, text=True, timeout=60)
        got = subprocess.run([sys.executable, "-P", "-m", "lighthouse.cli.platform", "actors", "--help"], cwd=other,
                             capture_output=True, text=True, timeout=120, env={**os.environ, "PYTHONPATH": ROOT})
        self.assertEqual((got.returncode, got.stdout), (0, own.stdout), got.stderr)
        self.assertFalse(os.path.exists(imported), "the other ag ran")

    def test_a_platform_started_is_found_asked_through_ag_and_stopped(self):
        port = free_port()
        self.before_home_goes(lambda: lighthouse("stop", "--all", env=self.extra))   # its supervisor, and all it runs
        got = lighthouse("start", "--port", str(port), "--no-open", "--no-build", "--no-first-run", env=self.extra,
                      timeout=180)                                          # returns once the platform answers
        self.assertEqual(got.returncode, 0, got.stderr)
        url = f"http://127.0.0.1:{port}"
        self.assertTrue(self.serves(url + "/"))
        with open(self.address_file(), encoding="utf-8") as fh:               # run/address.json: by which it is found
            said = json.load(fh)
        self.assertEqual(said["url"], url)
        got = lighthouse("status")
        self.assertEqual(got.returncode, 0, got.stdout + got.stderr)
        self.assertIn(f"platform:      {url} (pid {said['pid']})", got.stdout)
        got = lighthouse("apps", "list")                                             # `lighthouse apps list --all`, on this home
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertIn("Settings", got.stdout)
        got = lighthouse("ls", "--as", "c1")                          # `lighthouse ls`, as an actor of the home: the platform
        self.assertIn("c1 has no run token", got.stdout + got.stderr)    # asked, which answers: a call made as an
        #                                                                  actor with no run token is refused (32.3a)
        got = lighthouse("stop")
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertIn(f"stopped the platform at {url}/; its agents go on running", got.stderr)
        self.assertFalse(self.serves(url + "/"))
        self.assertFalse(os.path.exists(self.address_file()))


class Listening:
    """A stand-in for a home's agent service: its socket (core's home.py's `agents_socket`) listened on, each
    connection's first words -- AgentAPI's hello, which names the home asked for -- kept, then the connection closed."""

    def __init__(self, home: str):
        from lighthouse.core import home as homes
        os.makedirs(os.path.join(home, "run"), mode=0o700, exist_ok=True)
        self.path = homes.agents_socket(home)
        self.heard = []
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.bind(self.path)
        self.sock.listen(8)
        self.sock.settimeout(0.2)
        self.done = threading.Event()
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self):
        while not self.done.is_set():
            try:
                conn, _ = self.sock.accept()
            except OSError:
                continue
            with conn:
                conn.settimeout(2)
                try:
                    self.heard.append(conn.recv(65536))
                except OSError:
                    self.heard.append(b"")

    def close(self):
        self.done.set()
        self.thread.join(5)
        self.sock.close()


class HomeGivenTest(unittest.TestCase):
    """`lighthouse --home B <command>`, the shell's LIGHTHOUSE_HOME another home (A): the agent service it reaches is B's,
    never A's -- `lighthouse <harness>` (the stub harness's place: none runs) and `lighthouse attach`, which reach it through
    the agent layer's home (where.home()), read as the command's module is imported, before --home is."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.a, self.b = os.path.join(tmp.name, "a"), os.path.join(tmp.name, "b")
        self.services = {}
        for name, home in (("A", self.a), ("B", self.b)):
            self.services[name] = Listening(home)
            self.addCleanup(self.services[name].close)

    def run_lighthouse(self, *args) -> subprocess.CompletedProcess:
        """`lighthouse <args>` as its console script runs (lighthouse.cli.main), LIGHTHOUSE_HOME=A."""
        env = {k: v for k, v in os.environ.items() if k not in ("LIGHTHOUSE_PLATFORM", "LIGHTHOUSE_AGENT")}
        env.update(PYTHONPATH=ROOT, LIGHTHOUSE_HOME=self.a, LIGHTHOUSE_STUB_HARNESS="1")
        return subprocess.run([sys.executable, "-m", "lighthouse.cli", *args], cwd=ROOT, env=env, capture_output=True,
                              text=True, timeout=120, stdin=subprocess.DEVNULL)

    def test_a_harness_and_attach_reach_the_home_given(self):
        for args in (("--home", self.b, "claude"), ("--home", self.b, "attach", "X")):
            with self.subTest(" ".join(args[2:])):
                before = {name: len(s.heard) for name, s in self.services.items()}
                ran = self.run_lighthouse(*args)
                heard = {name: s.heard[before[name]:] for name, s in self.services.items()}
                self.assertEqual(heard["A"], [], ran.stderr[-2000:])                  # the shell's home: never asked
                self.assertTrue(heard["B"], ran.stderr[-2000:])
                self.assertTrue(any(os.fsencode(os.path.abspath(self.b)) in said for said in heard["B"]), heard["B"])


if __name__ == "__main__":
    unittest.main()
