"""The old no-token rule gone (DESIGN.md, "Step 32", 32.3a; execution/runtime/old_rule.py, run_tokens.py's rule):

    RuleTest        before the runs from before are listed, every run keeps the rule of before; once listed, a call
                    with no token is refused -- in plain words -- but for a run still on the old rule (waiting, kept),
                    not one that failed; listed once; a new run's token, or a discard, takes it off
    OutsideTest     which runs the agent service did not start are kept: open in the home (at work, or idle and
                    active lately), none closed, stale, started by it, or given a token
    DueTest         started again only once its turn is over -- never running, asking, in the background, starting,
                    with a message queued, or typed into lately (a draft in its box): put away, its terminal started
                    again at its size; a headless one put away for its next message; one whose terminal doesn't start
                    again listed failed, off the old rule; one that ended on its own, or a kept one that ended, dropped
    TakenTest       the agent service lists them as it first starts, before it answers any call
    RestartTest     on a real registry (a stand-in harness in terminals): a coordinator agent and its subagent from
                    before started again with tokens, their conversations resumed, its role and its lead untouched;
                    one at work left as it is
    ShellTest       `lighthouse <harness>` from a shell given its run's token at launch, its session named where its
                    arguments name none (Claude Code's `--session-id`; a channel for a harness that picks its own id)
    ListedTest      `lighthouse status`'s lines, and AgentAPI's `old_rule`
    StoredTest      (32.3c0) the runs launched before 32.3b1, whose registration holds their token: listed once as the
                    agent service first starts (live ones it holds), every other registration's token taken out at
                    once; none in a home from before run tokens; started again as the waiting ones are
                    -- never cutting a turn, a few at a time -- and not answered as said; their token taken out of
                    the registration as they end, or are put away to start again

Every test runs on a home of its own, never the user's."""

import os
import sqlite3
from contextlib import closing
import sys
import tempfile
import time
import unittest
from typing import Any, Dict, List, Optional
from unittest import mock

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(TESTS))
sys.path.insert(0, TESTS)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one

from lighthouse.agents import db  # noqa: E402
from lighthouse.agents.execution.harnesses import launching  # noqa: E402
from lighthouse.agents.execution.harnesses.launching import Launch, Run  # noqa: E402
from lighthouse.agents.execution.runtime import agents, old_rule, run_tokens  # noqa: E402
from lighthouse.agents.model.errors import Refused  # noqa: E402
from lighthouse.agents.protocols import agent_api  # noqa: E402
from lighthouse.agents.service import callers  # noqa: E402
from lighthouse.utils import run_token  # noqa: E402
from test_run_tokens import HomeBase, made  # noqa: E402


class RuleTest(HomeBase):
    """a1 and cx were given tokens; `old` runs from before (none); shell-1 runs outside the agent service."""

    def test_before_the_runs_from_before_are_listed_every_run_keeps_the_rule_of_before(self):
        self.assertFalse(old_rule.taken())
        self.assertIsNone(run_tokens.check("old", None))
        self.assertIsNone(run_tokens.check("never-run-here", None))

    def test_once_listed_no_token_is_refused_but_for_a_run_on_the_old_rule(self):
        self.assertTrue(old_rule.take({"old": "g"}, {"shell-1": "g"}))
        self.assertIsNone(run_tokens.check("old", None), "waiting: answered as said")
        self.assertIsNone(run_tokens.check("shell-1", None), "kept: answered as said")
        self.assertIsNone(run_tokens.check("shell", None), "an id's start naming it")
        with self.assertRaises(Refused) as refused:
            run_tokens.check("never-run-here", None)
        for words in ("never-run-here has no run token", "isn't one of the runs from before that keep the old rule",
                      "Its next message or terminal starts it again with one", "run the command in its own shell"):
            self.assertIn(words, str(refused.exception))
        with self.assertRaisesRegex(Refused, "a1's commands carry a1's own run token"):
            run_tokens.check("a1", None)                     # (given one: as before)
        self.assertEqual(run_tokens.check("a1", self.a1), "a1")
        old_rule.mark("old", old_rule.FAILED, "its terminal didn't start again")
        with self.assertRaisesRegex(Refused, "old has no run token"):
            run_tokens.check("old", None)                    # failed: no run of it live, so none on the old rule

    def test_the_hello_and_run_of_follow_it(self):
        old_rule.take({"old": "g"}, {})
        self.assertEqual(callers.run_of("old", None), agent_api.RunOf(agent="old", proven=False))
        with self.assertRaisesRegex(Refused, "has no run token"):
            callers.run_of("never-run-here", None)

    def test_listed_once(self):
        self.assertTrue(old_rule.take({"old": "g"}, {}))
        self.assertFalse(old_rule.take({"a1": "g"}, {"shell-1": "g"}))
        self.assertEqual([r["agent"] for r in old_rule.rows()], ["old"])

    def test_a_new_run_s_token_takes_it_off(self):
        old_rule.take({"old": "g"}, {})
        token = run_tokens.mint("old")
        self.assertEqual(old_rule.rows(), [])
        self.assertEqual(run_tokens.check("old", token), "old")
        with self.assertRaisesRegex(Refused, "old's commands carry old's own run token"):
            run_tokens.check("old", None)

    def test_a_discarded_agent_goes_off_it(self):
        old_rule.take({"old": "g"}, {})
        with db.transaction("sessions") as conn:
            agents.discard(conn, agents.get("old"))
        self.assertEqual(old_rule.rows(), [])


