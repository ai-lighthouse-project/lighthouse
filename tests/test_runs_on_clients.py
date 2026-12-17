"""An agent's run on a client (DESIGN.md, "Step 32", 32.3c2b): where it runs, kept on its row; what refuses it, in
plain words; drivers/later.py taking its launch at a socket there; the launch made there with the client's own
environment, paths and window (runtime/launch_there.py); what is held there when the link is down.

    RowTest        an agent's `machine`: none for a row from before (no step the user runs), none for a start that
                   names none (as before), kept for one that names a client; refused for a harness but Claude Code or
                   Codex, a machine not listed, a folder not a path there
    LaterTest      later.py's socket: the launch taken from the one connection, 0600 in a 0700 folder, removed once
                   taken; nothing within its wait: it ends with nothing run
    ProbeTest      a client refuses a run on another commit than its server's, with no window, with no endpoints, or
                   with no such folder -- each said plainly -- and takes one otherwise
    LaunchTest     the run's environment made the client's: the user's own, the launch's additions, LIGHTHOUSE_HOME the
                   node folder, the carried context service, the window for the server's platform in every address
    HeldTest       a terminal on a client whose link is down: what is typed refused in plain words, never lost unsaid

Every test runs on a home of its own, never the user's."""

import json
import os
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from typing import Any, Dict
from unittest import mock

TESTS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TESTS)
sys.path.insert(0, ROOT)
sys.path.insert(0, TESTS)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one

from lighthouse.agents.execution.runtime import agents, launch_there, on_machine  # noqa: E402
from lighthouse.agents.execution.runtime.drivers import held, later  # noqa: E402
from lighthouse.agents.execution.runtime.errors import SessionError  # noqa: E402
from lighthouse.core import home as homes  # noqa: E402
from lighthouse.core.machines import client as C, store  # noqa: E402
from test_run_tokens import HomeBase  # noqa: E402


class RowTest(HomeBase):
    def registry(self):
        from lighthouse.agents.execution.runtime.registry import Sessions
        return Sessions()

    def test_a_row_from_before_runs_on_the_home(self):
        from lighthouse.agents import db
        with db.transaction(agents.TABLE) as conn:
            conn.execute("UPDATE sessions SET machine = NULL")
        self.assertIsNone(agents.get("a1").machine, "no machine: the home, as before")

    def test_a_start_naming_none_runs_on_the_home_and_one_naming_a_client_keeps_it(self):
        made = self.registry().create("g", self.tmp.name, harness="claude")
        self.assertIsNone(agents.get(made.id).machine)
        store.add(self.tmp.name, "mac1", ["python3"], "/Users/u/.lighthouse-clients/srv/windows/srv/node")
        with mock.patch.object(on_machine.There, "probe", return_value=("/Users/u/work", "http://127.0.0.1:9")) as asked:
            made = self.registry().create("g", "~/work", harness="codex", machine="mac1")
        asked.assert_called_once_with("~/work", mock.ANY, make=True)    # (32.3d1: asked there at its start)
        self.assertEqual((agents.get(made.id).machine, agents.get(made.id).cwd), ("mac1", "/Users/u/work"),
                         "its folder as the client resolved it")
        made = self.registry().create("g", self.tmp.name, harness="claude", machine="local")
        self.assertIsNone(agents.get(made.id).machine, "`local`: the home")

    def test_what_can_t_run_on_a_client_is_refused_in_plain_words(self):
        store.add(self.tmp.name, "mac1", ["python3"], "/n")
        with self.assertRaisesRegex(SessionError,
                                    "Antigravity can't run on another machine yet: Claude Code and Codex can"):
            self.registry().create("g", "~/w", harness="antigravity", machine="mac1")
        with self.assertRaisesRegex(SessionError, "no machine vm2"):
            self.registry().create("g", "~/w", harness="claude", machine="vm2")
        with self.assertRaisesRegex(SessionError, "a full path, or ~/"):
            self.registry().create("g", "work", harness="claude", machine="mac1")

    def test_a_client_that_can_t_take_it_is_refused_at_its_start_and_nothing_is_kept(self):
        """(32.3d1) A client asked at the start -- not at the first message -- whose probe refuses (no window, another
        commit, unreachable): refused then, in its words, no row made and nothing asked there for a start refused
        before (a permission mode not known)."""
        store.add(self.tmp.name, "mac1", ["python3"], "/n")
        before = {a.id for a in agents.every()}
        why = "mac1 has no window onto its server (a client started with --no-window, or its window stopped)"
        with mock.patch.object(on_machine.There, "probe", side_effect=SessionError(why)) as asked:
            with self.assertRaisesRegex(SessionError, "has no window onto its server"):
                self.registry().create("g", "~/w", harness="claude", machine="mac1")
            with self.assertRaisesRegex(SessionError, "permission mode"):
                self.registry().create("g", "~/w", "nonsense", harness="claude", machine="mac1")
        self.assertEqual(asked.call_count, 1, "the refused permission mode asked nothing there")
        self.assertEqual({a.id for a in agents.every()}, before, "no row kept")


