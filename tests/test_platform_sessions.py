"""Sessions started from the platform (lighthouse/agents/execution/runtime/sessions.py): its table, and the agent it runs
for each through ag -- here a fake ag that answers each message with a result line. No real agent runs. (The
platform's own routes and calls for them: its TypeScript tests, and the black-box ones on the harness.)"""
import base64
import io
import contextlib
import json
import os
import sqlite3
import struct
import sys
import tempfile
import textwrap
import threading
import time
import unittest
import unittest.mock
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents import db as store  # noqa: E402
from lighthouse.agents.execution.runtime import agents as agents_table  # noqa: E402
from lighthouse.agents.knowledge.agents.home_reads import HolderRead  # noqa: E402
from lighthouse.agents.model import status as status_words
from lighthouse.agents.knowledge.agents import home as view_home
from lighthouse.agents.knowledge.state import status as view_status
from lighthouse.agents.organization import scopes  # noqa: E402
from lighthouse.agents.service import guide  # noqa: E402
from lighthouse.agents.execution.runtime import actions, runner, sessions  # noqa: E402
from lighthouse.agents.execution.runtime.drivers import terminal  # noqa: E402
from lighthouse.agents.knowledge.state import step as reducer  # noqa: E402
from lighthouse.agents.model.ports import Contributions, ToolServer  # noqa: E402
from lighthouse.agents.execution import harnesses  # noqa: E402
from lighthouse.agents.execution.harnesses.base import Box  # noqa: E402
from lighthouse.core import home as platform_home  # noqa: E402
from lighthouse.testing.home import set_harnesses  # noqa: E402
from lighthouse.agents.knowledge.agents.agents import session_of  # noqa: E402

# A fake `ag`: writes its arguments, then each message it is sent, to $FAKE_AG_LOG; headless, speaks Claude Code's
# stream-json control protocol as its driver drives it (the stub's `claude_driven`: each message answered after
# $FAKE_AG_DELAY seconds, a turn stopped by an interrupt, "[ask]" asking first); exits when its stdin closes. `new G` makes G's
# config in $LIGHTHOUSE_HOME, as ag's does. In a terminal, resized, it clears its screen and says its size, as a
# full screen draws all of it again; under all it prints, its harness's message box, empty, the cursor in it (as
# harness_kit's `box` reads Claude Code's and codex's).
FAKE_AG = textwrap.dedent("""
    import json, os, sys, time
    if sys.argv[1:2] == ["home"]:                       # `ag home hold ...`: it has the session
        open(os.environ["FAKE_AG_LOG"] + ".home", "a").write(json.dumps(sys.argv[2:]) + "\\n")
        sys.exit(0)
    if sys.argv[1:2] == ["new"]:
        os.makedirs(os.path.join(os.environ["LIGHTHOUSE_HOME"], "groups", sys.argv[2]))
        open(os.path.join(os.environ["LIGHTHOUSE_HOME"], "groups", sys.argv[2] + ".toml"), "w").write('policy = "p"\\n')
        sys.exit(0)
    log = open(os.environ["FAKE_AG_LOG"], "a")
    log.write(json.dumps({"argv": sys.argv[1:], "cwd": os.getcwd(),
                          "base_url": os.environ.get("ANTHROPIC_BASE_URL"), "claudecode": os.environ.get("CLAUDECODE")}) + "\\n")
    log.flush()
    if "-p" not in sys.argv:                            # interactive, in a terminal: says its size, echoes what is typed
        import signal, tty
        tty.setraw(0)
        size = lambda: "%dx%d" % tuple(os.get_terminal_size(0))
        box = (("\\x1b[2K" + "\\u2500" * 30 + "\\r\\n\\x1b[2K\\u276f \\r\\n\\x1b[2K" + "\\u2500" * 30 + "\\x1b[1A\\x1b[3G")
               if "codex" not in sys.argv else "\\x1b[2K\\u203a \\r\\n\\x1b[2K\\r\\n\\x1b[2K  status\\x1b[2A\\x1b[3G").encode()
        signal.signal(signal.SIGWINCH, lambda *_: os.write(1, ("\\x1b[2J[resized %s]\\r\\n" % size()).encode() + box))
        os.write(1, ("fake terminal %s tty=%s term=%s alt=%s\\r\\n" % (size(), os.isatty(0), os.environ.get("TERM"),
                                                                     os.environ.get("CLAUDE_CODE_DISABLE_ALTERNATE_SCREEN"))).encode() + box)
        try:                                            # as a harness: its MCP servers asked for their tools as it
            import threading                            # starts (the stand-in's `list_tools`: the platform types a
            from lighthouse.agents.execution.harnesses.stub import stand_in   # first message once this run has them)
            threading.Thread(target=stand_in.list_tools, args=(sys.argv[1:], lambda **said: None), daemon=True).start()
        except Exception:
            pass
        asking = False
        while True:
            try:
                got = os.read(0, 1024)
            except InterruptedError:
                continue
            if not got or got == b"\\x04":
                sys.exit(0)
            log.write(json.dumps({"typed": got.decode()}) + "\\n"); log.flush()
            if got == b"\\x07":                         # the test asks the stub to show a question
                asking = True
                os.write(1, b"\\x1b[?25l\\x1b[2J\\x1b[HWhich file?\\r\\n1. a.py\\r\\n")
                continue
            if asking:
                asking = False
                os.write(1, b"\\x1b[?25h")
            os.write(1, b"[got " + got.replace(b"\\x1b", b"ESC") + b"]\\r\\n" + box)
    import importlib.util
    spec = importlib.util.spec_from_file_location("stand_in", os.environ["FAKE_AG_STAND_IN"])
    stand_in = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(stand_in)
    def said(**what):
        log.write(json.dumps(what) + "\\n"); log.flush()
    stand_in.claude_driven(sys.stdin, sys.stdout, said, float(os.environ.get("FAKE_AG_DELAY", "0")),
                           "--replay-user-messages" in sys.argv)
""")


#: The stub's stand-in, whose Claude Code protocol the fake speaks headless.
STAND_IN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lighthouse", "agents", "execution",
                        "harnesses", "stub", "stand_in.py")


def stored():
    """The agents the store keeps, each as AgentAPI's `session` says it (the wire's: `session_of`)."""
    return [session_of(x) for x in sessions.stored()]


class SessionsBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = platform_home.point_at(self.tmp.name)
        self.work = os.path.join(self.tmp.name, "work")
        os.makedirs(self.work)
        fake = os.path.join(self.tmp.name, "fake_ag.py")
        with open(fake, "w") as fh:
            fh.write(FAKE_AG)
        self.log = os.path.join(self.tmp.name, "fake.log")
        self.claude = os.path.join(self.tmp.name, "claude")       # Claude Code's own folder: its records (none, unless put)
        self.env = unittest.mock.patch.dict(os.environ, {"LIGHTHOUSE_STUB_HARNESS": f"{sys.executable} {fake}", "FAKE_AG_LOG": self.log,
                                                         "FAKE_AG_DELAY": "0", "CLAUDE_CONFIG_DIR": self.claude,
                                                         "FAKE_AG_STAND_IN": STAND_IN})
        self.env.start()
        self.holds = []                           # each `hold` the runtime asks (the context code's, in its process)

        def held(gatherer, session_id, pid, yields):
            self.holds.append(["hold", gatherer, session_id, "--pid", str(pid), "--yields" if yields else "--keeps"])
            return True                           # it has the session (where the OS cannot tell a process: always)
        self.hold = unittest.mock.patch.object(sessions, "hold", side_effect=held)
        self.hold.start()
        self.addCleanup(self.hold.stop)
        self.chat("headless")                     # a message to the agent with no screen; ChatTerminalTest: the default
        self.s = sessions.Sessions(instructions=guide.instructions)   # a coordinator agent told its role's, as wired

    def tearDown(self):
        self.s.close()
        self.env.stop()
        platform_home.point_at(self.saved)
        self.tmp.cleanup()

    catalog = ""                                  # ag's settings' catalog in config.toml (`keeps_log`), else none

    def chat(self, mode):
        """The home's `[platform] chat` (sessions.py's `chat_mode`), in its config.toml; None: no config.toml."""
        path = os.path.join(platform_home.HOME, "config.toml")
        if mode is None:
            if os.path.exists(path):
                os.remove(path)
            return
        os.makedirs(platform_home.HOME, exist_ok=True)
        with open(path, "w") as fh:
            fh.write(f'{self.catalog}[agents]\nchat = "{mode}"\n')
        set_harnesses(path)

    def keeps_log(self, group="g"):
        """`group`'s log made, in a home ag's own code writes in -- what the agent layer writes there in its process
        (lighthouse/core/log/writer.py: an actor's name, what Chat sent): ag's settings' catalog (its template) in
        config.toml beside the platform's, and the group's database, which ag's first insert sets up."""
        from lighthouse.agents.context.building import TEMPLATE
        self.catalog = TEMPLATE + "\n"
        path = os.path.join(platform_home.HOME, "config.toml")
        own = open(path).read() if os.path.exists(path) else ""
        os.makedirs(platform_home.HOME, exist_ok=True)
        with open(path, "w") as fh:
            fh.write(self.catalog + own)
        db = os.path.join(platform_home.HOME, "log.db")
        os.makedirs(os.path.dirname(db), exist_ok=True)
        open(db, "a").close()

    def stored(self, kind, group="g"):
        """The events of type `kind` in `group`'s log, oldest first: [(channel, payload)]."""
        conn = sqlite3.connect(os.path.join(platform_home.HOME, "log.db"))
        try:
            return [(ch, json.loads(p)) for ch, p in conn.execute(
                "SELECT e.p_channel, e.payload_json FROM events e JOIN event_types t ON t.event_type_id = e.event_type_id "
                "WHERE t.name = ? ORDER BY e.row_id", (kind,))]
        except sqlite3.OperationalError:              # no such table, or column: none stored
            return []
        finally:
            conn.close()

    def logged(self):
        with open(self.log) as fh:
            return [json.loads(line) for line in fh]

    def until(self, check, timeout=60.0):
        """`check()`'s answer once it is true -- waited for 60 s at most (a process started, a message delivered: 0.06 s
        here at a median, 0.24 s at most at load ~50, but a loaded machine stalls for seconds), as soon as it is --
        else failed, saying what it last answered."""
        end, got = time.time() + timeout, None
        while time.time() < end:
            got = check()
            if got:
                return got
            time.sleep(0.05)
        self.fail(f"timed out after {timeout:g} s; last: {got!r}")

    def held(self):
        """What the runtime asked of the context code, `ag home ...`'s way: each `hold`."""
        return list(self.holds)

    def session(self, sid):
        return next(session_of(x) for x in self.s.list() if x.agent.id == sid)

    def term(self, sid, started=None):
        """The session's terminal (drivers/terminal.py's), while its runner has one: `started`'s (Sessions), else this
        test's."""
        held = (started or self.s).runners.get(sid)
        return held.terminal if held is not None else None

    def ready(self, sid):
        """Until the session's terminal has its harness started (its `ready`: its message box with the keys
        READY_SECONDS on end), as a reader finds it after a moment: a message sent before then is held, typed once it
        is (runner.py's `_hold_message`), not typed or refused at once."""
        def got():
            t = self.term(sid)
            if t is None:
                return False
            t.watch_ready()                                  # (the fake's screen quiet once its box is drawn)
            return t.ready
        self.until(got)

    def agent(self, sid):
        """The session's agent run headless (drivers/headless.py's), while its runner has one."""
        held = self.s.runners.get(sid)
        return held.agent if held is not None else None