class OutsideTest(unittest.TestCase):
    def test_runs_the_agent_service_did_not_start_open_in_the_home_are_kept(self):
        now = 1_000_000.0
        home = [{"channel": "work", "group": "g", "status": "running", "last": now - 99_999},
                {"channel": "asks", "group": "g", "status": "asking", "last": None},
                {"channel": "lately", "group": "h", "status": "idle", "last": now - 60},
                {"channel": "stale", "group": "g", "status": "idle", "last": now - old_rule.RECENT - 1},
                {"channel": "closed", "group": "g", "status": "closed", "last": now},
                {"channel": "ours", "group": "g", "status": "running", "last": now},
                {"channel": "tokened", "group": "g", "status": "running", "last": now}]
        self.assertEqual(old_rule.outside(home, {"ours"}, {"tokened"}, now),
                         {"work": "g", "asks": "g", "lately": "h"})
        self.assertEqual(old_rule.live_tokenless(["a", "b", ""], {"b"}), {"a"})


class Stand:
    """old_rule.Due's functions, stood in for: each live run's facts, each agent's status, what was done."""

    def __init__(self):
        self.runs: Dict[str, Optional[Dict[str, Any]]] = {}
        self.status: Dict[str, Dict[str, Any]] = {}
        self.done: List[Any] = []
        self.refuse_put_away = False
        self.terminal_fails: Optional[str] = None
        self.unstored: List[str] = []

    def due(self) -> old_rule.Due:
        def put_away(agent, before):
            self.done.append(("put_away", agent))
            return not self.refuse_put_away

        def terminal(agent, cols, rows, fullscreen):
            if self.terminal_fails:
                from lighthouse.agents.execution.runtime.errors import SessionError
                raise SessionError(self.terminal_fails)
            self.done.append(("terminal", agent, cols, rows, fullscreen))
        return old_rule.Due(held=lambda a: self.runs.get(a), status=lambda g, a: self.status.get(a),
                            put_away=put_away, terminal=terminal, tokened=run_tokens.tokened,
                            unstore=self.unstored.append)