class TakeBackTest(HomeBase):
    """(found by the gcloud live check) An agent service started again -- every update -- takes back what a client
    holds for its agents there, bound to that client; a client not reached as it starts keeps its agents as they are
    (not stopped), each taken back before any launch there: never a second process on one session."""

    def setUp(self):
        super().setUp()
        from lighthouse.agents import db
        with db.transaction(agents.TABLE) as conn:
            conn.execute("UPDATE sessions SET machine = 'mac1', status = 'terminal' WHERE session_id = 'a1'")
            conn.execute("UPDATE sessions SET machine = 'mac2', status = 'terminal' WHERE session_id = 'cx'")
            conn.execute("UPDATE sessions SET status = 'terminal' WHERE session_id = 'old'")
        self.on = {"mac1": {"a1": [self.listing("a1", "mac1")]}, "mac2": {"cx": [self.listing("cx", "mac2")]}}
        self.reached = {"mac1"}

    def listing(self, sid, machine, name=None, started=1.0):
        return held.Listing(name=name or f"terminal-{sid}", pid=7, state="running", started=started,
                            kind=held.TERMINAL, session=sid, machine=machine)

    def patched(self):
        return mock.patch.multiple(held, held=lambda machine=None: self.on.get(machine, {}) if machine else {},
                                   client=lambda machine=None: object() if machine in self.reached else None,
                                   let_go=mock.DEFAULT)

    def test_a_client_s_runs_are_taken_back_and_an_unreached_one_s_left_as_they_are(self):
        from lighthouse.agents.execution.runtime.registry import Sessions
        from lighthouse.agents.execution.runtime.runner import Runner
        with self.patched(), mock.patch.object(Runner, "reattach") as reattached:
            r = Sessions()
            self.assertEqual(list(r.held), ["a1"])
            self.assertEqual(r.held["a1"][0].machine, "mac1")
            self.assertEqual(r.stopped_at_start, ["old"], "only the home's own, not held: mac2's not reached yet")
            self.assertEqual(agents.get("cx").status, "terminal")
            self.assertEqual(r.reattach(), ["a1"])
            self.assertEqual(reattached.call_args.args[0].machine, "mac1", "bound to its client")

    def test_one_not_reached_at_the_start_is_taken_back_before_any_launch_there(self):
        from lighthouse.agents.execution.runtime.registry import Sessions
        from lighthouse.agents.execution.runtime.runner import Runner
        with self.patched() as m:
            r = Sessions()
            self.reached.add("mac2")                           # (its link up again since)
            self.on["mac2"]["cx"].insert(0, self.listing("cx", "mac2", name="terminal-cx-older", started=0.5))
            runner = r._runner("cx")

            def taken(listing):
                runner.terminal = mock.MagicMock()
            with mock.patch.object(Runner, "reattach", side_effect=taken, autospec=False) as reattached, \
                    mock.patch.object(Runner, "_start_terminal") as started, \
                    mock.patch.object(Runner, "_hold_message") as held_for_it, \
                    mock.patch.object(Runner, "resize"), mock.patch.object(Runner, "listed"):
                runner.open_terminal(80, 24, prompt="hello")
            started.assert_not_called()
            self.assertEqual(reattached.call_args.args[0].name, "terminal-cx", "the newest")
            m["let_go"].assert_called_once_with("terminal-cx-older", "mac2")
            held_for_it.assert_called_once_with(runner.terminal, "hello")   # (typed once its box has the keys)


class LaterTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="gx-later-")
        self.sock = os.path.join(self.tmp, "node", "run", "launch", "r1.sock")

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, True)

    def test_it_takes_its_launch_from_the_one_connection_to_its_socket(self):
        out = os.path.join(self.tmp, "out.txt")
        proc = subprocess.Popen([sys.executable, "-P", "-m", "lighthouse.agents.execution.runtime.drivers.later",
                                 "--socket", self.sock], env={**os.environ, "PYTHONPATH": ROOT})
        self.addCleanup(proc.kill)
        deadline = time.time() + 20
        while not os.path.exists(self.sock) and time.time() < deadline:
            time.sleep(0.05)
        self.assertEqual(stat.S_IMODE(os.stat(self.sock).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.dirname(self.sock)).st_mode), 0o700)
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
            conn.connect(self.sock)
            conn.sendall(json.dumps({"argv": ["/bin/sh", "-c", f"echo launched > {out}"], "env": {}}).encode())
        self.assertEqual(proc.wait(20), 0)
        with open(out) as fh:
            self.assertEqual(fh.read().strip(), "launched")
        self.assertFalse(os.path.exists(self.sock), "removed once taken")

    def test_its_socket_is_worked_out_on_the_client_moved_where_too_long(self):
        node = os.path.join(self.tmp, "node")
        self.assertEqual(homes.launch_socket(node, "r1"), os.path.join(node, "run", "launch", "r1.sock"))
        deep = os.path.join(self.tmp, "x" * 80, "node")
        moved = homes.launch_socket(deep, "r1")
        self.assertTrue(moved.startswith(tempfile.gettempdir()) and moved.endswith("-launch/r1.sock"), moved)
        self.assertLess(len(os.fsencode(moved)), homes.SOCKET_MAX)

    def test_nothing_within_its_wait_ends_it_with_nothing_run(self):
        self.assertEqual(later.taken(self.sock, wait=0.3), -1)
        self.assertEqual(later.main(-1), 0)
        self.assertFalse(os.path.exists(self.sock))


class Node:
    """A client's folder, as `lighthouse client connect` leaves it: its mark, its node folder, its window's address, its
    endpoints' word."""

    def __init__(self, tmp: str, commit: str = "c" * 40, window: bool = True, endpoints: bool = True):
        self.folder = os.path.join(tmp, "clients", "srv")
        self.node = C.node_folder(self.folder, "srv")
        os.makedirs(os.path.join(self.node, "run", "server"), exist_ok=True)
        C.put_mark(self.folder, "srv", "mac1", True, commit)
        if window:
            run = os.path.join(C.window_folder(self.folder, "srv"), "run")
            os.makedirs(run, exist_ok=True)
            with open(os.path.join(run, "address.json"), "w") as fh:
                json.dump({"url": "http://127.0.0.1:61234", "pid": os.getpid()}, fh)
        if endpoints:
            with open(os.path.join(self.node, "run", "server", "endpoints.json"), "w") as fh:
                fh.write("{}")


class ProbeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="gx-probe-")
        self.work = os.path.join(self.tmp, "work")
        os.makedirs(self.work)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, True)

    def probe(self, n: Node, **asked: Any) -> Dict[str, Any]:
        with mock.patch.dict(os.environ, {"LIGHTHOUSE_HOME": n.node}):
            return launch_there.probe({"commit": "c" * 40, "cwd": self.work, "machine": "mac1", **asked})

    def test_a_client_that_can_run_it_takes_it(self):
        got = self.probe(Node(self.tmp))
        self.assertEqual(got, {"ok": True, "cwd": os.path.realpath(self.work), "platform": "http://127.0.0.1:61234"})

    def test_which_one_is_behind_is_said_by_this_checkout_s_history(self):
        """(step 34) the client newer than its server, older, or neither an update of the other: each said so."""
        repo = os.path.join(self.tmp, "repo")
        git = lambda *a: subprocess.run(["git", "-C", repo, *a], check=True, capture_output=True,  # noqa: E731
                                        text=True).stdout.strip()
        os.makedirs(repo)
        git("init", "-q")
        commit = lambda m: (git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty",  # noqa: E731
                                "-m", m), git("rev-parse", "HEAD"))[1]
        first = commit("first")
        second = commit("second")
        git("checkout", "-q", "-b", "other", first)
        aside = commit("aside")

        def asked(ours: str, theirs: str, at: str) -> str:
            """The refusal of a client at commit `ours` whose server runs `theirs` (its folder `at`)."""
            return self.probe(Node(os.path.join(self.tmp, at), commit=ours), commit=theirs)["refused"]

        with mock.patch.object(C, "CHECKOUT", repo):
            self.assertIn(f"mac1 runs a newer Lighthouse ({second[:8]}) than its server ({first[:8]})",
                          asked(second, first, "n"))
            self.assertIn("Update the server (`lighthouse update` on it)", asked(second, first, "n2"))
            self.assertIn(f"mac1 runs an older Lighthouse ({first[:8]}) than its server ({second[:8]})",
                          asked(first, second, "o"))
            said = asked(aside, second, "a")
            self.assertIn(f"mac1 runs Lighthouse {aside[:8]} and its server {second[:8]}, neither an update of the other",
                          said)
            self.assertIn("Put both on one version (`lighthouse update` on each)", said)

    def test_each_reason_it_can_t_is_said_plainly(self):
        said = self.probe(Node(self.tmp, commit="d" * 40))["refused"]    # (its server's commit not here: behind)
        self.assertIn("mac1 runs an older Lighthouse (dddddddd) than its server (cccccccc): an agent runs on a client "
                      "only when it runs the same Lighthouse as its server. Update this client", said)
        self.assertIn("lighthouse client restart", said)
        said = self.probe(Node(os.path.join(self.tmp, "u")), commit="")["refused"]       # (its server's not known)
        self.assertIn("can't tell whether mac1 runs the same Lighthouse as its server (its server says no commit)", said)
        said = self.probe(Node(os.path.join(self.tmp, "w"), window=False))["refused"]
        self.assertIn("no window onto its server", said)
        said = self.probe(Node(os.path.join(self.tmp, "e"), endpoints=False))["refused"]
        self.assertIn("--no-endpoints", said)
        said = self.probe(Node(os.path.join(self.tmp, "f")), cwd=os.path.join(self.tmp, "nowhere"))["refused"]
        self.assertIn("no folder", said)
        with mock.patch.object(C, "agent_layer_missing", return_value="its Python lacks aiohttp"):
            said = self.probe(Node(os.path.join(self.tmp, "p")))["refused"]
        self.assertIn("no agent can run on mac1: its Python lacks aiohttp", said)