class TableTest(SessionsBase):
    def test_a_new_session_is_a_row(self):
        made = self.s.create("g", self.work, harness="claude")
        conn = sqlite3.connect(platform_home.agent_database())                                    # its own
        rows = conn.execute("SELECT session_id, group_name, harness, cwd, permission_mode, turns, status FROM sessions").fetchall()
        conn.close()
        self.assertEqual(rows, [(made.id, "g", "claude", self.work, "auto", 0, "stopped")])
        self.assertEqual(stored()[0]["session_id"], made.id)

    def test_what_it_refuses(self):
        for gatherer, cwd, mode in (("a b", self.work, "auto"), ("g", os.path.join(self.work, "none"), "auto"),
                                    ("g", self.work, "yolo")):
            with self.assertRaises(sessions.SessionError):
                self.s.create(gatherer, cwd, mode, harness="claude")
        with self.assertRaises(sessions.SessionError):
            self.s.send("no-such-session", "hi")
        sid = self.s.create("g", self.work, harness="claude").id
        with self.assertRaises(sessions.SessionError):
            self.s.send(sid, "   ")

    def test_a_platform_restarted_finds_its_sessions_stopped(self):
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.set_fields(sid, status="running")
        self.assertEqual([x.agent.status for x in sessions.Sessions().list()], ["stopped"])


class AgentTest(SessionsBase):
    def test_the_first_message_starts_the_agent_through_ag(self):
        sid = self.s.create("g", self.work, "acceptEdits", harness="claude").id
        self.s.send(sid, "hello")
        self.until(lambda: self.session(sid)["turns"] == 1)
        run, said = self.logged()
        self.assertEqual(run["argv"][:3], ["--group", "g", "claude"])
        for flag, value in (("--session-id", sid), ("--permission-mode", "acceptEdits"), ("--input-format", "stream-json"),
                            ("--output-format", "stream-json"), ("--permission-prompt-tool", "stdio")):
            self.assertEqual(run["argv"][run["argv"].index(flag) + 1], value)
        self.assertIn("--replay-user-messages", run["argv"])                  # driven: each message echoed once taken
        self.assertNotIn("--resume", run["argv"])
        self.assertEqual(os.path.realpath(run["cwd"]), os.path.realpath(self.work))
        self.assertEqual(said, {"message": "hello"})
        self.until(lambda: self.held()[-1:] == [["hold", "g", sid, "--pid", str(self.agent(sid).pid), "--yields"]])
        self.assertEqual((self.session(sid)["status"], self.session(sid)["last_error"]), ("idle", None))   # kept, giving way
        self.assertTrue(os.path.exists(sessions.log_path(sid)))

    def test_a_send_is_kept_with_its_id_before_it_is_typed_and_recorded_with_it(self):
        """Kept with its id as it is taken; recorded as sent (`chat_sent`) once its harness has it -- given its agent
        here, run headless (step 41: the runner's `_given`)."""
        sid = self.s.create("g", self.work, harness="claude").id
        rang = []
        self.s.on_change = lambda g, c: rang.append((g, c))
        real = self.s._send
        with unittest.mock.patch.object(actions, "chat_sent") as kept, \
                unittest.mock.patch.object(self.s, "_send") as typed:
            def seen(*a, **k):
                self.assertEqual([x["text"] for x in session_of(self.s.listed(sid))["sent"]], ["hello"])   # kept before
                kept.assert_not_called()                                                                  # not sent yet
                return real(*a, **k)
            typed.side_effect = seen
            self.s.send(sid, "hello", cid="page-1")
        self.assertIn(("g", sid), rang)                                     # Chat's view has it at once
        [x] = session_of(self.s.listed(sid))["sent"]
        self.assertEqual((x["cid"], x["text"]), ("page-1", "hello"))
        self.assertEqual(kept.call_args.args, ("g", sid, "hello", x["at"], "page-1"))
        self.assertEqual(self.session(sid)["sent"], [x])                    # in the home's row of it too

    def test_a_message_from_another_agent_is_recorded_with_who_it_is_from(self):
        """`sender` (lighthouse actors' messages, a watch's news): kept with the send, and recorded beside `chat_sent` as
        the runtime's `delivered` -- what Chat, `lighthouse actors` and the policies know the message by."""
        sid = self.s.create("g", self.work, harness="claude").id
        sender = {"from": "actor", "id": "a1", "name": None, "text": "hi"}
        with unittest.mock.patch.object(actions, "chat_sent"), \
                unittest.mock.patch.object(actions, "delivered") as delivered:
            self.s.send(sid, "Message from actor a1 (...):\n\nhi", cid="c-1", sender=sender)   # given its agent at once
            self.s.send(sid, "the user's own")
        [x, _] = session_of(self.s.listed(sid))["sent"]
        self.assertEqual(x["sender"], sender)
        self.assertEqual(delivered.call_args_list, [unittest.mock.call(
            "g", sid, "Message from actor a1 (...):\n\nhi", sender, x["at"], "c-1")])   # the user's: none

    def test_a_send_that_fails_is_not_kept(self):
        sid = self.s.create("g", self.work, harness="claude").id
        with unittest.mock.patch.object(self.s, "_send", side_effect=sessions.SessionError("no")), \
                unittest.mock.patch.object(actions, "chat_sent") as kept:
            with self.assertRaises(sessions.SessionError):
                self.s.send(sid, "hello")
        self.assertEqual(session_of(self.s.listed(sid))["sent"], [])
        kept.assert_not_called()

    def test_an_idle_agent_closed_from_the_page_ends_and_the_next_message_resumes_it(self):
        sid = self.s.create("g", self.work, harness="claude").id
        told = []                                    # (10.23) the application told of each close: its commands stopped
        self.s.on_closed = lambda group, agent: told.append((group, agent))
        with self.assertRaises(sessions.SessionError):                      # no process yet
            self.s.stop(sid)
        self.assertEqual(told, [])
        os.environ["FAKE_AG_DELAY"] = "0.4"
        self.s.send(sid, "one")
        self.until(lambda: self.agent(sid) and self.agent(sid).yielding)
        self.s.stop(sid)
        self.assertEqual(told, [("g", sid)])         # once its process has ended
        self.until(lambda: self.session(sid)["status"] == "stopped" and self.agent(sid) is None)
        self.assertIsNone(self.session(sid)["last_error"])
        self.s.send(sid, "two")
        self.until(lambda: self.session(sid)["turns"] == 2)
        runs = [x["argv"] for x in self.logged() if "argv" in x and x["argv"][:1] == ["--group"]]
        self.assertEqual(len(runs), 2)
        self.assertEqual(runs[1][runs[1].index("--resume") + 1], sid)

        def fails(group, agent):
            raise RuntimeError("the platform is away")
        self.s.on_closed = fails                     # what the application answers: said, the close done all the same
        with unittest.mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            self.assertEqual(self.s.stop(sid).id, sid)
        self.assertIn(f"the commands of {sid} not stopped as it closed: the platform is away", err.getvalue())

    def test_one_that_ran_listed_idle_with_no_process_is_closed_now_unless_a_process_outside_has_it(self):
        """Its process ended long since, but an app's note to it after that lists it Idle (the view): its × closes it,
        its end recorded now -- not refused for want of a process."""
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.set_fields(sid, turns=1, ended=1000.0)
        with unittest.mock.patch.object(sessions, "holder", return_value=HolderRead(pid=4242, by="call")):
            with self.assertRaisesRegex(sessions.SessionError, "another process"):
                self.s.stop(sid)
        self.assertEqual(self.session(sid)["ended"], 1000.0)
        before = time.time()
        with unittest.mock.patch.object(sessions, "holder", return_value=None):
            self.s.stop(sid)
        self.assertGreaterEqual(self.session(sid)["ended"], before)
        self.assertIsNone(self.agent(sid))                                # nothing started for it
        sid = self.s.create("g", self.work, harness="claude").id
        os.environ["FAKE_AG_DELAY"] = "5"
        self.s.send(sid, "one")
        self.s.send(sid, "two")                                             # waits: dropped with the turn
        self.until(lambda: os.path.exists(self.log) and {"message": "one"} in self.logged())   # its turn runs
        self.s.stop(sid)
        self.until(lambda: self.session(sid)["status"] == "stopped" and self.agent(sid) is None, timeout=3)
        self.assertIsNone(self.session(sid)["last_error"])
        self.assertEqual(self.session(sid)["turns"], 0)                    # no call through ag: nothing to resume
        os.environ["FAKE_AG_DELAY"] = "0"
        self.s.send(sid, "three")
        self.until(lambda: self.session(sid)["turns"] == 1)
        runs = [x["argv"] for x in self.logged() if "argv" in x and x["argv"][:1] == ["--group"]]
        self.assertEqual(runs[1][runs[1].index("--session-id") + 1], sid)

    def test_one_agent_takes_every_turn_and_a_message_waits_for_the_turn(self):
        os.environ["FAKE_AG_DELAY"] = "0.4"
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.send(sid, "one")
        self.assertEqual(session_of(self.s.send(sid, "two"))["queued"], ["two"])      # the first turn still runs
        self.until(lambda: self.session(sid)["turns"] == 2)
        got = self.logged()
        self.assertEqual(len([x for x in got if "argv" in x]), 1)            # one process
        self.assertEqual([x["message"] for x in got if "message" in x], ["one", "two"])
        self.assertEqual(self.session(sid)["queued"], [])

    def test_a_message_mid_turn_is_given_at_once_and_waits_until_its_harness_takes_it_in(self):
        """Claude Code's driver steers: a message sent as a turn runs is written to it at once (its harness takes it in
        at its next step), and listed as waiting until it has."""
        os.environ["FAKE_AG_DELAY"] = "0.6"
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.send(sid, "one")
        self.until(lambda: self.agent(sid) is not None and self.agent(sid).busy)
        self.s.send(sid, "two")
        self.until(lambda: os.path.exists(self.log)
                   and [x.get("message") for x in self.logged() if "message" in x] == ["one", "two"])
        self.until(lambda: self.session(sid)["queued"] == [] and self.session(sid)["turns"] == 2)
        self.assertEqual(self.agent(sid).queue, [])                        # given, not held for the turn's end

    def test_esc_stops_the_turn_and_the_agent_goes_on(self):
        """A key that stops a turn, with no terminal: its driver's interrupt -- the turn ended, the process running,
        the next message taken."""
        os.environ["FAKE_AG_DELAY"] = "30"
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.send(sid, "a long one")
        self.until(lambda: self.agent(sid) is not None and self.agent(sid).busy)
        pid = self.agent(sid).pid
        self.s.type(sid, "\x1b")
        self.until(lambda: self.session(sid)["turns"] == 1 and self.session(sid)["status"] == "idle")
        self.assertEqual((self.agent(sid).pid, self.agent(sid).running()), (pid, True))
        self.assertIsNotNone(self.s.listed(sid).now.stopped_at)
        self.s.send(sid, "next")                                          # the same process takes it
        self.until(lambda: [x.get("message") for x in self.logged() if "message" in x] == ["a long one", "next"])
        self.s.type(sid, "\x1b")
        self.until(lambda: self.session(sid)["turns"] == 2)
        self.assertEqual(len([x for x in self.logged() if "argv" in x]), 1)
        with self.assertRaises(sessions.SessionError):                    # no turn, no terminal: nothing to stop
            self.s.type(sid, "\x1b")

    def test_what_it_asks_is_held_until_its_turn_ends(self):
        os.environ["FAKE_AG_DELAY"] = "0"
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.send(sid, "do it [ask]")
        self.until(lambda: self.agent(sid) is not None and self.agent(sid).asks)
        [ask] = self.agent(sid).asks.values()
        self.assertEqual((ask.kind, ask.tool, ask.input), ("permission", "Bash", {"command": "echo asked"}))
        self.s.type(sid, "\x1b")                                           # stopped: what it asked goes with the turn
        self.until(lambda: self.session(sid)["turns"] == 1)
        self.assertEqual(self.agent(sid).asks, {})

    def test_what_it_asks_is_answered_through_its_driver(self):
        """A permission a headless agent asks, as Chat answers it (the view's ask: its tool call's id): its driver
        answers it -- settled at once, by the view's key (its hook's), not when the tool it allowed ends -- its turn
        goes on and ends; asked again, a choice that does not fit is refused."""
        from lighthouse.agents.model.ask import Asked, Choice
        os.environ["FAKE_AG_DELAY"] = "0"
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.send(sid, "do it [ask]")
        self.until(lambda: self.agent(sid) is not None and self.agent(sid).asks)
        [ask] = self.agent(sid).asks.values()
        self.assertTrue(ask.recorded)                                     # Claude Code's: its hook records it
        view = Asked(id="hook-key", kind="permission", harness="claude", call=ask.call)
        with self.assertRaises(ValueError):                               # AnswerError: neither allowed nor not
            self.s.answer(sid, view, Choice({"pick": 1}))
        with unittest.mock.patch.object(actions, "ask_settled") as settled:
            sent = self.s.answer(sid, view, Choice({"allow": True}))
        self.assertEqual(settled.call_args.args[1:3], (sid, "hook-key"))
        self.assertEqual(sent.call, "hook-key")
        self.until(lambda: self.session(sid)["turns"] == 1 and self.session(sid)["status"] == "idle")
        self.assertEqual(self.agent(sid).asks, {})
        with self.assertRaises(sessions.SessionError):                    # asked nothing now
            self.s.answer(sid, view, Choice({"allow": True}))

    def test_the_next_message_goes_on_the_same_process_which_stops_giving_way_first(self):
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.send(sid, "one")
        self.until(lambda: self.agent(sid).yielding)
        self.s.send(sid, "two")
        self.until(lambda: self.session(sid)["turns"] == 2)
        self.until(lambda: self.agent(sid).yielding)            # (the turn told over first, then it gives way again)
        self.assertEqual(len([x for x in self.logged() if "argv" in x]), 1)
        self.assertEqual([h[-1] for h in self.held()][:3], ["--yields", "--keeps", "--yields"])

    def test_an_agent_gone_is_started_again_resuming_the_session(self):
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.send(sid, "one")
        self.until(lambda: self.agent(sid).yielding)
        self.agent(sid).proc.terminate()                                  # taken over: stopped as it gave way
        self.until(lambda: self.session(sid)["status"] == "stopped")
        self.assertIsNone(self.session(sid)["last_error"])
        self.s.send(sid, "two")
        self.until(lambda: self.session(sid)["turns"] == 2)
        second = [x for x in self.logged() if "argv" in x][1]["argv"]
        self.assertEqual(second[second.index("--resume") + 1], sid)
        self.assertNotIn("--session-id", second)

    def test_each_change_of_a_session_is_told_for_the_page_s_live_updates(self):
        rung = []
        s = sessions.Sessions(on_change=lambda g, sid: rung.append((g, sid)))
        try:
            sid = s.create("g", self.work, harness="claude").id
            s.send(sid, "hello")
            self.until(lambda: next(x.agent.turns for x in s.list() if x.agent.id == sid) == 1)
        finally:
            s.close()
        self.assertTrue(rung and all(r == ("g", sid) for r in rung))
        self.assertGreaterEqual(len(rung), 3)                 # made, running, idle

    def test_the_agent_is_not_run_as_part_of_the_platform_s_own_session(self):
        hooked = {"ANTHROPIC_BASE_URL": "http://127.0.0.1:4113/h/making_ag/l/967000", "CLAUDECODE": "1",
                  "CLAUDE_CODE_SESSION_ID": "parent", "PATH": "/bin"}
        env = sessions.agent_env(hooked)
        self.assertNotIn("ANTHROPIC_BASE_URL", env)
        self.assertNotIn("CLAUDECODE", env)
        self.assertNotIn("CLAUDE_CODE_SESSION_ID", env)
        self.assertEqual((env["PATH"], env["LIGHTHOUSE_HOME"]), ("/bin", platform_home.HOME))   # (the stub here: no ag of its own)
        mine = sessions.agent_env({"ANTHROPIC_BASE_URL": "https://gateway.example.com"})   # the user's own: kept
        self.assertEqual(mine["ANTHROPIC_BASE_URL"], "https://gateway.example.com")
        agy = sessions.agent_env({"GOOGLE_GEMINI_BASE_URL": "http://127.0.0.1:4213/h/g/l/256000"})   # any harness's
        self.assertNotIn("GOOGLE_GEMINI_BASE_URL", agy)

    def test_nor_as_part_of_a_codex_session_it_runs_inside(self):
        inside = {"CODEX_THREAD_ID": "019a", "CODEX_TOOL_CALL_ID": "call_1", "CODEX_SANDBOX": "seatbelt",
                  "CODEX_SANDBOX_NETWORK_DISABLED": "1", "PATH": "/bin"}
        env = sessions.agent_env(inside)
        for v in ("CODEX_THREAD_ID", "CODEX_TOOL_CALL_ID", "CODEX_SANDBOX", "CODEX_SANDBOX_NETWORK_DISABLED"):
            self.assertNotIn(v, env)
        self.assertEqual(env["PATH"], "/bin")