class DueTest(HomeBase):
    def setUp(self):
        super().setUp()
        self.t = Stand()
        old_rule.take({"old": "g"}, {})
        self.now = time.time()

    def term(self, **more):
        return {"terminal": True, "cols": 100, "rows": 30, "fullscreen": False, "starting": False, "queued": 0,
                "typed": None, **more}

    def test_a_turn_is_never_cut(self):
        self.t.runs["old"] = self.term()
        for status in ("running", "asking", "background", "closed"):
            with self.subTest(status):
                self.t.status["old"] = {"status": status}
                self.assertEqual(old_rule.due(self.t.due(), now=self.now), [])
        self.t.status["old"] = {"status": "idle"}
        for busy in ({"starting": True}, {"queued": 1}, {"typed": self.now - 5}):
            with self.subTest(busy):
                self.t.runs["old"] = self.term(**busy)
                self.assertEqual(old_rule.due(self.t.due(), now=self.now), [])
        self.assertEqual(self.t.done, [], "nothing put away")
        self.assertEqual(old_rule.exempt(), {"old"}, "waiting meanwhile: answered as said")

    def state(self):
        return {r["agent"]: (r["state"], r["why"]) for r in old_rule.rows()}

    def test_once_its_turn_is_over_its_terminal_is_started_again_as_it_was_and_followed_until_ready(self):
        self.t.runs["old"] = self.term(fullscreen=True, typed=self.now - 120)
        self.t.status["old"] = {"status": "idle"}
        self.assertEqual(old_rule.due(self.t.due(), now=self.now), ["old"])
        self.assertEqual(self.t.done, [("put_away", "old"), ("terminal", "old", 100, 30, True)])
        self.assertEqual(self.state()["old"][0], old_rule.STARTING, "coming up: not done yet")
        self.assertEqual(old_rule.exempt(), set(), "its new run has a token")
        self.t.runs["old"] = self.term(starting=True, ready=False, asks="")
        old_rule.due(self.t.due(), now=self.now)
        self.assertEqual(self.state()["old"][0], old_rule.STARTING)
        self.t.runs["old"] = self.term(ready=True, asks="")
        old_rule.due(self.t.due(), now=self.now)
        self.assertEqual(old_rule.rows(), [], "ready: off the list")

    def test_one_that_comes_back_at_a_menu_waits_on_the_user_until_it_is_answered(self):
        self.t.runs["old"] = self.term()
        self.t.status["old"] = {"status": "idle"}
        old_rule.due(self.t.due(), now=self.now)
        menu = "Update available! 0.169.1 -> 0.174.0 (its choices: Update now, Skip, Skip until next version)"
        self.t.runs["old"] = self.term(starting=True, ready=False, asks=menu)
        old_rule.due(self.t.due(), now=self.now)
        self.assertEqual(self.state()["old"], (old_rule.ASKING, f"waiting on you: answer it in its Chat or its terminal -- {menu}"))
        old_rule.due(self.t.due(), now=self.now)
        self.assertEqual(self.state()["old"][0], old_rule.ASKING, "not counted as started again at the menu")
        self.t.runs["old"] = self.term(ready=True, asks="")
        old_rule.due(self.t.due(), now=self.now)
        self.assertEqual(old_rule.rows(), [], "answered and ready: off the list")

    def test_one_not_ready_long_after_or_ended_as_it_starts_is_said(self):
        self.t.runs["old"] = self.term()
        self.t.status["old"] = {"status": "idle"}
        old_rule.due(self.t.due(), now=self.now)
        self.t.runs["old"] = self.term(starting=True, ready=False, asks="")
        old_rule.due(self.t.due(), now=self.now + old_rule.START_WAIT + 5)
        self.assertEqual(self.state()["old"][0], old_rule.ASKING)
        self.assertIn("look at its terminal", self.state()["old"][1])
        self.t.runs["old"] = None
        old_rule.due(self.t.due(), now=self.now)
        self.assertEqual(self.state()["old"][0], old_rule.FAILED)
        self.assertIn("its terminal ended as it started again", self.state()["old"][1])

    def test_a_few_at_a_time(self):
        db._made.clear()
        with db.transaction(old_rule.TABLE, old_rule.TAKEN) as conn:
            conn.execute("DELETE FROM old_rule")
            conn.execute("DELETE FROM old_rule_taken")
        many = [f"run{i}" for i in range(5)]
        old_rule.take({a: "g" for a in many}, {})
        for a in many:
            self.t.runs[a] = self.term()
            self.t.status[a] = {"status": "idle"}
        started: List[str] = []
        for _ in range(4):
            started += old_rule.due(self.t.due(), now=self.now)
        self.assertEqual(len(started), old_rule.AT_ONCE, "one a look, AT_ONCE at most coming up")
        self.t.runs[started[0]] = self.term(ready=True, asks="")
        started += old_rule.due(self.t.due(), now=self.now)
        self.assertEqual(len(started), old_rule.AT_ONCE + 1, "one ready: one more")

    def test_a_run_in_error_is_over_too(self):
        self.t.runs["old"] = self.term()
        self.t.status["old"] = {"status": "error"}
        self.assertEqual(old_rule.due(self.t.due(), now=self.now), ["old"])

    def test_a_headless_run_is_put_away_its_next_message_resumes_it(self):
        self.t.runs["old"] = {"terminal": False, "starting": False, "queued": 0, "typed": None}
        self.t.status["old"] = {"status": "idle"}
        self.assertEqual(old_rule.due(self.t.due(), now=self.now), ["old"])
        self.assertEqual(self.t.done, [("put_away", "old")])
        self.assertEqual(old_rule.rows(), [])

    def test_one_whose_terminal_doesn_t_start_again_is_listed_failed_off_the_old_rule(self):
        self.t.runs["old"] = self.term()
        self.t.status["old"] = {"status": "idle"}
        self.t.terminal_fails = "claude is not installed"
        old_rule.due(self.t.due(), now=self.now)
        [row] = old_rule.rows()
        self.assertEqual(row["state"], old_rule.FAILED)
        self.assertIn("its terminal didn't start again: claude is not installed", row["why"])
        self.assertEqual(old_rule.exempt(), set())
        self.t.terminal_fails = None
        self.assertEqual(old_rule.due(self.t.due(), now=self.now), [], "not tried again by the rule: by the user")

    def test_one_put_away_refused_waits_for_the_next_look(self):
        self.t.runs["old"] = self.term()
        self.t.status["old"] = {"status": "idle"}
        self.t.refuse_put_away = True
        self.assertEqual(old_rule.due(self.t.due(), now=self.now), [])
        self.assertEqual(old_rule.exempt(), {"old"})

    def test_one_that_ended_on_its_own_goes_off_it(self):
        self.t.runs["old"] = None
        old_rule.due(self.t.due(), now=self.now)
        self.assertEqual(old_rule.rows(), [])

    def test_a_kept_run_goes_off_once_closed_or_stale(self):
        db._made.clear()
        with db.transaction(old_rule.TABLE, old_rule.TAKEN) as conn:
            conn.execute("DELETE FROM old_rule_taken")
        old_rule.take({}, {"shell-1": "g", "shell-2": "g", "shell-3": "g"})
        self.t.runs["old"] = self.term()
        self.t.status.update({"old": {"status": "running"},"shell-1": {"status": "closed"},
                              "shell-2": {"status": "idle", "last": self.now - old_rule.RECENT - 5},
                              "shell-3": {"status": "running", "last": self.now}})
        old_rule.due(self.t.due(), now=self.now)
        self.assertEqual({r["agent"] for r in old_rule.rows()}, {"old", "shell-3"})