class ProbeMakesTest(unittest.TestCase):
    def test_a_new_agent_s_folder_is_made_there_and_only_when_asked(self):
        tmp = tempfile.mkdtemp(prefix="gx-probe-make-")
        self.addCleanup(__import__("shutil").rmtree, tmp, True)
        n, new = Node(tmp), os.path.join(tmp, "new", "work")
        with mock.patch.dict(os.environ, {"LIGHTHOUSE_HOME": n.node}):
            said = launch_there.probe({"commit": "c" * 40, "cwd": new, "machine": "mac1"})
            self.assertEqual(said["refused"], f"no folder {new} on mac1")
            self.assertFalse(os.path.exists(new), "not made unless asked")
            said = launch_there.probe({"commit": "c" * 40, "cwd": new, "machine": "mac1", "make": True})
        self.assertEqual(said, {"ok": True, "cwd": os.path.realpath(new), "platform": "http://127.0.0.1:61234"})
        self.assertTrue(os.path.isdir(new))


class LaunchTest(unittest.TestCase):
    def test_the_run_s_environment_and_addresses_are_made_the_client_s(self):
        tmp = tempfile.mkdtemp(prefix="gx-launch-there-")
        self.addCleanup(__import__("shutil").rmtree, tmp, True)
        n = Node(tmp)
        work = os.path.join(tmp, "work")
        os.makedirs(work)
        caught: Dict[str, Any] = {}

        def launched(harness, run, at, entry=None):
            caught.update(harness=harness, run=run, at=at, entry=entry)
            from lighthouse.agents.execution.harnesses.launching import Launch
            return Launch(argv=["claude", *run.args], env=run.env, notes=["n"])

        run = {"harness": "claude", "commit": "c" * 40, "cwd": work, "group": "g", "channel": "a1", "pid": 42,
               "args": ["--mcp-config", '{"url": "http://127.0.0.1:4200/mcp/a1"}'],
               "extra": {"LIGHTHOUSE_AGENT": "a1", "LIGHTHOUSE_PLATFORM": "http://127.0.0.1:4200",
                         "LIGHTHOUSE_HOME": "/server/home", "PATH": "/server/agents/bin:/usr/bin",
                         "PYTHONPATH": "/server/lighthouse"},
               "platform": "http://127.0.0.1:4200", "entry": {"port": 4117},
               "machine": {"agent": "a1", "url": "http://127.0.0.1:4200/api/apps/executor/mcp", "prefix": "executor_",
                           "cwd": work, "env": {"LIGHTHOUSE_AGENT": "a1", "LIGHTHOUSE_HOME": "/server/home",
                                                "LIGHTHOUSE_PLATFORM": "http://127.0.0.1:4200"}}}
        user = {"HOME": "/Users/u", "PATH": "/opt/homebrew/bin:/usr/bin", "SERVER_ONLY": "x"}
        with mock.patch.dict(os.environ, {"LIGHTHOUSE_HOME": n.node, **user}, clear=True), \
                mock.patch("lighthouse.agents.execution.harnesses.launching.launch", side_effect=launched):
            said = launch_there.launch(run)
        self.assertEqual(said["cwd"], os.path.realpath(work))
        r = caught["run"]
        self.assertEqual(caught["at"], n.node, "the node folder its home, never the client's own ~/.lighthouse")
        self.assertEqual(r.env["LIGHTHOUSE_HOME"], n.node)
        self.assertEqual(r.env[homes.CONTEXT_ENV], homes.carried_socket(n.node, "context"))
        self.assertEqual(r.env["LIGHTHOUSE_PLATFORM"], "http://127.0.0.1:61234")
        self.assertEqual(r.env["HOME"], user["HOME"], "the user's own")
        self.assertEqual(r.env["PATH"], os.pathsep.join([os.path.join(n.node, "run", "bin"), user["PATH"]]),
                         "this client's `lighthouse` first, then the user's own PATH: never the server's")
        self.assertNotIn("PYTHONPATH", r.env, "the server's paths are not this machine's")
        self.assertNotIn("SERVER_ONLY", r.env, "only what USER_ENV names of this machine's")
        self.assertEqual(r.env["LIGHTHOUSE_AGENT"], "a1", "the launch's additions")
        self.assertIn("http://127.0.0.1:61234/mcp/a1", r.args[1], "the window in place of the server's platform")
        self.assertEqual((r.pid, r.channel, caught["entry"]), (42, "a1", {"port": 4117}))
        m = r.machine                                        # its executor's commands: this client's, the same way
        self.assertEqual(m.url, "http://127.0.0.1:61234/api/apps/executor/mcp")
        self.assertEqual((m.env["LIGHTHOUSE_HOME"], m.env["LIGHTHOUSE_PLATFORM"]), (n.node, "http://127.0.0.1:61234"))
        self.assertEqual(m.env["PATH"], r.env["PATH"], "this client's `lighthouse` first, then the user's own")

    def test_codex_s_mcp_servers_file_is_written_in_the_client_s_codex_home(self):
        """Codex's MCP servers' file (codex/launcher.py's `servers_file`) is made by the launch, which runs on the machine
        codex runs on: on a client, in that user's codex home, for the run's process there (its later.py's pid)."""
        from lighthouse.agents.execution.harnesses.codex import launcher as codex
        from lighthouse.agents.execution.model_calls.relays import HookServers
        tmp = tempfile.mkdtemp(prefix="gx-codex-there-")
        self.addCleanup(__import__("shutil").rmtree, tmp, True)
        n, work, user_home = Node(tmp), os.path.join(tmp, "work"), os.path.join(tmp, "user")
        os.makedirs(work)
        os.makedirs(os.path.join(user_home, ".codex"))
        server_home = os.path.join(tmp, "server-codex")       # (the server's: never written)
        os.makedirs(server_home)

        class Servers(HookServers):
            def serving(self, *a, **k):
                return "http://127.0.0.1:4013", True

        pid = os.getpid()                                    # (the run's process there: alive, so not pruned)
        run = {"harness": "codex", "commit": "c" * 40, "cwd": work, "group": "g", "channel": "a1", "pid": pid,
               "args": ["-c", 'mcp_servers.ag-apps.url="http://127.0.0.1:4200/mcp/a1"',
                        "-c", 'mcp_servers.ag-apps.bearer_token_env_var="LIGHTHOUSE_RUN_TOKEN"'],
               "extra": {}, "platform": "http://127.0.0.1:4200", "name": None}
        with mock.patch.dict(os.environ, {"LIGHTHOUSE_HOME": n.node, "HOME": user_home, "PATH": "/usr/bin",
                                          "CODEX_HOME": server_home}, clear=True), \
                mock.patch.object(codex, "HookServers", Servers), mock.patch.object(codex, "catalog", return_value={}), \
                mock.patch.object(codex, "takes", return_value=True):
            said = launch_there.launch(run)
        self.assertNotIn("refused", said)
        mine = os.path.join(user_home, ".codex", f"lighthouse-{pid}.config.toml")
        self.assertTrue(os.path.exists(mine), os.listdir(os.path.join(user_home, ".codex")))
        with open(mine) as fh:
            self.assertIn("http://127.0.0.1:61234/mcp/a1", fh.read(), "the client's window, as the -c had it there")
        self.assertEqual(os.listdir(server_home), [], "the server's CODEX_HOME is not the client's: nothing there")
        self.assertTrue(any(mine in note for note in said["notes"]), said["notes"])

    def test_its_folder_is_trusted_on_the_client_never_on_the_server(self):
        """(found by the gcloud live check) The folder trust a harness keeps in its settings file is the client's: the
        server makes none for a run on a client (`there`), and the launch there makes it in the client user's file --
        Claude Code's ~/.claude.json, Codex's a `-c` of its command line."""
        from lighthouse.agents.execution.runtime import launch
        from lighthouse.agents.model.agent import Agent
        tmp = tempfile.mkdtemp(prefix="gx-trust-there-")
        self.addCleanup(__import__("shutil").rmtree, tmp, True)
        n, work, user_home = Node(tmp), os.path.join(tmp, "work"), os.path.join(tmp, "user")
        os.makedirs(work)
        os.makedirs(user_home)
        with open(os.path.join(user_home, ".claude.json"), "w") as fh:    # (Claude Code made it on its first run)
            json.dump({"projects": {}}, fh)
        a = Agent(id="a1", group="g", harness="claude", cwd=work, permission_mode="auto", created_at="",
                  machine="mac1")
        with mock.patch.object(launch, "trusts_folders", return_value=True), \
                mock.patch("lighthouse.agents.execution.harnesses.claude.launcher.trust_folder") as trusted_here:
            launch.terminal_command(a, False, False, None, False, lambda _: "s1", lambda _: [], there=True)
            trusted_here.assert_not_called()
            launch.terminal_command(a, False, False, None, False, lambda _: "s1", lambda _: [])
            trusted_here.assert_called_once()                       # (a run on the home: as before)
        caught: Dict[str, Any] = {}

        def launched(harness, run, at, entry=None):
            caught[harness] = list(run.args)
            from lighthouse.agents.execution.harnesses.launching import Launch
            return Launch(argv=[harness, *run.args], env=run.env)

        for harness in ("claude", "codex"):
            run = {"harness": harness, "commit": "c" * 40, "cwd": work, "group": "g", "channel": "a1", "pid": 42,
                   "args": ["--x"], "extra": {}, "platform": "http://127.0.0.1:4200", "trust": True}
            with mock.patch.dict(os.environ, {"LIGHTHOUSE_HOME": n.node, "HOME": user_home, "PATH": "/usr/bin"},
                                 clear=True), \
                    mock.patch("lighthouse.agents.execution.harnesses.launching.launch", side_effect=launched):
                launch_there.launch(run)
        with open(os.path.join(user_home, ".claude.json")) as fh:
            projects = json.load(fh)["projects"]
        self.assertEqual(list(projects), [os.path.realpath(work)])
        self.assertTrue(projects[os.path.realpath(work)]["hasTrustDialogAccepted"])
        self.assertEqual(caught["claude"], ["--x"], "Claude Code's trust is its settings file's: no argument")
        self.assertEqual(caught["codex"][:2], ["-c", 'projects={%s={trust_level="trusted"}}'
                                                     % json.dumps(os.path.realpath(work))])
        self.assertEqual(os.listdir(user_home), [".claude.json"], "nothing else of the user's written")


class HeldTest(unittest.TestCase):
    def test_what_is_typed_while_its_link_is_down_is_refused_plainly(self):
        t = held.Held(1, -1).bind("terminal-x", 0, "mac1")
        with mock.patch.object(held, "client", return_value=None):
            with self.assertRaises(OSError) as caught:
                t.write(b"hello")
        self.assertIn("mac1 is not reachable now", str(caught.exception))
        self.assertIn("try again once its link is back", str(caught.exception))

    def test_its_reader_waits_for_the_link_and_goes_on_from_where_it_read(self):
        t = held.Held(1, -1).bind("terminal-x", 5, "mac1")
        answers = iter([None, None, mock.Mock(output=mock.Mock(return_value=(b"more", 5, 9, False, None)))])
        with mock.patch.object(held, "client", side_effect=lambda m=None: next(answers)), \
                mock.patch.object(held, "AWAY", 0.01), mock.patch.object(held.sv, "current", return_value=object()):
            self.assertEqual(t._take(0.0), b"more")
        self.assertEqual(t.held_seq, 9)


_ = (threading,)

if __name__ == "__main__":
    unittest.main()