@unittest.skipUnless(sessions.TERMINALS, "a terminal needs a Unix pseudo-terminal")
class TerminalTest(SessionsBase):
    def screen(self, sid):
        got = self.s.output(sid, -1)
        return got[0].decode("utf-8", "replace") if got else ""

    def started(self, sid, cols=120, rows=32):
        self.s.terminal(sid, cols, rows)
        self.until(lambda: "fake terminal" in self.screen(sid))
        self.ready(sid)

    def test_nothing_reaches_its_number_once_it_is_gone(self):
        """Once the terminal has ended, a late write -- a paste's Enter, typed a moment after the paste -- or a resize
        reaches nothing: its fd's number is free then, and whatever is opened next takes it (here a pipe's end, put
        there), a page's connection or a gatherer's database as likely."""
        sid = self.s.create("g", self.work, harness="claude").id
        self.started(sid)
        t = self.term(sid)
        t.hang_up()
        self.until(lambda: t.exited is not None)
        r, w = os.pipe()
        if t.fd in (r, w):                                   # the pipe took its number itself: its ends moved
            r2, w2 = os.dup(r), os.dup(w)
            os.close(r)
            os.close(w)
            r, w = r2, w2
        try:
            os.dup2(w, t.fd)                                 # its number taken again, by the pipe's write end
            t.write_quietly(b"\r")
            with self.assertRaises(sessions.SessionError):
                t.write(b"x")
            try:
                self.s.resize(sid, 80, 24)
            except sessions.SessionError:
                pass
            os.set_blocking(r, False)
            with self.assertRaises(BlockingIOError):         # nothing written to it
                os.read(r, 10)
        finally:
            for fd in (t.fd, r, w):
                os.close(fd)

    def test_a_terminal_runs_the_interactive_ui_through_ag_in_a_pseudo_terminal(self):
        sid = self.s.create("g", self.work, harness="claude").id
        self.started(sid, 100, 30)
        self.assertIn("fake terminal 100x30 tty=True term=xterm-256color alt=1", self.screen(sid))     # Claude Code's classic screen
        run = self.logged()[0]
        self.assertNotIn("-p", run["argv"])
        self.assertEqual(run["argv"][:3], ["--group", "g", "claude"])   # its class's launch: notes in its log, not its screen
        self.assertEqual(run["argv"][-2:], ["--session-id", sid])
        self.assertEqual(os.path.realpath(run["cwd"]), os.path.realpath(self.work))   # macOS: /var is /private/var
        self.assertEqual(self.session(sid)["status"], "terminal")

    def test_one_closed_before_its_first_call_is_resumed_once_its_harness_has_kept_it(self):
        """Claude Code keeps its record of a session once its first message is entered, before any call reaches ag, and
        then refuses that session's id as a new one ("Session ID ... is already in use"): a terminal closed in that
        moment, opened again, resumes it -- else it would exit at once, each time it is opened."""
        sid = self.s.create("g", self.work, harness="claude").id
        self.started(sid)
        self.s.stop(sid)
        self.started(sid)                                    # no record yet: a new session still
        self.s.stop(sid)
        record = os.path.join(self.claude, "projects", harnesses.claude.record.project_key(self.work), sid + ".jsonl")
        os.makedirs(os.path.dirname(record))
        with open(record, "w") as fh:
            fh.write(json.dumps({"type": "user", "sessionId": sid}) + "\n")
        self.assertEqual(self.session(sid)["turns"], 0)      # no turn ended, no call: resumed for its record alone
        self.started(sid)
        argvs = [x["argv"] for x in self.logged() if "argv" in x]
        self.assertEqual([a[-2:] for a in argvs], [["--session-id", sid], ["--session-id", sid], ["--resume", sid]])
        self.assertTrue(self.session(sid)["terminal"])
        self.assertEqual(self.session(sid)["pid"], self.term(sid).pid)

    def test_antigravity_opens_its_terminal_even_headless_its_message_its_first_prompt(self):
        sid = self.s.create("g", self.work, harness="antigravity").id
        self.assertIsNone(self.session(sid)["started_as"])               # agy chooses its id, kept under ours all the same
        self.s.send(sid, "hello")                                        # chat is "headless" here
        self.until(lambda: "fake terminal" in self.screen(sid))
        run = self.logged()[0]
        self.assertEqual(run["argv"][2:5], ["--channel", sid, "antigravity"])
        self.assertEqual(run["argv"][-1], "--prompt-interactive=hello")  # agy takes no prompt after `--`
        i = run["argv"].index("--add-dir")                               # its directory its workspace, trusted or not
        self.assertEqual(run["argv"][i + 1], self.session(sid)["cwd"])

    def test_a_terminal_asked_for_full_screen_runs_the_screen_its_settings_choose(self):
        sid = self.s.create("g", self.work, harness="claude").id
        self.assertFalse(self.session(sid)["fullscreen"])
        classic = harnesses.get("claude").screen_env(False)                  # the platform's own environment classic
        with unittest.mock.patch.dict(os.environ, classic):
            self.s.terminal(sid, 100, 30, fullscreen=True)
        self.until(lambda: "fake terminal" in self.screen(sid))
        self.assertIn("fake terminal 100x30 tty=True term=xterm-256color alt=None", self.screen(sid))
        self.assertTrue(self.session(sid)["fullscreen"])

    def test_what_is_typed_and_the_size_reach_it_and_what_it_prints_comes_back(self):
        sid = self.s.create("g", self.work, harness="claude").id
        self.started(sid, 100, 30)
        _, at, _, _ = self.s.output(sid, -1)
        self.s.type(sid, "\x1b")                       # Esc, as typed
        self.until(lambda: "[got ESC]" in self.screen(sid))
        out, end, reset, code = self.s.output(sid, at)
        self.assertFalse(reset)
        self.assertTrue(out.decode().startswith("[got ESC]\r\n"), out)       # then its box drawn again
        self.assertIsNone(code)
        self.s.resize(sid, 90, 20)
        self.until(lambda: "[resized 90x20]" in self.screen(sid))
        self.assertTrue(self.s.output(sid, end + 10_000)[2])      # past its end: all of it again

    def size(self, sid):
        return self.term(sid).size()

    def test_a_full_screen_whose_last_whole_drawing_is_no_longer_kept_is_drawn_again(self):
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.terminal(sid, 100, 30, fullscreen=True)
        self.until(lambda: "fake terminal" in self.screen(sid))
        self.s.redraw(sid)                                        # all it printed is kept: nothing to draw again
        time.sleep(0.3)
        self.assertNotIn("[resized", self.screen(sid))
        with unittest.mock.patch.object(terminal, "TERM_KEEP", 600):     # two redraws, each with its box, kept
            self.s.type(sid, "x" * 900)                           # echoed: its start no longer kept
            self.until(lambda: self.s.output(sid, -1)[1] > 900)
            self.s.redraw(sid)
            self.until(lambda: "[resized 100x30]" in self.screen(sid))
        out = self.screen(sid)
        self.assertLess(out.index("[resized 100x29]"), out.index("[resized 100x30]"))   # a row less, then put back
        self.assertEqual(self.size(sid), (100, 30))
        _, at, _, _ = self.s.output(sid, -1)
        self.s.redraw(sid)                                        # its clearing kept now: not again
        time.sleep(0.3)
        self.assertEqual(self.s.output(sid, -1)[1], at)

    def test_the_page_s_own_size_given_while_it_is_drawn_again_stays(self):
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.terminal(sid, 100, 30, fullscreen=True)
        self.until(lambda: "fake terminal" in self.screen(sid))
        with unittest.mock.patch.object(terminal, "TERM_KEEP", 100):
            self.s.type(sid, "x" * 200)
            self.until(lambda: self.s.output(sid, -1)[1] > 200)
            self.s.redraw(sid)
            self.s.resize(sid, 90, 20)
            self.until(lambda: not self.term(sid).redrawing)
        self.assertEqual(self.size(sid), (90, 20))

    def test_the_classic_screen_is_not_drawn_again(self):
        sid = self.s.create("g", self.work, harness="claude").id
        self.started(sid, 100, 30)
        with unittest.mock.patch.object(terminal, "TERM_KEEP", 100):
            self.s.type(sid, "x" * 200)
            self.until(lambda: self.s.output(sid, -1)[1] > 200)
            self.s.redraw(sid)
        time.sleep(0.3)
        self.assertNotIn("[resized", self.screen(sid))

    def test_a_message_from_another_view_is_pasted_into_it_then_entered(self):
        sid = self.s.create("g", self.work, harness="claude").id
        self.started(sid)
        self.s.send(sid, "two\nlines")
        self.until(lambda: "[got \r]" in self.screen(sid))
        typed = "".join(x.get("typed", "") for x in self.logged())
        self.assertEqual(typed, "\x1b[200~two\nlines\x1b[201~\r")

    def chunks(self):
        return [x["typed"] for x in self.logged() if "typed" in x]

    def test_a_stop_key_typed_as_a_message_goes_in_waits_for_its_enter(self):
        """Esc from the page (Chat's interrupt) while the platform pastes a message: typed after the message's Enter, not
        between them; and the session says when a key that stops a turn was last typed (`stopped_at`)."""
        sid = self.s.create("g", self.work, harness="claude").id
        self.started(sid)
        self.assertIsNone(self.session(sid)["stopped_at"])
        self.s.send(sid, "hello")
        self.s.type(sid, "\x1b")
        self.until(lambda: "[got ESC]" in self.screen(sid))
        self.assertEqual("".join(self.chunks()), "\x1b[200~hello\x1b[201~\r\x1b")
        self.assertIsNotNone(self.session(sid)["stopped_at"])
        self.s.type(sid, "x")
        self.assertIsNone(self.session(sid)["stopped_at"])

    def sending(self, sid, text):
        """`send` begun in a thread of its own, as a page's request is: the thread, and what came of it."""
        came = {}

        def send():
            try:
                came["sent"] = self.s.send(sid, text)
            except Exception as exc:  # noqa: BLE001 - the test reads it
                came["error"] = exc
        thread = threading.Thread(target=send, daemon=True)
        thread.start()
        return thread, came

    def test_a_stop_key_mid_send_is_answered_at_once_and_typed_after_the_message_s_enter(self):
        """Esc from the page (Chat's interrupt) while the platform's send of a message waits on the terminal's screen for
        its box (a dialog, a redraw: `at_box`, up to BOX_SETTLE): the key goes to the terminal at once -- answered in
        milliseconds, not behind the send -- and is held there, the send counted in the runner's `keys_ahead`: typed
        after the message and its Enter, the message whole, the turn marked stopped as before (`stopped_at`)."""
        sid = self.s.create("g", self.work, harness="claude").id
        self.started(sid)
        shown = time.time() + 0.4                                       # a dialog up, then the box empty
        with unittest.mock.patch.object(self.term(sid), "box",
                                        side_effect=lambda: Box.AWAY if time.time() < shown else Box.EMPTY):
            thread, came = self.sending(sid, "hello")
            self.until(lambda: self.s.runners[sid].keys_ahead())          # the send waits on the screen
            began = time.time()
            self.s.type(sid, "\x1b")
            self.assertLess(time.time() - began, 0.1)                   # answered at once,
            self.assertTrue(thread.is_alive())                          # the send still waiting
            self.assertEqual(self.chunks(), [])                         # and nothing typed before it
            thread.join(5)
            self.until(lambda: "[got ESC]" in self.screen(sid))
        self.assertIn("sent", came)
        self.assertEqual("".join(self.chunks()), "\x1b[200~hello\x1b[201~\r\x1b")   # the message whole, then Esc
        self.assertIsNotNone(self.session(sid)["stopped_at"])

    def test_a_stop_key_mid_send_refused_on_a_dialog_goes_in_after_the_refusal(self):
        """The send refused (its terminal shows a dialog: NotAtBox, after BOX_SETTLE): the Esc held for it goes in then --
        as it went in after the refused send's turn in the runner's queue before -- and nothing else does."""
        sid = self.s.create("g", self.work, harness="claude").id
        self.started(sid)
        with unittest.mock.patch.object(self.term(sid), "box", return_value=Box.AWAY):
            thread, came = self.sending(sid, "hello")
            self.until(lambda: self.s.runners[sid].keys_ahead())
            began = time.time()
            self.s.type(sid, "\x1b")
            self.assertLess(time.time() - began, 0.1)
            thread.join(5)
            self.until(lambda: "[got ESC]" in self.screen(sid))
        self.assertIsInstance(came.get("error"), sessions.SessionError)
        self.assertEqual(self.chunks(), ["\x1b"])
        self.assertFalse(self.s.runners[sid].keys_ahead())

    def test_a_stop_key_after_keys_typed_ahead_of_it_goes_in_after_them(self):
        """Keys the page typed, still with the runner (behind a send waiting on the screen), go in first: the stop key
        given to the terminal at once keeps its place after them, and after the message's Enter. (A key that is no stop
        key goes in as its command runs, which may be before the Enter the paste types a moment later: as before.)"""
        sid = self.s.create("g", self.work, harness="claude").id
        self.started(sid)
        shown = time.time() + 0.3
        with unittest.mock.patch.object(self.term(sid), "box",
                                        side_effect=lambda: Box.AWAY if time.time() < shown else Box.EMPTY):
            thread, _ = self.sending(sid, "hi")
            self.until(lambda: self.s.runners[sid].keys_ahead())
            keys = threading.Thread(target=self.s.type, args=(sid, "x"), daemon=True)
            keys.start()                                                 # queued behind the send
            self.s.type(sid, "\x1b")
            thread.join(5)
            keys.join(5)
            self.until(lambda: "[got ESC]" in self.screen(sid))
        typed = "".join(self.chunks())
        self.assertTrue(typed.startswith("\x1b[200~hi\x1b[201~"), typed)               # the message whole
        self.assertEqual(sorted(typed[len("\x1b[200~hi\x1b[201~"):-1]), ["\r", "x"])    # its Enter, the key typed
        self.assertTrue(typed.endswith("\x1b"), typed)                                 # and Esc after both

    def test_a_stop_key_after_a_message_waits_until_the_harness_has_taken_it(self):
        """Esc from the page just after a message from Chat: while its message box holds the message still (the harness
        not started on it: it would let the key go by), the key waits; once the box is empty, it goes in. Chat's view
        is told the box after it (the session as `listed` has it: `stopped_at`, `box`)."""
        sid = self.s.create("g", self.work, harness="claude").id
        self.started(sid)
        self.s.send(sid, "hello")
        boxes = iter([Box.HOLDS] * 6)
        with unittest.mock.patch.object(self.term(sid), "box", side_effect=lambda: next(boxes, Box.EMPTY)):
            self.s.type(sid, "\x1b")
            self.until(lambda: "[got ESC]" in self.screen(sid))
            self.assertEqual("".join(self.chunks()), "\x1b[200~hello\x1b[201~\r\x1b")
            self.assertEqual(next(boxes, "spent"), "spent")                 # it waited on every read of the box
            row = session_of(self.s.listed(sid))
        self.assertEqual((row["box"], row["stopped_at"] is not None), (Box.EMPTY, True))

    def test_a_stop_key_waits_for_the_box_no_longer_than_its_hold(self):
        sid = self.s.create("g", self.work, harness="claude").id
        self.started(sid)
        self.s.send(sid, "hello")
        with unittest.mock.patch.object(self.term(sid), "box", return_value=Box.HOLDS), \
                unittest.mock.patch.object(terminal, "HOLD_MAX", 0.6):
            self.s.type(sid, "\x1b")
            self.until(lambda: "[got ESC]" in self.screen(sid), timeout=3)

    def test_a_message_pasted_just_after_an_esc_is_kept_apart_from_it(self):
        """Not read with the paste's opening as one key (Alt+...)."""
        sid = self.s.create("g", self.work, harness="claude").id
        self.started(sid)
        self.s.type(sid, "\x1b")
        self.s.send(sid, "hi")
        self.until(lambda: "[got \r]" in self.screen(sid))
        self.assertEqual(self.chunks()[0], "\x1b")
        self.assertEqual("".join(self.chunks()), "\x1b\x1b[200~hi\x1b[201~\r")

    def test_a_stop_key_typed_as_an_answer_goes_in_waits_for_it(self):
        sid = self.s.create("g", self.work, harness="claude").id
        self.started(sid)
        self.term(sid).answering = True                                  # an answer's keys going in
        self.s.type(sid, "\x1b")
        time.sleep(0.3)
        self.assertEqual(self.chunks(), [])
        self.term(sid).answering = False
        self.until(lambda: "[got ESC]" in self.screen(sid))

    def test_closing_it_hangs_it_up_and_the_session_shows_stopped(self):
        sid = self.s.create("g", self.work, harness="claude").id
        self.started(sid)
        self.s.stop(sid)
        self.until(lambda: self.session(sid)["status"] == "stopped")
        self.assertFalse(self.session(sid)["terminal"])
        self.assertIsNone(self.s.output(sid, 0))
        with self.assertRaises(sessions.SessionError):
            self.s.type(sid, "x")

    def test_once_closed_it_can_be_opened_again_straight_away_in_the_other_screen(self):
        sid = self.s.create("g", self.work, harness="claude").id
        self.started(sid)
        first = self.term(sid)
        self.s.stop(sid)                                                # returns once it has gone
        self.assertIsNone(self.term(sid))
        self.assertEqual(self.session(sid)["status"], "stopped")
        self.s.terminal(sid, fullscreen=True)
        self.assertIsNot(self.term(sid), first)
        self.until(lambda: "alt=None" in self.screen(sid))
        self.assertTrue(self.session(sid)["fullscreen"])

    def test_it_ends_the_idle_agent_first_and_is_refused_mid_turn(self):
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.send(sid, "hi")
        self.until(lambda: self.session(sid)["status"] == "idle")
        self.started(sid)
        argvs = [x["argv"] for x in self.logged() if "argv" in x]
        self.assertEqual(len(argvs), 2)
        self.assertIn("-p", argvs[0])
        self.assertEqual(argvs[1][-2:], ["--resume", sid])        # it had a turn: resumed
        self.assertIsNone(self.agent(sid))
        self.s.stop(sid)
        self.until(lambda: self.session(sid)["status"] == "stopped")
        os.environ["FAKE_AG_DELAY"] = "0.6"
        self.s.send(sid, "slow")
        with self.assertRaises(sessions.SessionError):
            self.s.terminal(sid)

    def test_a_platform_restarted_finds_its_terminals_stopped(self):
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.set_fields(sid, status="terminal")
        self.assertEqual([x.agent.status for x in sessions.Sessions().list()], ["stopped"])


