"""One process per session: execution records which process has each session open (agents.db's `claims`, claimed by
its launcher and by each call: lighthouse/agents/execution/runtime/claims.py, since step 22.5b), refuses a second one -- a
launch, a call after /resume -- and the platform's chat messages any closed Claude Code session, letting it go after
each turn."""
import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from context_lines import Typed  # noqa: E402
from lighthouse.agents.context.store import connection, paths  # noqa: E402
from lighthouse.agents.execution.runtime import claims  # noqa: E402
from lighthouse.utils.processes.recorded import identity  # noqa: E402
from lighthouse.agents.execution.harnesses.launching import LaunchError  # noqa: E402
from lighthouse.agents.execution.harnesses.claude import hook as claude_ag  # noqa: E402
from lighthouse.agents.execution.harnesses.claude.launcher import session_args  # noqa: E402
from context_lines import Requests  # noqa: E402
from lighthouse.agents.execution.model_calls.relay import Answer  # noqa: E402
from lighthouse.agents.knowledge.agents import home as view_home
from lighthouse.agents.knowledge.state import status as view_status
from lighthouse.agents.execution.runtime import sessions  # noqa: E402
from test_platform import HomeBase  # noqa: E402
from test_platform_sessions import SessionsBase  # noqa: E402

#: Where a process can be told, so claimed: Linux (/proc), macOS (its kernel: recorded.py, darwin.py, 2026-12-09).
TOLD = sys.platform.startswith("linux") or sys.platform == "darwin"
SID = "0b9e7a52-61b1-4c9b-9a3e-5d2f3a1c7e10"


def sleeper():
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    return child, identity(child.pid)