class TakenTest(HomeBase):
    """The agent service lists them as it first starts (process.py's `_old_rule`)."""

    def test_the_agent_service_lists_them_once(self):
        from lighthouse.agents.service import process as agent_daemon
        now = time.time()
        home = {"gatherers": [{"name": "g", "agents": [
            {"channel": "old", "status": "idle", "last": now},
            {"channel": "a1", "status": "running", "last": now},
            {"channel": "shell-1", "status": "running", "last": now},
            {"channel": "shell-stale", "status": "idle", "last": now - old_rule.RECENT - 1}]}]}

        class Execution:
            @staticmethod
            def live():
                return ["old", "a1"]
        local = mock.Mock()
        local.parts.sessions = object()
        local.parts.execution = Execution()
        local.home_agents.return_value = home
        said: List[str] = []
        daemon = agent_daemon.Daemon(self.tmp.name)
        daemon.local = local
        with mock.patch.object(agent_daemon, "say", said.append):
            daemon._old_rule()
            daemon._old_rule()
        self.assertEqual({(r["agent"], r["state"]) for r in old_rule.rows()},
                         {("old", old_rule.WAITING), ("shell-1", old_rule.KEPT)})
        self.assertEqual(len(said), 1, said)
        self.assertIn("1 run(s) from before are started again with one once their turn is over", said[0])
        self.assertEqual(local.home_agents.call_count, 1, "once")


class ListedTest(HomeBase):
    """`lighthouse status`'s lines, as the home's agent service answers AgentAPI's `old_rule` (served as it serves it)."""

    def test_lighthouse_status_says_them_as_the_agent_service_answers_them(self):
        from lighthouse.agents.service import process as agent_daemon
        from lighthouse.agents.service.handlers.agents import AgentsCalls
        from lighthouse.cli import platform as cli
        from lighthouse.core import home as homes
        path = os.path.join(self.tmp.name, "a.sock")
        with mock.patch.object(homes, "agents_socket", lambda _home: path):
            self.assertEqual(cli.old_rule_lines(self.tmp.name), [], "no agent service: nothing said, none started")
            with mock.patch.object(agent_daemon, "say", lambda _text: None):
                daemon = agent_daemon.Daemon(self.tmp.name)
                daemon.local = type("Local", (), {"old_rule": lambda me: AgentsCalls.old_rule(me)})()
                server = daemon._server(path)
                self.addCleanup(server.stop, 0.5)
            self.assertEqual(cli.old_rule_lines(self.tmp.name), [], "none on the old rule")
            old_rule.take({"old": "g"}, {"shell-1": "g"})
            lines = cli.old_rule_lines(self.tmp.name)
        self.assertEqual(lines[0].split(), ["run", "tokens:", "2", "run(s)", "from", "before", "run", "tokens",
                                            "(32.3a):"])
        self.assertIn("old (g): started again with a run token once its turn is over", lines[1])
        self.assertIn("shell-1 (g): keeps the old rule until it ends -- started outside Lighthouse's agent service",
                      lines[2])