@unittest.skipUnless(sessions.TERMINALS, "a terminal needs a Unix pseudo-terminal")
class ChatTerminalTest(SessionsBase):
    """A message to a session with no terminal open opens one, the message its first prompt (the default,
    `[platform] chat = "terminal"`); a turn of its agent's running takes it after the turn."""

    def setUp(self):
        super().setUp()
        self.chat(None)

    def screen(self, sid):
        got = self.s.output(sid, -1)
        return got[0].decode("utf-8", "replace") if got else ""

    def argvs(self):
        return [x["argv"] for x in self.logged() if "argv" in x]

    def test_which_the_config_says(self):
        self.assertEqual(sessions.chat_mode(), "terminal")              # no config.toml
        self.chat("headless")
        self.assertEqual(sessions.chat_mode(), "headless")
        for text in ('[agents]\nchat = "tmux"\n', "[cli]\n", "[platform\n"):   # none of them, none said, not TOML
            with open(os.path.join(platform_home.HOME, "config.toml"), "w") as fh:
                fh.write(text)
            self.assertEqual(sessions.chat_mode(), "terminal", text)
        with unittest.mock.patch.object(sessions, "TERMINALS", False):  # no pseudo-terminals here
            self.assertEqual(sessions.chat_mode(), "headless")

    def test_a_stop_key_after_the_message_a_terminal_starts_with_waits_for_its_turn_s_first_call(self):
        """Esc from the page just after a message that started the terminal (its first prompt, on the command line):
        while the harness starts up, it lets the key go by -- the key waits until the turn's first call (`_began`)."""
        sid = self.s.create("g", self.work, harness="claude").id
        began = []
        with unittest.mock.patch.object(terminal.Terminal, "began", lambda t, since=None: len(began) > 0):
            self.s.send(sid, "hello")
            self.until(lambda: "fake terminal" in self.screen(sid))
            self.s.type(sid, "\x1b")
            time.sleep(0.3)
            self.assertNotIn("[got ESC]", self.screen(sid))              # held: no call yet
            began.append(True)
            self.until(lambda: "[got ESC]" in self.screen(sid))

    def test_a_terminal_is_registered_with_the_message_it_starts_with_already_on_it(self):
        """A reader that does not take the lock (`type`'s `_unsent`, for a stop key) finds a new terminal with what it was
        started with on it from the moment it is in `terms`: its message, and when that was given on its command line.
        Looked at here in the first step after it is registered (its status set)."""
        sid = self.s.create("g", self.work, harness="claude").id
        seen = []
        set_status = self.s.set_fields

        def watched(session_id, **values):
            t = self.term(session_id)
            if t is not None and values.get("status") == "terminal":
                seen.append((t.prompt, t.prompted > 0, t.typed > 0))
            return set_status(session_id, **values)
        with unittest.mock.patch.object(self.s, "set_fields", side_effect=watched):
            self.s.send(sid, "hello")
            self.until(lambda: "fake terminal" in self.screen(sid))
        self.assertEqual(seen[:1], [("hello", True, True)])

    def test_its_turn_has_begun_once_its_first_call_is_recorded(self):
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.send(sid, "hello")
        self.until(lambda: "fake terminal" in self.screen(sid))
        t = self.term(sid)
        db = os.path.join(self.tmp.name, "calls.db")
        conn = sqlite3.connect(db)
        conn.executescript("CREATE TABLE event_types (event_type_id INTEGER PRIMARY KEY, name TEXT);"
                           "CREATE TABLE events (row_id INTEGER PRIMARY KEY, event_type_id INT, payload_json TEXT, "
                           "p_channel TEXT, inserted_at TEXT); INSERT INTO event_types VALUES (1, 'model_call');")
        conn.commit()

        def called(kind, at):
            conn.execute("INSERT INTO events (event_type_id, payload_json, p_channel, inserted_at) VALUES (1, ?, ?, ?)",
                         (json.dumps({"kind": kind}), sid, datetime.fromtimestamp(at, timezone.utc).isoformat()))
            conn.commit()

        def opened(_):
            got = sqlite3.connect(db)
            got.row_factory = sqlite3.Row
            return got
        with unittest.mock.patch.object(store, "group_db", side_effect=opened):
            self.assertFalse(t.began())                           # no call yet
            called("turn", t.prompted - 5)                               # one of before it started
            called("other", t.prompted + 0.5)                            # a side call is no turn's
            self.assertFalse(t.began())
            called("turn", t.prompted + 0.9)
            self.assertTrue(t.began())
        conn.close()

    def test_a_message_opens_its_terminal_with_the_message_as_its_first_prompt(self):
        sid = self.s.create("g", self.work, harness="claude").id
        s = session_of(self.s.send(sid, "-p is not an option\nhere", 90, 25, fullscreen=True))
        self.assertEqual((s["terminal"], s["status"], s["fullscreen"]), (True, "terminal", True))
        self.until(lambda: "fake terminal" in self.screen(sid))
        self.assertIn("fake terminal 90x25 tty=True term=xterm-256color alt=None", self.screen(sid))
        [argv] = self.argvs()
        self.assertEqual(argv[:3], ["--group", "g", "claude"])
        self.assertEqual(argv[-4:], ["--session-id", sid, "--", "-p is not an option\nhere"])   # after --: the prompt
        self.assertIsNone(self.agent(sid))                             # no agent with no screen
        with open(sessions.log_path(sid)) as fh:
            self.assertNotIn("not an option", fh.read())                 # the message is not in its log
        self.s.send(sid, "next")                                         # open now: typed into it
        self.until(lambda: "[got \r]" in self.screen(sid))
        self.assertEqual("".join(x.get("typed", "") for x in self.logged()), "\x1b[200~next\x1b[201~\r")
        self.assertEqual(len(self.argvs()), 1)

    def test_its_folder_trusted_before_it_starts_unless_the_config_says_not(self):
        settings = os.path.join(self.claude, ".claude.json")             # Claude Code's own, as CLAUDE_CONFIG_DIR has it
        os.makedirs(self.claude)
        with open(settings, "w") as fh:
            json.dump({"projects": {}}, fh)
        def trusted():
            with open(settings) as fh:
                return json.load(fh)["projects"].get(os.path.realpath(self.work))
        os.makedirs(platform_home.HOME, exist_ok=True)
        with open(os.path.join(platform_home.HOME, "config.toml"), "w") as fh:
            fh.write("[agents]\ntrust_folders = false\n")
        self.assertFalse(sessions.trusts_folders())
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.terminal(sid)
        self.until(lambda: "fake terminal" in self.screen(sid))
        self.assertIsNone(trusted())                                     # it asks, as before
        self.s.stop(sid)
        self.chat(None)
        self.assertTrue(sessions.trusts_folders())                      # the default
        self.s.terminal(sid)
        self.until(lambda: len(self.argvs()) == 2)
        self.assertEqual(trusted(), {"hasTrustDialogAccepted": True})
        self.assertEqual(self.argvs()[1][:3], ["--group", "g", "claude"])   # nothing added to its command
        os.remove(settings)                                              # it could not: started all the same, and said
        self.s.stop(sid)
        self.s.terminal(sid)
        self.until(lambda: len(self.argvs()) == 3)
        with open(sessions.log_path(sid)) as fh:
            self.assertIn("its folder not trusted ahead (it has no settings file yet", fh.read())

    def test_one_closed_is_opened_again_resuming_the_session(self):
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.terminal(sid)
        self.until(lambda: "fake terminal" in self.screen(sid))
        self.s.set_fields(sid, turns=1)                                        # it had a turn
        self.s.stop(sid)
        self.s.send(sid, "again")
        self.until(lambda: len(self.argvs()) == 2)
        self.assertEqual(self.argvs()[1][-4:], ["--resume", sid, "--", "again"])
        self.assertTrue(self.session(sid)["terminal"])

    def test_an_idle_agent_is_ended_and_the_terminal_takes_the_session(self):
        self.chat("headless")
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.send(sid, "one")
        self.until(lambda: self.session(sid)["status"] == "idle")
        self.chat("terminal")
        self.s.send(sid, "two")
        argvs = self.until(lambda: len(self.argvs()) == 2 and self.argvs())
        self.assertEqual((len(argvs), "-p" in argvs[0], "-p" in argvs[1]), (2, True, False))
        self.assertEqual(argvs[1][-4:], ["--resume", sid, "--", "two"])
        self.assertIsNone(self.agent(sid))
        self.assertEqual(self.session(sid)["status"], "terminal")       # the agent's end did not overwrite it
        self.assertEqual([x["message"] for x in self.logged() if "message" in x], ["one"])

    def test_a_turn_running_takes_the_message_after_it(self):
        self.chat("headless")
        os.environ["FAKE_AG_DELAY"] = "0.5"
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.send(sid, "one")
        self.chat("terminal")
        self.assertEqual(session_of(self.s.send(sid, "two"))["queued"], ["two"])    # waits for the turn, in the agent
        self.until(lambda: self.session(sid)["turns"] == 2)
        self.assertEqual([x["message"] for x in self.logged() if "message" in x], ["one", "two"])
        self.assertFalse(self.session(sid)["terminal"])