@unittest.skipUnless(TOLD, "neither Linux nor macOS: no process can be told")
class ClaimTest(HomeBase):
    def test_one_running_process_per_session(self):
        child, other = sleeper()
        self.addCleanup(child.kill)
        me = identity(os.getpid())
        self.assertTrue(claims.claim("s1", other, "launcher")["claimed"])
        self.assertTrue(claims.claim("s1", other, "call")["claimed"])         # again: still its
        held = claims.claim("s1", me, "launcher")["holder"]
        self.assertEqual((held["pid"], held["opened_by"]), (child.pid, "launcher"))
        self.assertEqual(claims.holder("s1")["pid"], child.pid)
        child.kill()
        child.wait()
        self.assertIsNone(claims.holder("s1"))                         # it ended: holds nothing
        self.assertTrue(claims.claim("s1", me, "launcher")["claimed"])
        self.assertEqual(claims.holder("s1")["pid"], os.getpid())

    def test_an_idle_holder_that_yields_is_stopped_and_the_session_taken(self):
        child, other = sleeper()
        self.addCleanup(child.kill)
        me = identity(os.getpid())
        claims.claim("s1", other, "launcher")
        self.assertTrue(claims.hold("s1", other, True))                  # between turns: gives way
        got = claims.claim("s1", me, "launcher")
        self.assertEqual((got["claimed"], got["took_over"]["pid"]), (True, child.pid))
        self.assertEqual(child.wait(timeout=5), -15)                                 # stopped
        self.assertEqual(claims.holder("s1")["pid"], os.getpid())
        self.assertFalse(claims.hold("s1", other, False))                # its next turn: refused

    def test_a_live_pid_with_another_start_is_not_the_claimer_and_never_signalled(self):
        """A claim whose pid now runs another process (its start another): that one holds nothing -- the session is
        free -- and is never stopped, though the claim said it gave way."""
        child, other = sleeper()
        self.addCleanup(child.kill)
        reused = {"pid": child.pid, "started": "another start"}
        claims.claim("s1", reused, "launcher")
        self.assertTrue(claims.hold("s1", reused, True))                 # gave way, between turns
        self.assertIsNone(claims.holder("s1"))                           # not the process that runs there now
        got = claims.claim("s1", identity(os.getpid()), "launcher")
        self.assertEqual(got, {"claimed": True})                         # taken, nothing taken over
        time.sleep(0.2)
        self.assertIsNone(child.poll())                                  # never signalled
        self.assertEqual(claims.holder("s1")["pid"], os.getpid())

    def test_a_holder_that_cannot_be_told_is_never_signalled(self):
        """A holder that gave way, but whose running can't be told: refused as one that holds it, never stopped."""
        child, other = sleeper()
        self.addCleanup(child.kill)
        claims.claim("s1", other, "launcher")
        claims.hold("s1", other, True)
        with unittest.mock.patch.object(claims, "_alive", return_value=None):
            got = claims.claim("s1", identity(os.getpid()), "launcher")
        self.assertEqual((got["claimed"], got["holder"]["pid"]), (False, child.pid))
        time.sleep(0.2)
        self.assertIsNone(child.poll())

    def test_a_refusal_names_the_holder_and_what_to_do(self):
        from lighthouse.agents.execution.harnesses import launching
        child, other = sleeper()
        self.addCleanup(child.kill)
        with unittest.mock.patch.object(claims, "told", return_value=True):
            launching.claim(self.tmp.name, "g", "s1", child.pid)
            with self.assertRaises(LaunchError) as refused:
                launching.claim(self.tmp.name, "g", "s1", os.getpid())
        said = str(refused.exception)
        for words in (f"session s1 is already open in another process: {child.pid} (", "time.sleep(30)", "since ",
                      "Close it there, or go on in that one"):
            self.assertIn(words, said)
        with unittest.mock.patch("lighthouse.utils.processes.recorded.command", return_value=(
                '/Users/u/.local/share/claude/versions/2.1.340/claude-code-binary --model haiku --mcp-config '
                '{"mcpServers": {"ag-apps": {"type": "http", "alwaysLoad": true, "timeout": 900000}}} --allowedTools=' +
                ",".join(["mcp__ag-apps__x"] * 9) + ' --resume 0b9e7a52-61b1-4c9b-9a3e-5d2f3a1c7e10')):
            self.assertEqual(claims.named(42, "then"), "42 (claude-code-binary --model haiku --mcp-config ... --resume "
                                                       "0b9e7a52-61b1-4c9b-9a3e-5d2f3a1c7e10), since then")

    def test_a_client_s_node_keeps_no_claims(self):
        """(32.3c2b) A client's node -- its server's services carried there -- keeps no claims: a run there is held by
        its client's supervisor, and the node has no database service to keep them in. A launch there claims nothing,
        at once (it waited for one, then failed: 2026-12-09)."""
        from lighthouse.agents.execution.harnesses import launching
        from lighthouse.core import home as homes
        node = tempfile.mkdtemp(prefix="gx-node-")
        self.addCleanup(__import__("shutil").rmtree, node, True)
        os.makedirs(os.path.join(node, homes.RUN, homes.SERVER_RUN))
        open(os.path.join(node, homes.RUN, homes.SERVER_RUN, homes.ENDPOINTS_SAID), "w").close()
        child, other = sleeper()
        self.addCleanup(child.kill)
        self.assertTrue(claims.kept(self.tmp.name))
        self.assertFalse(claims.kept(node))
        begun = time.monotonic()
        self.assertIsNone(launching.claim(node, "g", "s1", child.pid))
        self.assertIsNone(launching.claim(node, "g", "s1", os.getpid()))         # a second one too: nothing kept
        self.assertLess(time.monotonic() - begun, 1.0)
        self.assertIsNone(claims.holder("s1"))

    def owing(self):
        """The home's claims owed (session_sync.py's `owe_claim`) kept in a file of the test's, as a copy keeps them."""
        from lighthouse.agents.execution.runtime import session_sync
        owed = os.path.join(self.tmp.name, "session-sync", "pending.db")
        patch = unittest.mock.patch.object(session_sync, "path", return_value=__import__("pathlib").Path(owed))
        patch.start()
        self.addCleanup(patch.stop)
        return session_sync

    def test_a_copy_whose_server_is_not_reached_opens_the_platform_s_sessions_and_owes_their_claims(self):
        """The claim is the server's to keep: a copy that cannot reach it can neither make nor check one. The
        platform's launch -- a new agent's, a resumed one's: the same claim of a known session -- goes on and says so,
        its claim owed; nothing is recorded meanwhile. launching.launch says which a launch is: a terminal's run is
        the one given a token (`lighthouse <harness>`)."""
        from lighthouse.agents.execution.harnesses import launching
        from lighthouse.core.db.client import UpstreamDown
        session_sync = self.owing()
        me = identity(os.getpid())
        with unittest.mock.patch.object(claims, "claim", side_effect=UpstreamDown("the server is not reached")):
            for sid in ("new-agent", "resumed-agent"):
                said = launching.claim(self.tmp.name, "g", sid, os.getpid(), platform=True)
                self.assertIn("not claimed while this machine's server is not reached", said)
                self.assertIsNone(claims.holder(sid, home=self.tmp.name))           # nothing recorded meanwhile
        import sqlite3
        with sqlite3.connect(session_sync.path(self.tmp.name)) as conn:
            self.assertEqual(sorted(conn.execute("SELECT session, pid, started FROM owed_claims")),
                             [("new-agent", me["pid"], me["started"]), ("resumed-agent", me["pid"], me["started"])])
        asked = []
        with unittest.mock.patch.dict(os.environ, {"LIGHTHOUSE_STUB_HARNESS": "1"}), \
                unittest.mock.patch.object(launching, "claim", side_effect=lambda *a, **k: asked.append(k)):
            for token in (False, True):
                run = launching.Run([], [], dict(os.environ), "g", self.tmp.name, False, channel=SID, pid=os.getpid())
                launching.launch("claude", run, self.tmp.name, {}, check=False, token=token)
        self.assertEqual(asked, [{"platform": True}, {"platform": False}])

    def test_a_copy_whose_server_is_not_reached_refuses_a_terminal_s_launch_and_says_what_to_do(self):
        """A terminal's launch (`lighthouse <harness>`) is refused while the server is not reached, so no second
        process opens a session the platform may have open; the refusal says to use Chat or wait. Any other failure
        stays as it is."""
        import sqlite3
        from lighthouse.agents.execution.harnesses import launching
        from lighthouse.core.db.client import UpstreamDown
        self.owing()
        with unittest.mock.patch.object(claims, "claim", side_effect=UpstreamDown("the server is not reached")):
            with self.assertRaises(LaunchError) as refused:
                launching.claim(self.tmp.name, "g", "s1", os.getpid())
        self.assertIn("cannot be opened from a terminal while this machine's server is not reached", str(refused.exception))
        self.assertIn("Open it in Lighthouse's Chat", str(refused.exception))
        self.assertIn("or here once the server is back", str(refused.exception))
        self.assertIsNone(claims.holder("s1", home=self.tmp.name))
        for platform in (False, True):
            with unittest.mock.patch.object(claims, "claim", side_effect=sqlite3.OperationalError("database is locked")):
                with self.assertRaises(sqlite3.OperationalError):
                    launching.claim(self.tmp.name, "g", "s1", os.getpid(), platform=platform)

    def test_once_the_server_answers_the_owed_claim_is_made_at_the_next_hold_never_over_a_live_holder(self):
        """A process the platform opened offline holds nothing on the server. At its next hold the claim it owes is
        made -- where no row is, or the row's holder has ended -- then held; never over another process that runs:
        then False, taken over (no longer owed). A process that owes none is as before: False, it never had it."""
        from lighthouse.core.db.client import UpstreamDown
        from lighthouse.agents.execution.harnesses import launching
        session_sync = self.owing()
        me = identity(os.getpid())

        def owe(sid):
            with unittest.mock.patch.object(claims, "claim", side_effect=UpstreamDown("not reached")):
                launching.claim(self.tmp.name, "g", sid, os.getpid(), platform=True)

        owe("none-there")
        self.assertTrue(claims.hold("none-there", me, True, home=self.tmp.name))
        self.assertEqual((claims.holder("none-there", home=self.tmp.name)["pid"],
                          claims.holder("none-there", home=self.tmp.name)["yields"]), (os.getpid(), True))
        self.assertIsNone(session_sync.pay_claim(self.tmp.name, "none-there"))        # paid: owed no more
        ended, gone = sleeper()
        claims.claim("ended-there", gone, "launcher", home=self.tmp.name)
        ended.kill()
        ended.wait()
        owe("ended-there")
        self.assertTrue(claims.hold("ended-there", me, False, home=self.tmp.name))
        self.assertEqual(claims.holder("ended-there", home=self.tmp.name)["pid"], os.getpid())
        child, other = sleeper()
        self.addCleanup(child.kill)
        claims.claim("live-there", other, "launcher", home=self.tmp.name)
        owe("live-there")
        self.assertFalse(claims.hold("live-there", me, True, home=self.tmp.name))      # never over a live holder
        self.assertEqual(claims.holder("live-there", home=self.tmp.name)["pid"], child.pid)
        self.assertIsNone(child.poll())                                                 # nor signalled
        self.assertIsNone(session_sync.pay_claim(self.tmp.name, "live-there"))          # owed no more
        self.assertFalse(claims.hold("never-owed", me, True, home=self.tmp.name))      # as before

    def test_a_terminal_opening_it_as_the_server_comes_back_takes_it_over_as_today(self):
        """The one window: the server back, a terminal opens the session before the platform's process (opened
        offline, its claim owed) has held it or made a call. The terminal's claim finds no row and is taken; the
        upload worker's payment, then the platform's next hold, find it held by a process that runs and does not yield:
        False -- taken over, as when a terminal takes over an idle agent today (the runner's queue handled as then) --
        and the terminal is never signalled."""
        from lighthouse.core.db.client import UpstreamDown
        from lighthouse.agents.execution.harnesses import launching
        session_sync = self.owing()
        me = identity(os.getpid())
        with unittest.mock.patch.object(claims, "claim", side_effect=UpstreamDown("not reached")):
            launching.claim(self.tmp.name, "g", "s1", os.getpid(), platform=True)
        child, terminal = sleeper()
        self.addCleanup(child.kill)
        self.assertTrue(claims.claim("s1", terminal, "launcher", home=self.tmp.name)["claimed"])   # the terminal's
        said = []
        session_sync._pay_claims(self.tmp.name, session_sync.path(self.tmp.name), said.append)       # the worker's round
        self.assertEqual(len(said), 1)
        self.assertIn("gives it up at its next turn", said[0])
        self.assertFalse(claims.hold("s1", me, False, home=self.tmp.name))           # the platform's next hold
        self.assertEqual(claims.holder("s1", home=self.tmp.name)["pid"], child.pid)
        self.assertIsNone(child.poll())

    def test_a_holder_that_stopped_giving_way_keeps_it(self):
        child, other = sleeper()
        self.addCleanup(child.kill)
        claims.claim("s1", other, "launcher")
        claims.hold("s1", other, True)
        self.assertTrue(claims.hold("s1", other, False))                 # a turn begins
        got = claims.claim("s1", identity(os.getpid()), "launcher")
        self.assertEqual((got["claimed"], got["holder"]["pid"]), (False, child.pid))
        self.assertIsNone(child.poll())

    def test_a_process_holds_one_session(self):
        me = identity(os.getpid())
        claims.claim("s1", me, "call")
        claims.claim("s2", me, "call")                                 # /resume to another
        self.assertIsNone(claims.holder("s1"))
        self.assertEqual(claims.holder("s2")["pid"], os.getpid())

    def test_kept_in_agents_db_not_the_context_side_s(self):
        """Execution's table, in agents.db (step 22.5b); the context side has none, and its interface no `claim`."""
        import json
        import sqlite3
        from lighthouse.agents import db
        claims.claim("s1", identity(os.getpid()), "launcher")
        with db.reading() as conn:
            self.assertEqual([r[0] for r in conn.execute("SELECT session FROM claims")], ["s1"])
        conn = sqlite3.connect(paths.context_db())
        self.addCleanup(conn.close)
        self.assertIsNone(conn.execute("SELECT name FROM sqlite_master WHERE name = '_open'").fetchone())
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "lighthouse", "agents", "protocols", "context.json"), encoding="utf-8") as fh:
            self.assertNotIn("claim", json.load(fh)["ops"])

    def test_the_runtime_s_hold_and_launcher_s_claim(self):
        """What the runtime says between a platform agent's turns (sessions.py's `hold`) and what a launch claims
        (launching.py's `claim`), on execution's claims, each told the home's change feed."""
        from lighthouse.agents.execution.harnesses import launching
        child, other = sleeper()
        self.addCleanup(child.kill)
        told = []
        with unittest.mock.patch.object(claims, "told", side_effect=lambda *a, **k: told.append(a[0])):
            self.assertFalse(sessions.hold("g", "s1", child.pid, True))                    # not its yet
            self.assertIsNone(launching.claim(self.tmp.name, "g", "s1", child.pid))
            with self.assertRaises(LaunchError):
                launching.claim(self.tmp.name, "g", "s1", os.getpid())                     # held: refused
            self.assertEqual(claims.holder("s1")["opened_by"], "launcher")
            self.assertTrue(sessions.hold("g", "s1", child.pid, True))
            self.assertTrue(claims.holder("s1")["yields"])
            self.assertIn("took it over", launching.claim(self.tmp.name, "g", "s1", os.getpid()))
        self.assertEqual(child.wait(timeout=5), -15)
        self.assertEqual(told, ["g", "g", "g"])

    def test_the_platform_sees_who_has_it_open(self):
        child, other = sleeper()
        self.addCleanup(child.kill)
        claims.claim("c1", other, "launcher")
        a = next(a for g in view_home.home(sessions.stored())["gatherers"] for a in g["agents"] if a["channel"] == "c1")
        self.assertEqual((a["holder"]["pid"], a["alive"]), (child.pid, True))
        self.assertEqual(sessions.holder("g", "c1").pid, child.pid)
        child.kill()
        child.wait()
        a = next(a for g in view_home.home(sessions.stored())["gatherers"] for a in g["agents"] if a["channel"] == "c1")
        self.assertNotIn("holder", a)
        self.assertIsNone(sessions.holder("g", "c1"))


class SessionArgsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = {"CLAUDE_CONFIG_DIR": self.tmp.name}

    def test_the_session_a_run_opens(self):
        self.assertEqual(session_args(["--resume", SID, "-p"], self.env, "/w"), (["--resume", SID, "-p"], SID))
        self.assertEqual(session_args([f"--resume={SID}"], self.env, "/w"), (["--resume", SID], SID))
        self.assertEqual(session_args(["-r", SID], self.env, "/w"), (["--resume", SID], SID))
        self.assertEqual(session_args(["--session-id", SID], self.env, "/w"), (["--session-id", SID], SID))
        self.assertEqual(session_args(["--resume", SID, "--fork-session"], self.env, "/w")[1], None)   # a new one
        self.assertEqual(session_args(["-p", "hi"], self.env, "/w"), (["-p", "hi"], None))

    def test_resume_with_no_id_is_refused(self):
        for args in (["--resume"], ["-r"], ["--resume", "-p"], ["--resume", "my search"]):
            with self.assertRaises(LaunchError, msg=args):
                session_args(args, self.env, "/w")

    def test_continue_is_the_newest_session_of_the_directory(self):
        d = os.path.join(self.tmp.name, "projects", "-w-my-proj")
        os.makedirs(d)
        older, newer = SID, SID[:-1] + "1"
        for name, at in ((older, 100), (newer, 200)):
            open(os.path.join(d, name + ".jsonl"), "w").close()
            os.utime(os.path.join(d, name + ".jsonl"), (at, at))
        self.assertEqual(session_args(["--continue", "-p"], self.env, "/w/my_proj"), (["--resume", newer, "-p"], newer))
        self.assertEqual(session_args(["-c"], self.env, "/elsewhere"), (["-c"], None))      # none: Claude Code says so