class _Launcher:
    """A harness's launch, stood in for: the session its arguments name, as Claude Code's (`--session-id`)."""

    label = "A harness"

    def __init__(self, picks: bool = False, names: bool = True):
        self.picks_session_id, self.names = picks, names
        self.launched: List[Any] = []

    def launch(self, run, section, home):
        self.launched.append((list(run.args), run.channel))
        session = run.args[run.args.index("--session-id") + 1] if "--session-id" in run.args else None
        return Launch(["h", *run.args], dict(run.env), [], None if self.picks_session_id else session)

    def named_session(self, args, session, env, cwd):
        return ["--session-id", session, *args] if self.names else None


class ShellTest(HomeBase):
    def run_of(self, args):
        return Run(list(args), ["h"], {"PATH": "/bin"}, "g", self.tmp.name, pid=os.getpid())

    def tokened(self, h, run):
        out = h.launch(run, {}, self.tmp.name)
        return launching._tokened(h, run, {}, self.tmp.name, out)

    def test_a_session_its_arguments_name_is_given_a_token(self):
        h = _Launcher()
        out = self.tokened(h, self.run_of(["--session-id", "s-1"]))
        self.assertEqual(out.env["LIGHTHOUSE_AGENT"], "s-1")
        self.assertEqual(run_tokens.check("s-1", out.env[run_token.VAR]), "s-1")
        self.assertEqual(len(h.launched), 1, "launched once")

    def test_a_new_session_is_named_first(self):
        h = _Launcher()
        out = self.tokened(h, self.run_of(["--model", "haiku"]))
        own = out.env["LIGHTHOUSE_AGENT"]
        self.assertEqual(h.launched[-1][0], ["--session-id", own, "--model", "haiku"])
        self.assertEqual(run_tokens.agent_of(out.env[run_token.VAR]), own)

    def test_a_harness_that_picks_its_own_id_is_kept_under_a_channel_of_the_run_s(self):
        h = _Launcher(picks=True)
        run = self.run_of([])
        out = self.tokened(h, run)
        self.assertTrue(run.channel)
        self.assertEqual(h.launched[-1], ([], run.channel))
        self.assertEqual(out.env["LIGHTHOUSE_AGENT"], run.channel)
        self.assertEqual(run_tokens.agent_of(out.env[run_token.VAR]), run.channel)

    def test_one_that_can_t_be_named_runs_with_no_token_and_says_so(self):
        out = self.tokened(_Launcher(names=False), self.run_of([]))
        self.assertNotIn(run_token.VAR, out.env)
        self.assertIn("can't be told one), so its run has no run token", out.warnings[-1])

    def test_claude_code_is_told_a_new_session_s_id_and_nothing_where_its_arguments_name_one(self):
        from lighthouse.agents.execution.harnesses.claude.launcher import ClaudeLauncher
        c = ClaudeLauncher()
        env, cwd = {"HOME": self.tmp.name, "CLAUDE_CONFIG_DIR": self.tmp.name}, self.tmp.name
        old = "0b1c2d3e-0000-4000-8000-000000000000"
        self.assertEqual(c.named_session(["-p", "hi"], "s-9", env, cwd), ["--session-id", "s-9", "-p", "hi"])
        self.assertEqual(c.named_session(["--resume", old, "--fork-session"], "s-9", env, cwd),
                         ["--session-id", "s-9", "--resume", old, "--fork-session"], "a fork: kept under the id given")
        from lighthouse.agents.execution.harnesses.claude.launcher import session_args
        self.assertEqual(session_args(["--resume", old, "--fork-session", "--session-id", "s-2"], env, cwd)[1], "s-2")
        for named in (["--session-id", "s-1"], ["--resume", old], ["--resume", old, "--fork-session", "--session-id",
                                                                   "s-2"], ["--resume"]):
            with self.subTest(named):
                self.assertIsNone(c.named_session(named, "s-9", env, cwd))