class FakeContributions:
    """What an application gives each agent at launch, as the platform's tool gateway gives its apps' tools
    (lighthouse/agents/model/ports.py; tool_gateway.py's PROVIDER): `given`, to every session -- each launch asking
    for it with the session's row (`asked`) -- and a tool server's listing of its tools, when the test lists them
    (`list_tools`), whichever session it is for."""

    def __init__(self, given):
        self.given, self.asked, self.lists = given, [], {}

    def launch(self, session):
        self.asked.append(dict(session))
        return self.given

    def listed(self, session, server):
        return self.lists.get(server.url)

    def list_tools(self, url):
        self.lists[url] = time.time()


@unittest.skipUnless(sessions.TERMINALS, "a terminal needs a Unix pseudo-terminal")
class ChatToolsTest(SessionsBase):
    """A session the application gives a tool server its harness takes as an MCP server (the apps' tool gateway:
    sessions.py's `taken_tools`) starts its terminal without its first message on the command line, and has the
    message typed in once that server has listed its tools (sessions.py's `_first_message`, asking its contributions'
    `listed`): its harness starts the turn without waiting for them, and that turn would run without the tools."""

    AT = "http://127.0.0.1:9/mcp/0123456789abcdef"

    def setUp(self):
        super().setUp()
        self.chat(None)
        self.given = FakeContributions(Contributions(tools=[ToolServer("fake-tools", self.AT)]))
        self.s.contributions = self.given

    def typed(self):
        return "".join(x.get("typed", "") for x in self.logged()) if os.path.exists(self.log) else ""

    def argvs(self):
        return [x["argv"] for x in self.logged() if "argv" in x] if os.path.exists(self.log) else []

    def noted(self, sid, words):
        """Whether the session's terminal log has the platform's note `words` (written once the message is typed)."""
        def got():
            with open(sessions.log_path(sid)) as fh:
                return words in fh.read()
        return self.until(got)

    def list_tools(self):
        self.given.list_tools(self.AT)

    def test_the_first_message_waits_for_its_tools_to_be_listed(self):
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.send(sid, "hi", 90, 25)
        [argv] = self.until(self.argvs)
        self.assertEqual(argv[-2:], ["--session-id", sid])               # not on its command line
        self.assertEqual(json.loads(argv[argv.index("--mcp-config") + 1])["mcpServers"]["fake-tools"]["url"], self.AT)
        self.assertEqual([row["session_id"] for row in self.given.asked], [sid])
        time.sleep(0.6)
        self.assertEqual(self.typed(), "")                               # its box is there, its tools not yet
        self.list_tools()
        self.until(lambda: self.typed() == "\x1b[200~hi\x1b[201~\r")
        self.noted(sid, "its tools listed")

    def test_a_list_from_before_its_start_does_not_count(self):
        self.list_tools()                                                # an earlier run's
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.send(sid, "hi", 90, 25)
        time.sleep(0.6)
        self.assertEqual(self.typed(), "")
        self.list_tools()
        self.until(lambda: self.typed() == "\x1b[200~hi\x1b[201~\r")

    def short(self, wait=0.3, give_up=1.2):
        """The waits made short: its log says what it waits for after `wait`, it is told not sent after `give_up`."""
        stack = contextlib.ExitStack()
        stack.enter_context(unittest.mock.patch.object(runner, "TOOLS_WAIT", wait))
        stack.enter_context(unittest.mock.patch.object(runner, "TOOLS_GIVE_UP", give_up))
        self.addCleanup(stack.close)

    def unsent(self, sid):
        return [(u.text, u.cid, u.why) for u in self.s.listed(sid).now.unsent]

    def test_without_its_tools_it_is_never_typed_and_is_told_not_sent_with_what_is_behind_it(self):
        self.short()
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.send(sid, "hi", 90, 25)
        self.until(self.argvs)
        self.s.send(sid, "second")                                       # held behind it: not typed past it
        self.noted(sid, f"its first message waits for its tools to be listed ({self.AT})")
        self.assertEqual((self.typed(), self.unsent(sid)), ("", []))     # waiting, said in its log; still its to give
        self.assertEqual(self.s.listed(sid).now.holding, 2)
        self.until(lambda: len(self.unsent(sid)) == 2)
        got = self.unsent(sid)
        self.assertEqual([u[0] for u in got], ["hi", "second"])          # each its own send, in the order sent
        self.assertEqual(len({u[1] for u in got}), 2)
        for _text, cid, why in got:
            self.assertTrue(cid)
            self.assertIn("not sent: its tools (fake-tools) were not listed after", why)
            self.assertIn("fake-tools", why)
            self.assertIn("one sent again waits for them too", why)
        self.noted(sid, "2 messages not sent")
        self.assertEqual((self.typed(), self.s.listed(sid).now.holding), ("", 0))
        time.sleep(0.5)
        self.assertEqual(self.typed(), "")                               # nothing typed after either

    def test_one_sent_again_without_them_waits_again_and_is_not_typed(self):
        self.short()
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.send(sid, "hi", 90, 25)
        self.until(lambda: len(self.unsent(sid)) == 1)
        self.s.send(sid, "hi again")                                     # (the user's next message: the first unsaid)
        time.sleep(0.6)
        self.assertEqual(self.typed(), "")                               # held behind the same wait: no way round it
        self.until(lambda: [u[0] for u in self.unsent(sid)] == ["hi again"])
        self.assertEqual(self.typed(), "")

    def test_a_list_that_comes_late_types_nothing_given_up_and_lets_the_next_one_in(self):
        self.short()
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.send(sid, "hi", 90, 25)
        self.s.send(sid, "second")
        self.until(lambda: len(self.unsent(sid)) == 2)
        self.list_tools()                                                # its tools, at last
        time.sleep(0.8)
        self.assertEqual(self.typed(), "")                               # what was told not sent is not typed after all
        self.s.send(sid, "third")
        self.until(lambda: self.typed() == "\x1b[200~third\x1b[201~\r")
        time.sleep(0.4)
        self.assertEqual(self.typed(), "\x1b[200~third\x1b[201~\r")       # once, and nothing else

    def test_a_list_that_comes_within_the_wait_types_each_once_in_order(self):
        self.short(wait=0.2, give_up=5.0)
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.send(sid, "hi", 90, 25)
        self.until(self.argvs)
        self.s.send(sid, "second")
        self.noted(sid, "its first message waits for its tools to be listed")
        self.assertEqual(self.typed(), "")
        self.list_tools()
        both = "\x1b[200~hi\x1b[201~\r\x1b[200~second\x1b[201~\r"
        self.until(lambda: self.typed() == both)
        time.sleep(0.5)
        self.assertEqual((self.typed(), self.unsent(sid)), (both, []))

    def test_every_server_it_was_given_must_have_listed(self):
        other = "http://127.0.0.1:9/mcp/fedcba9876543210"
        self.given.given = Contributions(tools=[ToolServer("fake-tools", self.AT), ToolServer("more-tools", other)])
        self.short()
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.send(sid, "hi", 90, 25)
        self.until(self.argvs)
        self.list_tools()                                                # one of the two
        self.noted(sid, f"its first message waits for its tools to be listed ({other})")
        self.until(lambda: len(self.unsent(sid)) == 1)
        why = self.unsent(sid)[0][2]
        self.assertIn("more-tools", why)
        self.assertNotIn("fake-tools", why)                              # the one that listed is not blamed
        self.assertEqual(self.typed(), "")

    def test_taken_back_or_closed_while_it_waits_it_is_not_typed_when_the_list_comes(self):
        self.short(wait=0.2, give_up=5.0)
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.send(sid, "hi", 90, 25)
        self.until(self.argvs)
        self.s.send(sid, "second")
        self.noted(sid, "its first message waits")
        self.s.type(sid, "\x1b")                                         # Esc from the page: both taken back
        self.until(lambda: len(self.unsent(sid)) == 2)
        self.assertTrue(all("a key that stops a turn" in u[2] for u in self.unsent(sid)))
        self.list_tools()
        time.sleep(0.8)
        self.assertNotIn("hi", self.typed())                             # the list coming types neither
        self.assertNotIn("second", self.typed())

    def test_a_run_given_no_server_and_one_started_without_its_server_do_not_wait(self):
        from lighthouse.agents.execution.runtime import run_tokens
        self.short(wait=5.0, give_up=30.0)
        self.given.given = Contributions(tools=[])                       # nothing to list: on its command line, as ever
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.send(sid, "hi", 90, 25)
        [argv] = self.until(self.argvs)
        self.assertIn("hi", argv)
        self.given.given = Contributions(tools=[ToolServer("fake-tools", self.AT)])
        with unittest.mock.patch.object(run_tokens, "mint_for_runner", return_value=run_tokens.LOCAL_ONLY + "x"):
            other = self.s.create("g", self.work, harness="claude").id
            self.s.send(other, "offline hello", 90, 25)
            self.until(lambda: "offline hello" in self.typed())          # typed at its box, no list waited for
        self.noted(other, "started without Lighthouse's tools")
        self.assertEqual(self.unsent(other), [])

    def at_box_after(self, away):
        """The terminal driver's `at_box`, with a dialog over the box (NotAtBox) while `away[0]`."""
        real = terminal.Terminal.at_box

        def at_box(this, s):
            if away[0]:
                raise sessions.NotAtBox("a dialog", Box.AWAY)
            return real(this, s)
        return unittest.mock.patch.object(terminal.Terminal, "at_box", at_box)

    def test_it_waits_for_the_box_while_a_dialog_has_the_keys(self):
        """The box looked for as for any message (`_at_box`): not typed while it is away (a trust prompt)."""
        away = [True]
        with self.at_box_after(away):
            sid = self.s.create("g", self.work, harness="claude").id
            self.s.send(sid, "hi", 90, 25)
            self.list_tools()
            time.sleep(0.8)
            self.assertEqual(self.typed(), "")
            away[0] = False
            self.until(lambda: self.typed() == "\x1b[200~hi\x1b[201~\r")

    def test_its_wait_for_the_tools_counts_from_its_box(self):
        """Claude Code connects its MCP servers only once its folder is trusted: a trust prompt answered after
        TOOLS_WAIT still has the message wait for the tools listed after it."""
        away = [True]
        with self.at_box_after(away), unittest.mock.patch.object(runner, "TOOLS_WAIT", 0.5):
            sid = self.s.create("g", self.work, harness="claude").id
            self.s.send(sid, "hi", 90, 25)
            time.sleep(0.8)                                              # the dialog outlasts TOOLS_WAIT
            away[0] = False
            time.sleep(0.25)
            self.assertEqual(self.typed(), "")                           # its box is there, its tools not yet
            self.list_tools()
            self.until(lambda: self.typed() == "\x1b[200~hi\x1b[201~\r")
        self.noted(sid, "its tools listed")

    def test_a_session_given_no_tools_starts_with_the_message_on_its_command_line(self):
        self.given.given = Contributions()
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.send(sid, "hi", 90, 25)
        [argv] = self.until(self.argvs)
        self.assertEqual(argv[-2:], ["--", "hi"])

    def test_a_harness_that_takes_no_mcp_server_is_not_waited_for(self):
        """A tool server its harness does not take as an MCP server (`taken_tools`: none): nothing to wait for, the
        message on its command line."""
        with unittest.mock.patch.object(type(sessions.harnesses.get("claude")), "mcp_args", lambda h, name, url: None):
            sid = self.s.create("g", self.work, harness="claude").id
            self.s.send(sid, "hi", 90, 25)
            [argv] = self.until(self.argvs)
        self.assertEqual(argv[-2:], ["--", "hi"])
        self.assertNotIn("--mcp-config", argv)