class HookRefusalTest(unittest.TestCase):
    """Claude Code's hook claims the call's session (execution's claims, in agents.db) before it asks for context."""

    class Client(Typed):
        def __init__(self):
            self.asked = []

        async def request(self, op, body=None, timeout=None):
            if op == "latest":                   # a gatherer with nothing stored yet
                return {"events": []}
            if op == "insert":                   # what the hook records besides the conversation: kept apart
                return {"rows": []}
            self.asked.append(op)
            return {"context": body["events"], "note": "ok"}

        async def stop(self):
            pass

    def call(self, client, process, claimed):
        hook = claude_ag.ClaudeHook(context=Requests(lambda gatherer: client), log=lambda g, l: None)
        req = SimpleNamespace(method="POST", path="/v1/messages", label="g", headers={"X-Claude-Code-Session-Id": "sess"},
                              body={"model": "m", "tools": [{"name": "Bash"}],
                                    "messages": [{"role": "user", "content": [{"type": "text", "text": "hi"}]}]},
                              process=process, state={})
        self.claimed = []
        answer = {"claimed": True} if claimed else {"claimed": False, "holder": {"pid": 4242, "opened_at": "t"}}
        with unittest.mock.patch.object(claims, "claim", side_effect=lambda *a, **k: self.claimed.append(a) or answer), \
                unittest.mock.patch.object(claims, "told", return_value=True):
            return asyncio.run(hook(req))

    def test_a_call_on_a_session_another_process_has_open_is_refused(self):
        client = self.Client()
        out = self.call(client, {"pid": 1, "started": "b:1"}, claimed=False)
        self.assertIsInstance(out, Answer)
        self.assertEqual(out.status, 400)
        self.assertIn("is already open in another process: 4242", out.body["error"]["message"])
        self.assertIn("Close it there, or go on in that one", out.body["error"]["message"])
        self.assertEqual(self.claimed, [("sess", {"pid": 1, "started": "b:1"}, "call")])
        self.assertEqual(client.asked, [])                               # nothing stored, no context asked

    def test_on_a_client_s_node_nothing_is_claimed(self):
        from lighthouse.core import home as homes
        node = tempfile.mkdtemp(prefix="gx-node-")
        self.addCleanup(__import__("shutil").rmtree, node, True)
        os.makedirs(os.path.join(node, homes.RUN, homes.SERVER_RUN))
        open(os.path.join(node, homes.RUN, homes.SERVER_RUN, homes.ENDPOINTS_SAID), "w").close()
        client = self.Client()
        with unittest.mock.patch.object(homes, "HOME", node):
            out = self.call(client, {"pid": 1, "started": "b:1"}, claimed=False)
        self.assertNotIsInstance(out, Answer)
        self.assertEqual((self.claimed, client.asked[:1]), ([], ["rewrite"]))

    def test_claimed_or_not_told_it_goes_on(self):
        client = self.Client()
        self.call(client, {"pid": 1, "started": "b:1"}, claimed=True)
        self.assertEqual((len(self.claimed), client.asked[:1]), (1, ["rewrite"]))
        client = self.Client()
        self.call(client, None, claimed=False)                           # no process known: not asked
        self.assertEqual((self.claimed, client.asked), ([], ["rewrite"]))