class RestartTest(unittest.TestCase):
    """On a real registry, a stand-in harness in terminals (test_platform_sessions' SessionsBase)."""

    def test_a_coordinator_and_its_subagent_from_before_start_again_with_tokens_as_they_were(self):
        from test_platform_sessions import SessionsBase

        class Case(SessionsBase):
            def runTest(inner):
                inner.check()

            def check(inner):
                s = inner.s
                lead = s.create("g", inner.work, harness="claude").id
                sub = s.create("g", inner.work, harness="claude").id
                busy = s.create("g", inner.work, harness="claude").id
                s.set_role(lead, "coordinator")
                for sid in (lead, sub, busy):
                    s.terminal(sid, 100, 30)
                    inner.until(lambda sid=sid: inner.term(sid) is not None and inner.term(sid).pid)
                    inner.term(sid).ready = True
                before = {sid: inner.term(sid).pid for sid in (lead, sub, busy)}
                import json
                from lighthouse.agents.execution import harnesses
                for sid in (lead, sub, busy):                          # Claude Code's record of each: it has run
                    record = os.path.join(inner.claude, "projects", harnesses.claude.record.project_key(inner.work),
                                          sid + ".jsonl")
                    os.makedirs(os.path.dirname(record), exist_ok=True)
                    with open(record, "w") as fh:
                        fh.write(json.dumps({"type": "user", "sessionId": sid}) + "\n")
                with closing(sqlite3.connect(db.path())) as conn, conn:   # their runs from before: no token
                    conn.execute("DELETE FROM run_tokens")
                inner.assertTrue(old_rule.take({lead: "g", sub: "g", busy: "g"}, {}))
                status = {lead: "idle", sub: "idle", busy: "running"}
                due = old_rule.Due(held=s.run_now, status=lambda g, a: {"status": status[a]}, put_away=s.put_away,
                                   terminal=lambda a, c, r, f: s.terminal(a, c, r, f), tokened=run_tokens.tokened)
                done: List[str] = []
                for _ in range(6):                                     # one a look; each followed until ready
                    done += old_rule.due(due, now=time.time() + 60)
                    for sid in done:
                        inner.until(lambda sid=sid: inner.term(sid) is not None and inner.term(sid).pid != before[sid])
                        inner.term(sid).ready = True                   # (its message box seen: the stand-in draws none)
                inner.assertEqual(sorted(done), sorted([lead, sub]))
                inner.assertEqual(run_tokens.tokened([lead, sub, busy]), {lead, sub})
                inner.assertEqual(inner.term(busy).pid, before[busy], "at work: left as it is")
                inner.assertEqual([r["agent"] for r in old_rule.rows()], [busy])
                inner.assertEqual(agents.get(lead).role, "coordinator", "its role kept")
                inner.assertEqual({lead, sub, busy} <= {a.id for a in agents.every()}, True, "the same agents")
                from lighthouse.agents.execution.runtime import sessions
                for sid in (lead, sub):
                    with open(sessions.log_path(sid)) as fh:
                        launched = [line for line in fh if " launched " in line]
                    inner.assertNotIn("--resume", launched[0], "its first run")
                    inner.assertIn(f"--resume {sid}", launched[-1], "its conversation resumed")

        result = unittest.TestResult()
        Case().run(result)
        self.assertEqual(result.errors + result.failures, [], [t for _, t in result.errors + result.failures])

    def test_one_started_again_quiet_at_its_box_reads_as_ready(self):
        """Its terminal draws its message box and prints nothing more -- as a harness idle at its box -- before and
        after it is started again: read as started READY_SECONDS on (runner.py's `run_now` reads it again), not
        "starting" -- so started again, and off the list once followed. Nothing set by hand."""
        from test_platform_sessions import SessionsBase
        from lighthouse.agents.execution.runtime.drivers import terminal

        class Case(SessionsBase):
            def runTest(inner):
                inner.check()

            def check(inner):
                s = inner.s
                sid = s.create("g", inner.work, harness="claude").id
                s.terminal(sid, 100, 30)
                inner.until(lambda: inner.term(sid) is not None and inner.term(sid).pid)
                inner.until(lambda: s.run_now(sid)["ready"])          # its box drawn, quiet since: started
                before = inner.term(sid).pid
                import json
                from lighthouse.agents.execution import harnesses
                record = os.path.join(inner.claude, "projects", harnesses.claude.record.project_key(inner.work),
                                      sid + ".jsonl")
                os.makedirs(os.path.dirname(record), exist_ok=True)
                with open(record, "w") as fh:                           # Claude Code's record of it: it has run
                    fh.write(json.dumps({"type": "user", "sessionId": sid}) + "\n")
                with closing(sqlite3.connect(db.path())) as conn, conn:   # its run from before: no token
                    conn.execute("DELETE FROM run_tokens")
                inner.assertTrue(old_rule.take({sid: "g"}, {}))
                due = old_rule.Due(held=s.run_now, status=lambda g, a: {"status": "idle"}, put_away=s.put_away,
                                   terminal=lambda a, c, r, f: s.terminal(a, c, r, f), tokened=run_tokens.tokened)
                inner.assertEqual(old_rule.due(due, now=time.time() + 60), [sid])
                inner.until(lambda: inner.term(sid) is not None and inner.term(sid).pid != before)
                inner.until(lambda: b"fake terminal" in (s.output(sid, -1) or [b""])[0])
                inner.assertEqual([r["state"] for r in old_rule.rows()], [old_rule.STARTING])
                time.sleep(terminal.READY_SECONDS + 0.3)                # quiet: nothing it prints reads it
                inner.assertFalse(inner.term(sid).ready)
                run = s.run_now(sid)
                inner.assertEqual((run["starting"], run["ready"]), (False, True))
                old_rule.due(due, now=time.time() + 60)                  # followed: ready, off the list
                inner.assertEqual(old_rule.rows(), [])

        result = unittest.TestResult()
        Case().run(result)
        self.assertEqual(result.errors + result.failures, [], [t for _, t in result.errors + result.failures])


