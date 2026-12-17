"""The harness apps test themselves with in their own repositories (lighthouse/testing/): a home of a test's own,
a platform on it with the app folders given installed, and the browser tests' home served -- and, with it, the host
itself with no app (DESIGN.md, "Apps: plan" C; Lighthouse comes with none since E but its own, Settings): its own flows
work with no app installed; and a file a process app answers its panel with, served by the platform from disk, ranges and all,
only from the folders the app may serve."""
import io
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.testing import Platform, HomeBase, installed, until  # noqa: E402
from lighthouse.testing import e2e_path, home as homes  # noqa: E402

APPS = os.path.join(ROOT, "tests", "apps")
NOTEPAD = os.path.join(APPS, "notepad")
SHIPPED = os.path.join(ROOT, "apps")            # the apps Lighthouse ships, in a checkout
INDEX_ENV = "LIGHTHOUSE_APPS_INDEX"                # Lighthouse's index of apps read from this file instead ("": none)


def shipped() -> list:
    """The names of the apps Lighthouse ships: each a folder of SHIPPED holding an app.toml."""
    from lighthouse_interface.manifest import load
    return sorted(load(os.path.join(SHIPPED, n)).name for n in os.listdir(SHIPPED)
                  if os.path.isfile(os.path.join(SHIPPED, n, "app.toml")))


class HomeTest(HomeBase):
    SPLIT = False                                       # (a whole home, whatever LIGHTHOUSE_TESTS_SPLIT says)

    def test_its_home_holds_a_group_with_two_actors_on_two_harnesses(self):
        from lighthouse.agents.knowledge.agents import home as view_home
        (g,) = view_home.home([])["gatherers"]
        self.assertEqual(g["name"], "g")
        self.assertEqual({a["channel"]: a["harness"] for a in g["agents"]}, {"c1": "codex", "c2": "claude"})
        self.assertTrue(os.environ["LIGHTHOUSE_HOME"].startswith(self.tmp.name))
        kinds = self.conn().execute("SELECT count(*) FROM events").fetchone()[0]
        self.assertGreater(kinds, 10)
        self.assertEqual(self.data, self.home, "a whole home: its data in itself")
        self.assertEqual(sorted(n for n in os.listdir(self.tmp.name) if n.startswith("home")), ["home"])
        self.assertTrue(os.path.isfile(os.path.join(self.home, "log.db")))

    def test_apps_installed_are_found_by_their_names(self):
        where = installed([NOTEPAD, os.path.join(APPS, "scribe")], os.path.join(self.tmp.name, "apps"))
        self.assertEqual(sorted(os.listdir(where)), ["notepad", "scribe"])
        self.assertEqual(os.path.realpath(os.path.join(where, "notepad")), os.path.realpath(NOTEPAD))


#: A database's files: the file, and SQLite's beside it.
DB_FILES = (".db", ".db-wal", ".db-shm", ".db-journal")


class SplitHomeTest(HomeBase):
    """(DESIGN.md, step 42) A split home built (HomeBase's SPLIT): its data in its server's folder beside it -- every
    database built there, none in the home -- and its agents read back as a whole home's are."""

    SPLIT = True

    def test_every_database_in_its_server_s_folder_and_its_agents_read_back(self):
        from lighthouse.agents.knowledge.agents import home as view_home
        from lighthouse.core import home as core_home
        server = os.path.join(self.tmp.name, "home-server")
        self.assertEqual(self.data, server)
        self.assertTrue(core_home.is_instance(self.home))
        self.assertTrue(core_home.is_server(server))
        (g,) = view_home.home([])["gatherers"]
        self.assertEqual(g["name"], "g")
        self.assertEqual({a["channel"]: a["harness"] for a in g["agents"]}, {"c1": "codex", "c2": "claude"})
        self.assertGreater(self.conn().execute("SELECT count(*) FROM events").fetchone()[0], 10)
        made = ["log.db", os.path.join("agents", "context.db")]
        if os.path.isdir(homes.AVATARS):                    # (the actors' pictures built: their avatars given)
            made.append("lighthouse.db")
        for name in made:
            self.assertTrue(os.path.isfile(os.path.join(server, name)), f"{name} not in the server's folder")
        in_home = sorted(os.path.relpath(os.path.join(top, n), self.home) for top, _, files in os.walk(self.home)
                         for n in files if n.endswith(DB_FILES))
        self.assertEqual(in_home, [], "a database in the home: its data is its server's")
        self.assertTrue(os.path.isfile(os.path.join(self.home, "config.toml")), "its settings stay in the home")