class ChattableTest(unittest.TestCase):
    def test_the_rule(self):
        from lighthouse.agents.knowledge.agents.home_reads import AgentRead, HolderRead
        from lighthouse.agents.knowledge.agents.records import Entry

        def chattable(**read):
            return view_status.chattable(Entry(read=AgentRead(channel="c", **read)))
        base = {"harness": "claude", "cwd": "/w"}
        self.assertTrue(chattable(**base))
        self.assertTrue(chattable(**base, alive=False))
        self.assertFalse(chattable(**base, alive=True))                                       # its last call's process runs
        self.assertFalse(chattable(**base, holder=HolderRead(pid=9, by=None)))
        self.assertTrue(chattable(**base, holder=HolderRead(pid=9, by=None, platform=True)))  # the platform's own
        self.assertTrue(chattable(**{**base, "harness": "codex"}))                            # codex too
        self.assertFalse(chattable(**{**base, "harness": "pi"}))
        self.assertFalse(chattable(harness="claude"))                                          # nowhere to resume it


class AdoptTest(SessionsBase):
    def gatherer_with(self, session_id, cwd, process=None):
        """Gatherer `g` with a read of `session_id` in `cwd` (by `process`), as ag writes it."""
        saved = paths.TRACE_DIR
        paths.TRACE_DIR = os.path.join(sessions.home.HOME, "groups")
        self.addCleanup(setattr, paths, "TRACE_DIR", saved)
        conn = connection.connect("g")
        conn.execute("ALTER TABLE _reads ADD COLUMN p_channel")
        conn.execute("ALTER TABLE _reads ADD COLUMN p_cwd")
        conn.execute("INSERT INTO _reads (read_at, p_channel, p_cwd, pid, pid_started) VALUES ('t', ?, ?, ?, ?)",
                     (session_id, cwd, *((process["pid"], process["started"]) if process else (None, None))))
        conn.commit()
        return conn

    def test_a_closed_session_is_resumed_where_it_worked(self):
        self.gatherer_with(SID, self.work)
        s = self.s.adopt("g", SID)
        self.assertEqual((s.cwd, s.turns, s.permission_mode), (self.work, 1, "auto"))
        self.s.send(SID, "hello")
        self.until(lambda: self.session(SID)["turns"] == 2)
        self.until(lambda: self.agent(SID).yielding)                   # kept running, giving way
        run = [x for x in self.logged() if "argv" in x][0]["argv"]
        self.assertEqual(run[run.index("--resume") + 1], SID)
        self.assertEqual(os.path.realpath([x for x in self.logged() if "argv" in x][0]["cwd"]), os.path.realpath(self.work))

    @unittest.skipUnless(TOLD, "neither Linux nor macOS")
    def test_a_session_open_elsewhere_is_not_messaged(self):
        child, other = sleeper()
        self.addCleanup(child.kill)
        self.gatherer_with(SID, self.work)
        claims.claim(SID, other, "launcher")
        self.s.adopt("g", SID)
        with self.assertRaises(sessions.SessionError) as refused:
            self.s.send(SID, "hello")
        self.assertIn(f"already open in another process: {child.pid} (", str(refused.exception))
        self.assertIn("time.sleep(30)", str(refused.exception))
        self.assertIn("Close it there, or go on in that one.", str(refused.exception))
        self.assertFalse(os.path.exists(self.log))                        # no agent started
        child.kill()
        child.wait()
        self.s.send(SID, "hello")                                         # closed there: messaged here
        self.until(lambda: self.session(SID)["turns"] == 2)

    @unittest.skipUnless(sessions.TERMINALS, "a terminal needs a Unix pseudo-terminal")
    def test_a_closed_session_is_opened_in_a_terminal_where_it_worked(self):
        self.gatherer_with(SID, self.work)
        self.s.adopt("g", SID)
        self.s.terminal(SID, 100, 30)
        self.until(lambda: b"fake terminal" in (self.s.output(SID, -1) or (b"",))[0])
        run = [x for x in self.logged() if "argv" in x][0]
        self.assertNotIn("-p", run["argv"])
        self.assertEqual(run["argv"][-2:], ["--resume", SID])                # it had calls: resumed
        self.assertEqual(os.path.realpath(run["cwd"]), os.path.realpath(self.work))
        self.assertEqual(self.session(SID)["status"], "terminal")

    @unittest.skipUnless(TOLD and sessions.TERMINALS, "neither Linux nor macOS, or no pseudo-terminal")
    def test_a_session_open_elsewhere_is_not_opened_in_a_terminal(self):
        child, other = sleeper()
        self.addCleanup(child.kill)
        self.gatherer_with(SID, self.work)
        claims.claim(SID, other, "launcher")
        self.s.adopt("g", SID)
        with self.assertRaises(sessions.SessionError):
            self.s.terminal(SID)
        self.assertFalse(os.path.exists(self.log))                        # nothing started
        child.kill()
        child.wait()
        self.s.terminal(SID)                                              # closed there: opened here
        self.until(lambda: self.session(SID)["terminal"])

    def test_what_it_refuses(self):
        with self.assertRaises(sessions.SessionError):
            self.s.adopt("g", "not-a-session")
        self.gatherer_with(SID, os.path.join(self.work, "gone"))
        with self.assertRaises(sessions.SessionError):
            self.s.adopt("g", SID)


if __name__ == "__main__":
    unittest.main()