@unittest.skipUnless(sessions.TERMINALS, "a terminal needs a Unix pseudo-terminal")
class ChatBoxTest(SessionsBase):
    """A message for an open terminal is typed only into its harness's message box, empty (sessions.py's `_at_box`):
    refused, and nothing typed, while something else has the keys -- a dialog, a question -- or something typed in the
    box is not sent. The fake draws its harness's box, empty; what the screen shows instead is fed to it, as printed."""

    def setUp(self):
        super().setUp()
        self.chat(None)

    def opened(self, harness="claude"):
        sid = self.s.create("g", self.work, harness=harness).id
        self.s.terminal(sid, 100, 30)
        self.until(lambda: self.term(sid).box() == Box.EMPTY)
        self.ready(sid)
        return sid

    def shows(self, sid, data):
        t = self.term(sid)
        with t.screen_lock:
            t.screen.feed(data)

    def typed(self):
        return "".join(x.get("typed", "") for x in self.logged())

    def test_not_into_a_dialog_where_its_enter_would_pick(self):
        for harness in ("claude", "codex"):
            sid = self.opened(harness)
            self.shows(sid, b"\x1b[?25l")                 # a dialog has the keys: the cursor hidden, as both hide it
            with self.assertRaises(sessions.NotAtBox) as got:     # another's message (an agent's, a watch's): refused
                self.s.send(sid, f"news {harness}", sender={"kind": "actor", "id": "a2"})
            self.assertEqual(got.exception.box, Box.AWAY)
            self.assertIn("dialog", str(got.exception))
            self.s.send(sid, f"hello {harness}")          # the user's own, no rule reading what has the keys: held (and
            self.assertEqual(self.term(sid).held, [f"hello {harness}"])   # a panel made for it: test_terminal_panels.py)
            time.sleep(0.3)
            self.assertNotIn(f"hello {harness}", self.typed())
            self.assertNotIn(f"news {harness}", self.typed())
            self.shows(sid, b"\x1b[?25h")                 # closed: the box has the keys again
            self.until(lambda: f"\x1b[200~hello {harness}\x1b[201~\r" in self.typed())

    def test_not_onto_what_is_typed_there_and_not_sent(self):
        sid = self.opened()
        self.shows(sid, b"half a thought")                # in its box, after its prompt
        with self.assertRaises(sessions.NotAtBox) as got:
            self.s.send(sid, "hello")
        self.assertEqual(got.exception.box, Box.HOLDS)
        self.assertIn("unsent text", str(got.exception))
        self.assertNotIn("hello", self.typed())

    def test_a_message_claude_code_put_back_is_cleared_first(self):
        sid = self.opened()
        self.shows(sid, b"the message taken back")
        with unittest.mock.patch.object(sessions, "took_back", return_value=True):
            self.s.send(sid, "hello")
        self.until(lambda: "hello" in self.typed())
        self.assertLess(self.typed().index("\x03"), self.typed().index("hello"))    # Ctrl+C, then the message

    def test_a_screen_caught_mid_draw_is_given_time_to_settle(self):
        sid = self.opened()
        self.shows(sid, b"\x1b[?25l")                     # hidden while it draws, then shown again
        threading.Timer(0.15, self.shows, (sid, b"\x1b[?25h")).start()
        self.s.send(sid, "hello")
        self.until(lambda: "\x1b[200~hello\x1b[201~" in self.typed())

    def test_a_rename_waits_for_the_box(self):
        sid = self.opened()
        self.assertTrue(self.s.rename(sid, "/rename named"))
        self.shows(sid, b"\x1b[?25l")
        self.assertEqual(self.s.rename_due([sid]), [])    # held, for the next time it is idle
        self.shows(sid, b"\x1b[?25h")
        self.assertEqual(self.s.rename_due([sid]), [sid])
        self.until(lambda: "/rename named" in self.typed())