if __name__ == "__main__":
    unittest.main()

class StoredTest(HomeBase):
    """(32.3c0) Runs launched between 32.2b and 32.3b1: their registration (harnesses/executor.py's) holds their token."""

    def setUp(self):
        super().setUp()
        self.t = Stand()
        self.now = time.time()

    def registered(self, agent: str, token: Optional[str] = None) -> None:
        """`agent`'s registration as its launch wrote it: before 32.3b1 with its token, before 32.2b with none."""
        import json
        from lighthouse.agents.execution.harnesses import executor
        from lighthouse.agents.execution.harnesses.executor import Machine
        path = executor._path(self.tmp.name, agent)
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        env = {"LIGHTHOUSE_AGENT": agent, **({run_token.VAR: token} if token else {})}
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(Machine(agent=agent, url=f"http://127.0.0.1:9/mcp/{agent}", prefix="executor_",
                              cwd=self.tmp.name, harness="claude", env=env).as_dict(), fh)

    def daemon(self, live: List[str]):
        from lighthouse.agents.service import process as agent_daemon

        class Execution:
            @staticmethod
            def live():
                return list(live)
        local = mock.Mock()
        local.parts.sessions = object()
        local.parts.execution = Execution()
        local.home_agents.return_value = {"gatherers": [{"name": "g", "agents": [
            {"channel": a, "status": "idle", "last": self.now} for a in live]}]}
        daemon = agent_daemon.Daemon(self.tmp.name)
        daemon.local = local
        return agent_daemon, daemon

    def test_the_agent_service_lists_the_live_ones_once_and_takes_the_rest_s_token_out(self):
        from lighthouse.agents.execution.harnesses import executor
        self.registered("a1", self.a1)                # live: listed
        self.registered("cx", self.cx)                # no run of it live: its token taken out at once
        self.registered("old")                        # from before run tokens: 32.3a's
        agent_daemon, daemon = self.daemon(["a1", "old"])
        said: List[str] = []
        with mock.patch.object(agent_daemon, "say", said.append):
            daemon._old_rule()
            daemon._stored()
            daemon._stored()
        self.assertEqual({(r["agent"], r["state"]) for r in old_rule.rows()},
                         {("old", old_rule.WAITING), ("a1", old_rule.STORED)})
        self.assertEqual(executor.stored(self.tmp.name), ["a1"], "only the listed live one keeps it, for the relay")
        cx = executor.registered(self.tmp.name, "cx")
        assert cx is not None
        self.assertNotIn(run_token.VAR, cx.env, "its token out")
        self.assertEqual(cx.url, "http://127.0.0.1:9/mcp/cx", "the rest of it kept")
        self.assertEqual(old_rule.exempt(), {"old"}, "a stored one is not answered as said: it has a token")
        self.assertEqual(len([s for s in said if "registration" in s]), 1, said)

    def test_a_home_from_before_run_tokens_lists_none(self):
        """A home never updated past 32.2b: no run has a token, no registration holds one. 32.3a lists every live run,
        32.3c0 none; and their launches under 32.3a's restart write no token either."""
        from lighthouse.agents.execution.harnesses import executor
        from lighthouse.agents.execution.harnesses.executor import Machine
        with db.transaction(run_tokens.TABLE) as conn:
            conn.execute(f"DELETE FROM {run_tokens.TABLE}")
        for agent in ("a1", "cx", "old"):
            self.registered(agent)
        agent_daemon, daemon = self.daemon(["a1", "cx", "old"])
        said: List[str] = []
        with mock.patch.object(agent_daemon, "say", said.append):
            daemon._old_rule()
            daemon._stored()
        self.assertEqual({(r["agent"], r["state"]) for r in old_rule.rows()},
                         {(a, old_rule.WAITING) for a in ("a1", "cx", "old")})
        self.assertTrue(old_rule.stored_taken())
        self.assertEqual(executor.stored(self.tmp.name), [])
        self.assertEqual([s for s in said if "registration" in s], [], said)
        executor.register(self.tmp.name, Machine(agent="a1", url="http://127.0.0.1:9/mcp/a1", prefix="executor_",
                                                 cwd=self.tmp.name, env={run_token.VAR: run_tokens.mint("a1")}))
        self.assertEqual(executor.stored(self.tmp.name), [], "started again with a token: none in its registration")

    def term(self, **more):
        return {"terminal": True, "cols": 100, "rows": 30, "fullscreen": False, "starting": False, "queued": 0,
                "typed": None, **more}

    def test_started_again_as_a_waiting_one_is_never_cutting_a_turn(self):
        old_rule.take_stored({"a1": "g"})
        self.t.runs["a1"] = self.term()
        for status in ("running", "asking", "background"):
            self.t.status["a1"] = {"status": status}
            self.assertEqual(old_rule.due(self.t.due(), now=self.now), [], status)
        self.t.runs["a1"] = self.term(typed=self.now - 5)
        self.t.status["a1"] = {"status": "idle"}
        self.assertEqual(old_rule.due(self.t.due(), now=self.now), [], "a draft in its box")
        self.assertEqual((self.t.done, self.t.unstored), ([], []))
        self.t.runs["a1"] = self.term()
        self.assertEqual(old_rule.due(self.t.due(), now=self.now), ["a1"])
        self.assertEqual(self.t.done, [("put_away", "a1"), ("terminal", "a1", 100, 30, False)])
        self.assertEqual(self.t.unstored, ["a1"], "its token out of the registration its new launch writes over")
        self.assertEqual({r["agent"]: r["state"] for r in old_rule.rows()}, {"a1": old_rule.STARTING})

    def test_a_few_at_a_time_with_the_waiting_ones(self):
        old_rule.take({"old": "g"}, {})
        old_rule.take_stored({"a1": "g", "cx": "g"})
        for agent in ("old", "a1", "cx"):
            self.t.runs[agent] = self.term()
            self.t.status[agent] = {"status": "idle"}
        started = old_rule.due(self.t.due(), now=self.now) + old_rule.due(self.t.due(), now=self.now)
        self.assertEqual(len(started), old_rule.AT_ONCE)
        self.assertEqual(old_rule.due(self.t.due(), now=self.now), [], "AT_ONCE coming up: the next waits")

    def test_one_that_ended_on_its_own_goes_off_it_its_token_taken_out(self):
        old_rule.take_stored({"a1": "g"})
        self.t.runs["a1"] = None
        old_rule.due(self.t.due(), now=self.now)
        self.assertEqual((old_rule.rows(), self.t.unstored), ([], ["a1"]))

    def test_listed_once(self):
        self.assertTrue(old_rule.take_stored({"a1": "g"}))
        self.assertFalse(old_rule.take_stored({"cx": "g"}))
        self.assertEqual([r["agent"] for r in old_rule.rows()], ["a1"])

    def test_lighthouse_status_and_the_update_card_say_it(self):
        from lighthouse.cli import platform as cli_platform
        self.assertIn(old_rule.STORED, cli_platform.OLD_RULE_SAID)