class NoAppsTest(HomeBase):
    """The host with no app installed: its own flows."""

    def setUp(self):
        super().setUp()
        self.d = Platform().within(self)

    def test_the_page_and_its_reads_with_no_app(self):
        status, page, _ = self.d.ask("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"<!doctype html>", page.lower()[:200])
        home = self.d.get("/api/home")
        self.assertEqual([a["channel"] for g in home["gatherers"] for a in g["agents"]].count("c1"), 1)
        listed = self.d.get("/api/apps?gatherer=g")                        # Lighthouse's own alone
        self.assertEqual(([a["name"] for a in listed["apps"]], listed["instances"]), (shipped(), []))
        self.assertTrue(all(a["first_party"] for a in listed["apps"]))
        catalog = self.d.get("/api/apps/catalog")
        self.assertEqual({a["origin"] for a in catalog["installed"]}, {"lighthouse"})
        self.assertEqual(self.d.ask("GET", "/apps/mark/notes.svg")[0], 404)
        with self.d.system() as page:                                       # its system tier, on the page's socket
            self.assertEqual([h["name"] for h in page.value("agents.harnesses", {})], ["claude", "codex"])


    def test_an_app_asked_for_is_refused_saying_there_is_none(self):
        status, got, _ = self.d.ask("POST", "/api/apps/open", {"app": "notes", "gatherer": "g", "folder": None})
        self.assertEqual(status, 404, got)
        status, got, _ = self.d.ask("POST", "/api/apps/call", {"app": "files", "gatherer": "g", "instance": "0" * 16,
                                                             "tool": "open", "args": {}})
        self.assertGreaterEqual(status, 400)

    def test_the_control_routes_answer_the_harness_alone(self):
        """The control routes (/_test/...) on the server the harness started with --test-control; on one started
        without it, not found -- nor on one started with it off a test home (GX_TESTING unset: DESIGN.md step 44's
        /_test/attach, an agent put with an app, never on a home of anyone's) -- a platform of anyone's never answers
        them."""
        from lighthouse.cli import supervised
        self.assertEqual(self.d.post("/_test/flush"), {})
        routes = (("POST", "/_test/flush", {}), ("POST", "/_test/call", {"app": "x"}),
                  ("POST", "/_test/adopt", {"rows": []}), ("GET", "/_test/schedules", None),
                  ("POST", "/_test/schedules", {"groups": ["g"], "now": 0}), ("POST", "/_test/backend", {"app": "x"}),
                  ("POST", "/_test/attach", {"gatherer": "g", "instance": "0" * 16, "channel": "c1"}),
                  ("POST", "/_test/detach", {"gatherer": "g", "instance": "0" * 16, "channel": "c1"}),
                  ("POST", "/_test/untask", {"gatherer": "g", "items": ["c1"]}))
        off_tests = {k: v for k, v in os.environ.items() if k != "GX_TESTING"}
        for name, flags, env in (("plain", [], os.environ), ("flagged", ["--test-control"], off_tests)):
            ready = os.path.join(self.tmp.name, name)
            started = subprocess.Popen([*supervised.ts_command(), "--home", self.home, "--port", "0", "--no-open",
                                        "--no-build", "--no-first-run", "--no-live-updates", *flags,
                                        "--ready-file", ready, "--watch-stdin"],
                                       stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                       env={**env, supervised.PYTHON_ENV: sys.executable})
            self.addCleanup(lambda p=started: (p.stdin.close(), p.wait(30)))
            self.assertTrue(until(lambda: os.path.exists(ready), 60), name)
            with open(ready) as fh:
                port = int(fh.read().strip().rsplit(":", 1)[1])
            for method, path, body in routes:
                self.assertEqual(self.d.ask(method, path, body, port=port)[0], 404, (name, path))
            self.assertEqual(self.d.ask("GET", "/api/home", port=port)[0], 200)    # (it serves, all the same)
        listed = subprocess.run([*supervised.ts_command(), "--home", self.home, "--routes"], capture_output=True,
                                text=True, timeout=60, env={**os.environ, supervised.PYTHON_ENV: sys.executable})
        routes = listed.stdout.replace("\\", "")                               # (each a pattern: its / escaped)
        self.assertIn("/api/home", routes)
        self.assertNotIn("/_test", routes)                                      # never listed among its routes


class AroundAnAppTest(HomeBase):
    """What the platform does around an app, as the harness lets an app's own test do it (README.md, section 2): its
    data folder made; an instance put in an agent's task; its schedules looked at; an
    actor of an older version of it adopted."""

    def setUp(self):
        super().setUp()
        self.d = Platform(apps=[os.path.join(APPS, "scribe"), NOTEPAD]).within(self)

    def test_its_data_folder_in_lighthouse_s_folder_of_the_home(self):
        self.assertEqual(self.data_folder("notepad"), os.path.join(self.home, "apps", "notepad", "data"))
        self.assertEqual(self.d.data_folder("notepad"), self.data_folder("notepad"))
        self.assertEqual(os.listdir(self.data_folder("notepad")), [])

    def test_an_instance_put_in_an_agent_s_task_is_its_to_use(self):
        inst = self.d.open("scribe", "g", self.tmp.name)
        self.assertNotIn("c1", self.d.agents_of(inst))
        self.assertTrue(self.d.in_task(inst, "c1"))
        self.assertIn("c1", self.d.agents_of(inst))

    def test_its_schedules_looked_at_in_the_test_s_thread(self):
        s = self.d.schedules()
        self.assertEqual((s.tick(homes.NOW), s.tick(homes.NOW + 3600)), ([], []))   # (no app here has one)

    def test_an_actor_of_an_older_version_is_adopted_by_its_instance(self):
        key = "ab" * 8
        self.d.adopt_actors([{"session_id": "c1", "gatherer": "g", "cwd": self.tmp.name,
                              "role": json.dumps({"scribe": key})},
                             {"session_id": "c2", "gatherer": "g", "cwd": self.tmp.name, "role": None}])
        (inst,) = [i for i in self.d.instances("g", "scribe") if i.id == key]
        self.assertEqual(self.d.agents_of(inst), ["c1"])


class ProcessAppFileTest(HomeBase):
    """A process app's answer that names a file (lighthouse_app's Response.file_at): served by the platform from disk, in
    the ranges asked for; one outside the folders the app may serve, refused."""

    def setUp(self):
        super().setUp()
        self.d = Platform(apps=[NOTEPAD]).within(self)
        self.folder = tempfile.mkdtemp(dir=self.tmp.name)
        self.inst = self.d.open("notepad", "g", self.folder)
        self.assertFalse(self.d.tool("notepad", self.inst, "add", {"text": "milk"}, caller=None)["isError"])

    def test_its_own_file_is_served_whole_and_in_ranges(self):
        status, body, headers = self.d.app_ask("notepad", self.inst, "GET", "export?dl=1")
        self.assertEqual((status, body), (200, b"- milk\n"))
        self.assertIn("attachment", headers["content-disposition"])
        self.assertIn("notes.md", headers["content-disposition"])
        self.assertTrue(headers["content-type"].startswith("text/markdown"))
        self.assertIn("frame-ancestors", headers["content-security-policy"])     # the host's framing, as any answer's
        status, part, headers = self.d.app_ask("notepad", self.inst, "GET", "export", headers={"Range": "bytes=2-5"})
        self.assertEqual((status, part), (206, b"milk"))
        self.assertEqual(headers["content-range"], "bytes 2-5/7")
        data = self.d.data_folder("notepad")
        self.assertTrue(os.path.isfile(os.path.join(data, f"{self.inst.id}.md")))

    def test_only_from_the_folders_it_may_serve(self):
        mine = os.path.join(self.folder, "plan.md")                  # the instance's folder
        with open(mine, "w") as fh:
            fh.write("plan")
        self.assertEqual(self.d.app_ask("notepad", self.inst, "GET", f"peek?path={mine}")[:2], (200, b"plan"))
        own = os.path.join(NOTEPAD, "app.toml")                       # its own folder
        self.assertEqual(self.d.app_ask("notepad", self.inst, "GET", f"peek?path={own}")[0], 200)
        outside = os.path.join(tempfile.mkdtemp(dir=self.tmp.name), "secret.txt")
        with open(outside, "w") as fh:
            fh.write("no")
        os.symlink(outside, os.path.join(self.folder, "link.txt"))
        for path in (outside, os.path.join(self.folder, "link.txt"), "/etc/hosts", "relative.txt"):
            status, said, _ = self.d.app_ask("notepad", self.inst, "GET", f"peek?path={path}")
            self.assertEqual(status, 403, (path, said))
        self.assertEqual(self.d.app_ask("notepad", self.inst, "GET",
                                        f"peek?path={os.path.join(self.folder, 'none.md')}")[0], 404)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class StdinWatchTest(unittest.TestCase):
    def test_a_process_watching_its_input_ends_cleanly_while_the_input_is_still_open(self):
        """serve.py's --watch-stdin thread, still waiting on an open input as the process ends: a clean exit, not the
        interpreter's abort on the input's lock (SIGABRT, exit 134)."""
        code = ("import sys, time\n"
                "from lighthouse.testing import serve\n"
                "serve._stdin_watched()\n"
                "time.sleep(0.3)\n"
                "sys.exit(0)\n")
        p = subprocess.Popen([sys.executable, "-c", code], cwd=ROOT, env={**os.environ, "PYTHONPATH": ROOT},
                             stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        try:
            ended = p.wait(60)                                          # (its input kept open all along)
            err = p.stderr.read().decode()
        finally:
            p.stdin.close()
            p.stderr.close()
        self.assertEqual(ended, 0, err)


class TimeoutsTest(unittest.TestCase):
    def test_every_test_drawn_in_jsdom_has_room_for_a_loaded_machine(self):
        """Vitest's 5 s default for a test was missed by real work at load ~124: every package testing in jsdom gives
        its tests 20 s (a hang still fails, named)."""
        import glob
        import re
        configs = [f for pat in ("apps/*/panel/vite.config.ts", "frontend/*/vite.config.ts",
                                 "frontend/packages/*/vitest.config.ts") for f in glob.glob(os.path.join(ROOT, pat))]
        jsdom = [f for f in configs if 'environment: "jsdom"' in open(f, encoding="utf-8").read()]
        self.assertGreater(len(jsdom), 5)
        short = [os.path.relpath(f, ROOT) for f in jsdom
                 if not re.search(r"testTimeout: 20_000\b", open(f, encoding="utf-8").read())]
        self.assertEqual(short, [])


class HomeLogsSaidTest(unittest.TestCase):
    def test_its_home_s_logs_are_said_on_its_output_before_the_home_goes(self):
        """serve.py, stopping a home of its own: the end of each of its logs said on its output -- a browser test's
        worker keeps that output (its platform-w<N>.log) after the home, a temporary one, is gone."""
        from lighthouse.testing import serve
        home = tempfile.mkdtemp(prefix="gx-logs-")
        self.addCleanup(shutil.rmtree, home, True)
        os.makedirs(os.path.join(home, "logs"))
        os.makedirs(os.path.join(home, "apps", "notepad"))
        with open(os.path.join(home, "logs", "platform.log"), "w") as fh:
            fh.write("".join(f"p {i}\n" for i in range(serve.LOG_LINES + 50)))
        with open(os.path.join(home, "apps", "notepad", "log"), "w") as fh:
            fh.write("notepad: started\n")
        with unittest.mock.patch("sys.stdout", new_callable=io.StringIO) as out:
            serve._said(home)
        said = out.getvalue()
        self.assertIn("-- serve: its home's apps/notepad/log, its last 1 lines:\nnotepad: started", said)
        self.assertIn(f"-- serve: its home's logs/platform.log, its last {serve.LOG_LINES} lines:", said)
        self.assertNotIn("p 49\n", said)
        self.assertIn(f"p {serve.LOG_LINES + 49}", said)


class HomeLogsAskedForTest(unittest.TestCase):
    def test_without_the_variable_serve_py_says_none_of_its_home_s_logs(self):
        """serve.py is the harness apps' own tests run too: a home's logs said only where asked (LIGHTHOUSE_SERVE_SAY_LOGS,
        Lighthouse's own browser tests'), never by default."""
        env = {k: v for k, v in os.environ.items() if k not in ("LIGHTHOUSE_PLATFORM", "LIGHTHOUSE_AGENT", "LIGHTHOUSE_APPS_PATH",
                                                                INDEX_ENV, "LIGHTHOUSE_HOME", "LIGHTHOUSE_SERVE_SAY_LOGS")}
        env["PYTHONPATH"] = ROOT
        said = {}
        for asked in (False, True):
            ready = os.path.join(tempfile.mkdtemp(prefix="serve-ready-"), "address")
            self.addCleanup(shutil.rmtree, os.path.dirname(ready), True)
            proc = subprocess.Popen([sys.executable, "-m", "lighthouse.testing.serve", "--port", "0", "--ready-file", ready,
                                     "--watch-stdin"], cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, start_new_session=True,
                                    env={**env, **({"LIGHTHOUSE_SERVE_SAY_LOGS": "1"} if asked else {})})
            self.addCleanup(lambda p=proc: p.poll() is None and (p.terminate(), p.wait(60)))
            self.assertTrue(until(lambda: os.path.isfile(ready) or proc.poll() is not None, 120, 0.1))
            proc.stdin.close()
            said[asked] = proc.stdout.read().decode(errors="replace")
            proc.wait(60)
            proc.stdout.close()
        self.assertNotIn("-- serve: its home's", said[False])
        self.assertIn("-- serve: its home's logs/supervisor.log", said[True])


class StoppedNotKilledTest(unittest.TestCase):
    def test_playwright_stops_the_test_platform_it_started_and_does_not_kill_it(self):
        """A Playwright config whose webServer is serve.py stops it as Ctrl-C would (SIGTERM: it ends its platform
        and removes its home), not kills it -- killed, its platform's processes were left stopping after the run
        (the selection's run folder found them, 2026-12-09)."""
        for path in ("tests/apps/notepad/playwright.config.ts", "lighthouse/testing/README.md"):
            with open(os.path.join(ROOT, path), encoding="utf-8") as fh:
                text = fh.read()
            self.assertIn("lighthouse.testing.serve", text, path)
            self.assertIn('gracefulShutdown: { signal: "SIGTERM"', text, path)


class StartTest(unittest.TestCase):
    """A test platform's start: waited for longer than the platform waits for its agent service (so the harness's wait
    never runs out inside the platform's), and, where it does not finish, where it was said."""

    def test_its_wait_is_longer_than_the_platform_s_own_for_the_agent_service(self):
        import re
        from lighthouse.testing import platform
        with open(os.path.join(ROOT, "lighthouse", "platform", "src", "connections", "services", "agent_service.ts"),
                  encoding="utf-8") as fh:
            ms = int(re.search(r"export const START_WAIT = ([0-9_]+);", fh.read()).group(1).replace("_", ""))
        self.assertGreater(platform.START_WAIT, ms / 1000)

    def test_a_start_that_did_not_finish_is_said_where_it_was(self):
        from lighthouse.testing.platform import started_so_far
        home = tempfile.mkdtemp(prefix="gx-start-")
        self.addCleanup(shutil.rmtree, home, True)
        os.makedirs(os.path.join(home, "logs"))
        with open(os.path.join(home, "logs", "agents.log"), "w") as fh:
            fh.write("".join(f"line {i}\n" for i in range(20)) + "agents: waiting for the database service\n")
        said = started_so_far(home)
        self.assertIn("its supervisor did not answer", said)
        self.assertIn("agents socket: not there", said)
        self.assertIn("logs/agents.log:", said)
        self.assertIn("agents: waiting for the database service", said)
        self.assertNotIn("line 3\n", said + "\n")                      # (each log's end alone)


class ServeTest(unittest.TestCase):
    """`python -m lighthouse.testing.serve`: the browser tests' home, served with the app folders given and no
    other, Lighthouse's index read as none; and where Lighthouse's Playwright helpers are."""

    def test_it_serves_the_home_with_the_apps_given_alone(self):
        port = free_port()
        env = {k: v for k, v in os.environ.items() if k not in ("LIGHTHOUSE_PLATFORM", "LIGHTHOUSE_AGENT", "LIGHTHOUSE_APPS_PATH",
                                                                INDEX_ENV, "LIGHTHOUSE_HOME")}
        env["PYTHONPATH"] = ROOT
        proc = subprocess.Popen([sys.executable, "-m", "lighthouse.testing.serve", "--app", NOTEPAD, "--port",
                                 str(port)], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                start_new_session=True)
        self.addCleanup(lambda: (proc.terminate(), proc.wait(30)))

        def up():
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/home", timeout=2) as r:
                    return r.status == 200
            except OSError:
                return proc.poll() is not None
        self.assertTrue(until(up, 120, 0.25))
        self.assertIsNone(proc.poll(), proc.stderr.read().decode() if proc.poll() is not None else "")
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/home") as r:
            home = json.load(r)
        self.assertEqual([g["name"] for g in home["gatherers"]], [homes.GATHERER])
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/apps") as r:
            self.assertEqual([a["name"] for a in json.load(r)["apps"] if not a["first_party"]], ["notepad"])

    def test_at_any_free_port_its_address_said_and_stopped_as_its_input_closes(self):
        """A Playwright worker's own platform (frontend/compositor/e2e/platforms.ts): --port 0, its address written to
        the ready file once its page answers; its standard input closed, it stops, its home removed."""
        env = {k: v for k, v in os.environ.items() if k not in ("LIGHTHOUSE_PLATFORM", "LIGHTHOUSE_AGENT", "LIGHTHOUSE_APPS_PATH",
                                                                INDEX_ENV, "LIGHTHOUSE_HOME")}
        env["PYTHONPATH"] = ROOT
        ready = os.path.join(tempfile.mkdtemp(prefix="serve-ready-"), "address")
        self.addCleanup(shutil.rmtree, os.path.dirname(ready), True)
        proc = subprocess.Popen([sys.executable, "-m", "lighthouse.testing.serve", "--port", "0",
                                 "--ready-file", ready, "--watch-stdin"], cwd=ROOT, env=env, stdin=subprocess.PIPE,
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, start_new_session=True)
        self.addCleanup(lambda: proc.poll() is None and (proc.terminate(), proc.wait(30)))
        self.assertTrue(until(lambda: os.path.isfile(ready) or proc.poll() is not None, 120, 0.1))
        self.assertIsNone(proc.poll(), proc.stderr.read().decode() if proc.poll() is not None else "")
        with open(ready, encoding="utf-8") as fh:
            url = fh.read().strip()
        self.assertRegex(url, r"^http://127\.0\.0\.1:\d+$")
        with urllib.request.urlopen(f"{url}/api/home") as r:
            home = json.load(r)["home"]
        self.assertTrue(os.path.isdir(home))
        proc.stdin.close()
        self.assertEqual(proc.wait(60), 0)
        self.assertFalse(os.path.exists(home))

    def test_a_platform_that_does_not_stop_in_time_is_killed_with_all_its_supervisor_runs(self):
        """Its web server not stopping (held with SIGSTOP: a stop slower than any wait), its standard input closed: the
        supervisor kills it after its own wait (the web server's stop_wait), and serve.py, waiting longer, ends then --
        nothing of its home left running. (serve.py once gave up first, at the same 30 s, and killed the supervisor's
        process group: the supervisor alone, each of its processes a session of its own -- the web server left running,
        its parent pid 1.)"""
        from lighthouse.cli.supervised import WEB
        from lighthouse.core.clients import supervisor as sv
        env = {k: v for k, v in os.environ.items() if k not in ("LIGHTHOUSE_PLATFORM", "LIGHTHOUSE_AGENT", "LIGHTHOUSE_APPS_PATH",
                                                                INDEX_ENV, "LIGHTHOUSE_HOME")}
        env["PYTHONPATH"] = ROOT
        ready = os.path.join(tempfile.mkdtemp(prefix="serve-ready-"), "address")
        self.addCleanup(shutil.rmtree, os.path.dirname(ready), True)
        proc = subprocess.Popen([sys.executable, "-m", "lighthouse.testing.serve", "--port", "0",
                                 "--ready-file", ready, "--watch-stdin"], cwd=ROOT, env=env, stdin=subprocess.PIPE,
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, start_new_session=True)
        self.addCleanup(lambda: proc.poll() is None and (proc.terminate(), proc.wait(60)))
        self.assertTrue(until(lambda: os.path.isfile(ready) or proc.poll() is not None, 120, 0.1))
        self.assertIsNone(proc.poll(), proc.stderr.read().decode() if proc.poll() is not None else "")
        with open(ready, encoding="utf-8") as fh:
            url = fh.read().strip()
        with urllib.request.urlopen(f"{url}/api/home") as r:
            home = json.load(r)["home"]
        client = sv.connect(home)
        try:
            listed = {p["name"]: p for p in client.list()}
        finally:
            client.close()
        running = [int(p["pid"]) for p in listed.values() if p.get("pid") and p["state"] == "running"]
        web = int(listed[WEB]["pid"])
        self.addCleanup(_killed, running)                       # (whatever happens: none left running)
        os.kill(web, signal.SIGSTOP)
        proc.stdin.close()
        proc.wait(120)
        left = [p for p in running if _alive(p)]
        self.assertEqual(left, [], f"left running by its supervisor's end: {left} (the web server: {web})")

    def test_kill_supervised_kills_every_process_under_the_supervisor(self):
        """A supervisor stuck (SIGSTOP), its processes each a session of its own: killed, nothing of it left."""
        from lighthouse.testing.platform import kill_supervised
        home, sup = self.fake_supervisor()
        under = _under(sup.pid)
        self.addCleanup(_killed, [sup.pid, *under])
        os.kill(sup.pid, signal.SIGSTOP)
        self.assertTrue(kill_supervised(sup.pid, home))
        sup.wait(30)
        self.assertTrue(until(lambda: not any(_alive(p) for p in under), 10, 0.05),
                        [p for p in under if _alive(p)])

    def test_kill_supervised_leaves_alone_a_process_that_is_not_the_home_s_supervisor(self):
        """A pid that is not the home's supervisor -- gone and given to another process, or another home's -- is left
        alone, and what it is said: never the user's own supervisor and all it runs."""
        from lighthouse.testing.platform import kill_supervised
        other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"], start_new_session=True)
        self.addCleanup(_killed, [other.pid])
        home, sup = self.fake_supervisor()
        under = _under(sup.pid)
        self.addCleanup(_killed, [sup.pid, *under])
        elsewhere = tempfile.mkdtemp(prefix="gx-other-home-")
        self.addCleanup(shutil.rmtree, elsewhere, True)
        with unittest.mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            self.assertFalse(kill_supervised(other.pid, home))          # another command line
            self.assertFalse(kill_supervised(sup.pid, elsewhere))       # a supervisor, of another home
        self.assertIn(f"pid {other.pid} is not the supervisor of {home}", err.getvalue())
        for p in (other.pid, sup.pid, *under):
            self.assertTrue(_alive(p) and not _stopped(p), p)

    def fake_supervisor(self):
        """A process run as the supervisor's script with --home (a home of its own), running one process as a
        session of its own, that runs another -> (the home, the process)."""
        folder = tempfile.mkdtemp(prefix="gx-fake-sup-")
        self.addCleanup(shutil.rmtree, folder, True)
        home = os.path.join(folder, "home")
        os.makedirs(home)
        script = os.path.join(folder, "supervisor.py")
        with open(script, "w") as fh:
            fh.write("import subprocess, sys, time\n"
                     "c = subprocess.Popen([sys.executable, '-c', 'import subprocess, sys, time; "
                     "subprocess.Popen([sys.executable, \"-c\", \"import time; time.sleep(600)\"]); time.sleep(600)'], "
                     "start_new_session=True)\n"
                     "print(c.pid, flush=True)\n"
                     "time.sleep(600)\n")
        sup = subprocess.Popen([sys.executable, script, "--home", home], stdout=subprocess.PIPE, text=True,
                               start_new_session=True)
        self.addCleanup(lambda: sup.poll() is None and (_killed([sup.pid]), sup.wait(10)))
        child = int(sup.stdout.readline())
        self.assertTrue(until(lambda: len(_under(sup.pid)) >= 2, 30, 0.05), _under(sup.pid))
        self.assertIn(child, _under(sup.pid))
        return home, sup

    def test_the_harness_waits_longer_than_the_supervisor_does(self):
        """The harness's give-up longer than the supervisor's own wait before it kills the web server: the supervisor,
        not the harness, ends what it runs."""
        from lighthouse.cli import supervised
        from lighthouse.testing import platform, serve
        web = supervised.web(tempfile.gettempdir(), "127.0.0.1", 0, [], ROOT, {}, ["true"])
        self.assertGreater(platform.SUPERVISOR_WAIT, web.stop_wait)
        self.assertGreater(serve.STOP_WAIT, web.stop_wait)

    def test_the_playwright_helpers_are_where_it_says(self):
        got = subprocess.run([sys.executable, "-m", "lighthouse.testing.e2e_path"], cwd=ROOT,
                             env={**os.environ, "PYTHONPATH": ROOT}, capture_output=True, text=True, check=True)
        folder = got.stdout.strip()
        self.assertEqual(folder, e2e_path.E2E)
        for name in ("test.ts", "home.ts", "app-panels.ts", "pw.ts"):
            self.assertTrue(os.path.isfile(os.path.join(folder, name)), name)


def _alive(pid: int) -> bool:
    """Whether `pid` runs (a zombie, ended but not reaped yet, does not)."""
    got = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True)
    return got.returncode == 0 and bool(got.stdout.strip()) and not got.stdout.strip().startswith("Z")


def _stopped(pid: int) -> bool:
    got = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True)
    return got.stdout.strip().startswith("T")


def _under(pid: int) -> list:
    from lighthouse.testing.platform import descendants
    return descendants(pid)


def _killed(pids) -> None:
    for p in pids:
        try:
            os.kill(p, signal.SIGKILL)
        except OSError:
            pass


if __name__ == "__main__":
    unittest.main()