class KeptTest(SessionsBase):
    """What the platform's own end takes is kept -- shown Idle after a restart -- and what is closed is not."""

    def test_the_platform_s_end_keeps_its_idle_agent_and_its_terminal(self):
        chat = self.s.create("g", self.work, harness="claude").id
        self.s.send(chat, "hi")
        self.until(lambda: self.session(chat)["status"] == "idle")
        term = self.s.create("g", self.work, harness="claude").id
        self.s.terminal(term)
        self.until(lambda: self.s.output(term, -1) and b"fake terminal" in self.s.output(term, -1)[0])
        before = time.time()
        self.s.close()
        again = sessions.Sessions()
        for sid in (chat, term):
            row = next(session_of(x) for x in again.list() if x.agent.id == sid)
            self.assertEqual(row["status"], "stopped")
            self.assertGreaterEqual(row["kept"], before)

    def test_closed_from_the_list_or_exited_by_itself_it_is_not_kept(self):
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.send(sid, "hi")
        self.until(lambda: self.session(sid)["status"] == "idle")
        self.s.stop(sid)
        self.until(lambda: self.session(sid)["status"] == "stopped")
        self.s.close()
        self.assertEqual(self.session(sid)["kept"], 0)

    def test_a_platform_gone_without_closing_keeps_what_it_last_had_running(self):
        live, closed = (self.s.create("g", self.work, harness="claude").id for _ in range(2))
        self.s.set_fields(live, status="terminal")
        rows = {x.agent.id: session_of(x) for x in sessions.Sessions().list()}
        self.assertGreater(rows[live]["kept"], 0)
        self.assertEqual(rows[closed]["kept"], 0)

    def test_a_kept_session_is_closed_from_the_list_or_cleared_by_opening_it(self):
        a, b = (self.s.create("g", self.work, harness="claude").id for _ in range(2))
        for sid in (a, b):
            self.s.set_fields(sid, kept=time.time())
        self.s.stop(a)                                       # no process: closed at once
        self.assertEqual(self.session(a)["kept"], 0)
        self.s.send(b, "hi")
        self.assertEqual(self.session(b)["kept"], 0)

    def test_a_table_from_before_kept_gets_it(self):
        self.s.close()
        os.remove(store.path())
        os.makedirs(os.path.dirname(store.path()), exist_ok=True)   # its own folder of the home
        conn = sqlite3.connect(store.path())
        conn.execute(agents_table.SCHEMA[:agents_table.SCHEMA.index(",\n    kept")] + "\n)")     # the columns before `kept`
        conn.execute("INSERT INTO sessions VALUES ('x', 'g', 'claude', '/', 'auto', 'now', 1, 'idle', NULL)")
        conn.commit()
        conn.close()
        self.assertEqual(stored()[0]["kept"], 0)       # read as it is: none kept
        self.s = sessions.Sessions()
        self.assertGreater(stored()[0]["kept"], 0)     # it was idle, with a process: kept

    def test_a_kept_session_whose_process_is_gone_shows_idle_until_used_again(self):
        def shown(last, kept):
            return listed(last, True, {"kept": kept}, alive=False)[0]        # its process, as the gatherer tells: gone
        self.assertEqual(shown(100.0, 200.0), status_words.IDLE)
        self.assertEqual(shown(300.0, 200.0), status_words.CLOSED)     # used since, elsewhere, and closed there
        self.assertEqual(shown(100.0, 0), status_words.CLOSED)


class RestTest(SessionsBase):
    """An actor put away (the platform's `Rest` asks it of one saved for later whose process is left unused): its
    process ended as the platform's own end ends it -- kept, shown Idle -- and resumed by its next message."""

    def idle_agent(self):
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.send(sid, "hi")
        self.until(lambda: self.session(sid)["status"] == "idle")
        return sid

    def open_terminal(self):
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.terminal(sid)
        self.until(lambda: self.s.output(sid, -1) and b"fake terminal" in self.s.output(sid, -1)[0])
        return sid

    def starts(self):
        return [x["argv"] for x in self.logged() if "argv" in x]

    def test_an_idle_agent_or_terminal_put_away_is_kept_and_resumed_by_its_next_message(self):
        chat = self.idle_agent()
        self.assertTrue(self.s.put_away(chat, time.time() + 1))
        self.until(lambda: self.session(chat)["status"] == "stopped")
        row = self.session(chat)
        self.assertGreater(row["kept"], 0)
        self.assertIsNone(row["pid"])
        self.s.send(chat, "again")
        self.until(lambda: self.session(chat)["status"] == "idle" and self.session(chat)["turns"] == 2)
        self.assertEqual(len(self.starts()), 2)
        self.assertIn("--resume", self.starts()[-1])
        self.assertEqual(self.session(chat)["kept"], 0)          # opened again: no longer kept
        term = self.open_terminal()
        self.assertTrue(self.s.put_away(term, time.time() + 1))
        row = self.session(term)                                 # its end recorded before it returns
        self.assertEqual((row["status"], row["terminal"], row["pid"]), ("stopped", False, None))
        self.assertGreater(row["kept"], 0)
        with open(sessions.log_path(term)) as fh:
            self.assertIn("put away", fh.read())

    def test_what_was_used_since_or_is_working_is_not_put_away(self):
        chat = self.idle_agent()
        self.assertFalse(self.s.put_away(chat, time.time() - 60))   # started since
        term = self.open_terminal()
        before = time.time()
        self.s.type(term, "x")
        self.assertFalse(self.s.put_away(term, before))              # typed into since
        self.assertTrue(self.session(term)["terminal"])
        self.assertFalse(self.s.put_away("nothing-here", time.time()))
        os.environ["FAKE_AG_DELAY"] = "5"
        busy = self.s.create("g", self.work, harness="claude").id
        self.s.send(busy, "hi")
        self.until(lambda: self.session(busy)["status"] == "running")
        self.assertFalse(self.s.put_away(busy, time.time() + 1))     # mid-turn
        self.s.stop(busy)

    def test_a_terminal_showing_something_asked_is_not_put_away(self):
        """A dialog, a menu or a panel its terminal shows as it is put away (the driver's `asks`, read under the
        runner's lock): refused, its terminal left running -- one come up after the platform read the agent's record
        idle and nothing shown -- and put away once it is gone."""
        term = self.open_terminal()
        dialog = {"title": "Question", "question": "Which one?", "options": ["A", "B"], "since": time.time()}
        with unittest.mock.patch.object(self.term(term), "asks", return_value=dialog):
            self.assertFalse(self.s.put_away(term, time.time() + 1))
        row = self.session(term)
        self.assertTrue(row["terminal"])
        self.assertEqual(row["kept"], 0)
        self.assertTrue(self.s.put_away(term, time.time() + 1))
        self.assertGreater(self.session(term)["kept"], 0)

    def test_a_message_sent_as_it_is_put_away_goes_to_the_next_process(self):
        chat = self.idle_agent()
        self.assertTrue(self.s.put_away(chat, time.time() + 1))
        self.s.send(chat, "again")
        self.until(lambda: self.session(chat)["turns"] == 2 and self.session(chat)["status"] == "idle")
        self.assertIn({"message": "again"}, self.logged())
        self.assertEqual(self.session(chat)["kept"], 0)
        term = self.open_terminal()
        t = self.term(term)
        with self.s.runners[term].lock:                      # put away, its end not yet recorded
            t.kept = True
            t.hang_up()
        self.s.send(term, "after")
        self.until(lambda: {"message": "after"} in self.logged())   # not pasted into the terminal going away

def listed(last, over, row, said_at=None, alive=None, since=None, now=1000.0):
    """The agent `c` as the home lists it (status.py's `with_state`, from the reducer's state): its turn `over` or at
    work since `last` (a message stored then, and its answer or its call), a message stored at `said_at` since, its
    process as the gatherer can tell (`alive`, `since`), and the platform's row of its session (`row`)."""
    from test_state_step import event
    from session_rows import listed as listed_of
    events = [event("user_message", 1, last, "c", text="go"),
              event("agent_message" if over else "model_call", 2, last, "c",
                    None if over else {"kind": "turn", "harness": "claude"})]
    if said_at is not None:
        events.append(event("user_message", 3, said_at, "c", text="and then"))
    from lighthouse.agents.knowledge.agents.home_reads import AgentRead
    from lighthouse.agents.knowledge.agents.records import Entry
    a = Entry(read=AgentRead(channel="c", harness="claude", alive=alive, since=since),
              session={"session_id": "c", "gatherer": "g", "cwd": "/", "harness": "claude", "pid": None,
                       "created_at": "2026-10-24T00:00:00+00:00", "status": "stopped", "kept": 0, **row})
    view_status.with_state(a, reducer.step_all(None, events), now, lambda: None, listed_of(a.session))
    return a.status, a.running, a.turn_over


class EndedTest(SessionsBase):
    """Where ag cannot tell whether a process runs (no /proc: macOS), what the platform saw end shows Closed."""

    def test_closed_from_the_list_or_its_terminal_hung_up_it_has_ended(self):
        chat = self.s.create("g", self.work, harness="claude").id
        self.s.send(chat, "hi")
        self.until(lambda: self.session(chat)["status"] == "idle")
        self.assertEqual(self.session(chat)["ended"], 0)        # running: not ended
        before = time.time()
        self.s.stop(chat)
        self.until(lambda: self.session(chat)["ended"] >= before)
        term = self.s.create("g", self.work, harness="claude").id
        self.s.terminal(term)
        self.s.stop(term)                                    # its end recorded before this returns
        self.assertGreaterEqual(self.session(term)["ended"], before)

    def test_a_kept_session_closed_from_the_list_ended_when_it_was_kept(self):
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.set_fields(sid, kept=123.0)
        self.s.stop(sid)
        self.assertEqual((self.session(sid)["kept"], self.session(sid)["ended"]), (0, 123.0))

    def test_shown_closed_until_used_again_where_its_process_cannot_be_told(self):
        def shown(last, ended, over=True, alive=None, **session):
            return listed(last, over, dict(session, ended=ended), alive=alive)[:2]
        self.assertEqual(shown(100.0, 200.0), (status_words.CLOSED, False))
        self.assertEqual(shown(100.0, 200.0, over=False), (status_words.CLOSED, False))   # cut off mid-turn
        self.assertEqual(shown(300.0, 200.0), (status_words.IDLE, False))   # used since, elsewhere: as the gatherer says
        self.assertEqual(shown(100.0, 0), (status_words.IDLE, False))       # never had a process here
        self.assertEqual(shown(100.0, 200.0, alive=True), (status_words.IDLE, False))   # the gatherer can tell: it runs
        self.assertEqual(shown(100.0, 200.0, kept=150.0), (status_words.IDLE, False))   # the platform's own end: kept
        self.assertEqual(shown(100.0, 200.0, pid=42), (status_words.IDLE, False))       # open here again

    def test_a_turn_cut_off_as_its_process_ended_is_over_once_its_terminal_runs_again(self):
        """A turn whose end ag never got -- its hook server stopped mid-turn, then the platform restarted, closing the
        terminal and opening it again -- is over, not running until it goes stale: the new process has had nothing."""
        def shown(last, ended, said_at=None, alive=None, since=None, **session):
            row = {"pid": 42, "status": "terminal", "terminal": True, "ended": ended, **session}
            return listed(last, False, row, said_at, alive, since)
        self.assertEqual(shown(100.0, 200.0), (status_words.IDLE, False, True))        # cut off: over
        self.assertEqual(shown(300.0, 200.0), (status_words.RUNNING, True, False))     # a call since, in the new process
        self.assertEqual(shown(100.0, 200.0, said_at=250.0), (status_words.RUNNING, True, False))   # a message since, its
        #                                                                         read not recorded yet
        self.assertEqual(shown(100.0, 0), (status_words.RUNNING, True, False))         # never ended here: as the gatherer says
        self.assertEqual(shown(100.0, 200.0, pid=None), (status_words.CLOSED, False, False))   # not open again: closed
        self.assertEqual(shown(100.0, 200.0, alive=True, since=50.0), (status_words.RUNNING, True, False))  # open elsewhere
        #                                                                         since before that end: it may go on
        self.assertEqual(shown(100.0, 200.0, alive=True, since=210.0), (status_words.IDLE, False, True))   # its new process
        self.assertEqual(shown(100.0, 200.0, status="running"), (status_words.RUNNING, True, False))       # the platform's
        #                                                                         own agent at work

    def test_a_table_from_before_ended_gets_it_set_for_what_had_run_and_stopped(self):
        self.s.close()
        os.remove(store.path())
        os.makedirs(os.path.dirname(store.path()), exist_ok=True)   # its own folder of the home
        conn = sqlite3.connect(store.path())
        conn.execute(agents_table.SCHEMA[:agents_table.SCHEMA.index(",\n    ended")] + "\n)")    # the columns before `ended`
        conn.executemany("INSERT INTO sessions VALUES (?, 'g', 'claude', '/', 'auto', 'now', ?, ?, NULL, ?, NULL, NULL)",
                         [("ran", 1, "stopped", 0), ("never", 0, "stopped", 0), ("kept", 1, "stopped", 5.0),
                          ("open", 1, "terminal", 0)])
        conn.commit()
        conn.close()
        self.assertEqual({r["session_id"]: r["ended"] for r in stored()},
                         {"ran": 0, "never": 0, "kept": 0, "open": 0})   # read as it is: none
        before = time.time()
        self.s = sessions.Sessions()
        ended = {r["session_id"]: r["ended"] for r in stored()}
        self.assertGreaterEqual(ended.pop("ran"), before)
        self.assertEqual(ended, {"never": 0, "kept": 0, "open": 0})


class DiscardTest(SessionsBase):
    """A session that never started, discarded: nothing of it kept -- the agent layer's rows. (The application's, which
    it is told of: the platform's tests.)"""

    def test_no_table_of_the_others_yet_is_nothing_to_forget(self):
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.discard(sid)
        self.assertEqual(self.s.list(), [])

    def test_a_terminal_opened_and_closed_with_nothing_said_is_still_never_started(self):
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.terminal(sid)
        with self.assertRaises(sessions.SessionError):                      # open: close it first
            self.s.discard(sid)
        self.s.stop(sid)
        self.s.discard(sid)
        self.assertEqual(self.s.list(), [])

    def test_running_or_once_it_has_had_a_turn_it_is_kept(self):
        sid = self.s.create("g", self.work, harness="claude").id
        os.environ["FAKE_AG_DELAY"] = "5"
        self.s.send(sid, "one")
        with self.assertRaises(sessions.SessionError):                      # its turn runs
            self.s.discard(sid)
        os.environ["FAKE_AG_DELAY"] = "0"
        done = self.s.create("g", self.work, harness="claude").id
        self.s.send(done, "hi")
        self.until(lambda: self.session(done)["turns"] == 1)
        self.s.stop(done)
        self.until(lambda: self.session(done)["status"] == "stopped")
        with self.assertRaises(sessions.SessionError):                      # it has had a turn
            self.s.discard(done)
        self.assertEqual(sorted(x.agent.id for x in self.s.list()), sorted([sid, done]))


class HomeTest(SessionsBase):
    def test_a_session_with_no_calls_yet_is_listed_in_its_new_gatherer(self):
        made = self.s.create("brand_new", self.work, harness="claude")
        h = view_home.home(self.s.list())
        g = next(x for x in h["gatherers"] if x["name"] == "brand_new")
        a, = g["agents"]
        self.assertEqual((a["channel"], a["harness"], a["cwd"]), (made.id, "claude", self.work))
        self.assertEqual(a["session"]["status"], "stopped")
        self.assertEqual(view_home.home(sessions.stored())["gatherers"][0]["agents"][0]["channel"], made.id)   # its table, read


class GathererTest(SessionsBase):
    """A new group made by the context code, in the platform's process (what `ag new` does), with the home's catalog's
    default policy and pollers."""

    def setUp(self):
        super().setUp()
        from lighthouse.agents.context.building import TEMPLATE
        self.catalog = TEMPLATE + "\n"                     # ag's settings' catalog, as config.toml always has it
        self.chat("headless")

    def test_a_new_gatherer_is_made_by_ag_and_listed_with_no_actors(self):
        self.assertEqual(sessions.new_group("fresh"), {"name": "fresh"})
        g = next(x for x in view_home.home([])["gatherers"] if x["name"] == "fresh")
        self.assertEqual((g["policy"], g["agents"]), ("proactive_context_manager", []))
        with open(platform_home.group_file("fresh")) as fh:
            self.assertIn('context_sources = []', fh.read())                      # [groups] context_sources

    def test_what_it_refuses(self):
        sessions.new_group("fresh")
        for name in ("fresh", "a b", "", "../x"):
            with self.assertRaises(sessions.SessionError):
                sessions.new_group(name)


class AvailableTest(SessionsBase):
    """The harnesses a gatherer's start buttons offer: those config.toml has, whose command is installed."""

    def setUp(self):
        super().setUp()
        self.chat(None)

    def config(self, text):
        os.makedirs(platform_home.HOME, exist_ok=True)
        with open(os.path.join(platform_home.HOME, "config.toml"), "w") as fh:
            fh.write(text)

    def test_those_configured_whose_command_is_on_the_path(self):
        bin_dir = os.path.join(self.tmp.name, "bin")
        os.makedirs(bin_dir)
        for name in ("claude", "my-codex"):
            with open(os.path.join(bin_dir, name), "w") as fh:
                fh.write("#!/bin/sh\n")
            os.chmod(os.path.join(bin_dir, name), 0o755)
        env = {"PATH": bin_dir}
        self.assertEqual(sessions.available(env), ["claude"])          # no config.toml: the shipped commands
        self.config('[harnesses.claude]\ncommand = ["claude"]\n[harnesses.codex]\ncommand = ["my-codex"]\n')
        self.assertEqual(sessions.available(env), ["claude", "codex"])
        self.config('[harnesses.codex]\ncommand = "my-codex"\n')      # claude has no entry: ag cannot run it
        self.assertEqual(sessions.available(env), ["codex"])
        self.config('[harnesses.codex]\ncommand = ["my-codex"]\nenv = { PATH = "/nowhere" }\n')
        self.assertEqual(sessions.available(env), [])                   # its own PATH has none
        self.config('[context]\npolicy = "p"\n')                      # no [cli] yet: ag writes the shipped ones
        self.assertEqual(sessions.available(env), ["claude"])
        self.config('[start]\ngroup = "default"\n')                    # a [cli] with none
        self.assertEqual(sessions.available(env), [])
        self.config("[cli\n")
        self.assertEqual(sessions.available(env), [])


if __name__ == "__main__":
    unittest.main()
