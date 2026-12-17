"""An agent's terminal through AgentAPI (lighthouse/agents/service/handlers/terminal.py): opened, typed into, resized, and
what it prints read by where it ends -- each done with today's sessions.py, its refusals AgentAPI's. A fake ag runs in
each terminal (test_platform_sessions.py's); no real agent runs. (The system tier's agents.terminal, type and resize,
which call them: the platform's tests.)"""

import os
import sys
import unittest
import unittest.mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.execution import harnesses  # noqa: E402
from lighthouse.agents.model.errors import Invalid, Refused  # noqa: E402
from lighthouse.agents.service.handlers import AgentParts, LocalAgentAPI  # noqa: E402
from lighthouse.agents.model.agent import Agent  # noqa: E402
from lighthouse.agents.execution.runtime import sessions  # noqa: E402
from lighthouse.agents.knowledge import feed  # noqa: E402
from test_platform_sessions import SessionsBase  # noqa: E402



class TerminalBase(SessionsBase):
    """The sessions tests' home and fake ag, with LocalAgentAPI over their Sessions."""

    def setUp(self):
        super().setUp()
        self.api = LocalAgentAPI(AgentParts(sessions=self.s, hub=feed.Hub()))

    def screen(self, terminal):
        got = self.api.output_after(terminal, -1)
        return got[0].decode("utf-8", "replace") if got else ""

    def opened(self, cols=120, rows=32):
        agent = self.s.create("g", self.work, harness="claude").id
        self.assertEqual(self.api.open_terminal(agent, cols, rows), agent)        # its id the agent's
        self.until(lambda: "fake terminal" in self.screen(agent))
        return agent


@unittest.skipUnless(sessions.TERMINALS, "a terminal needs a Unix pseudo-terminal")
class TerminalCallsTest(TerminalBase):
    def test_an_agent_s_terminal_runs_its_harness_s_screen_in_the_size_asked(self):
        agent = self.opened(100, 30)
        self.assertIn("fake terminal 100x30 tty=True term=xterm-256color alt=1", self.screen(agent))   # classic screen
        row = self.api.session(agent)
        self.assertEqual((row["terminal"], row["status"], row["fullscreen"]), (True, "terminal", False))

    def test_full_screen_it_runs_the_screen_its_settings_choose(self):
        agent = self.s.create("g", self.work, harness="claude").id
        with unittest.mock.patch.dict(os.environ, harnesses.get("claude").screen_env(False)):
            self.api.open_terminal(agent, 100, 30, fullscreen=True)
        self.until(lambda: "fake terminal" in self.screen(agent))
        self.assertIn("fake terminal 100x30 tty=True term=xterm-256color alt=None", self.screen(agent))
        self.assertTrue(self.api.session(agent)["fullscreen"])

    def test_one_not_started_here_is_taken_in_by_its_group_first(self):
        agent = self.s.create("g", self.work, harness="claude").id
        with unittest.mock.patch.object(self.s, "adopt", return_value=Agent.from_session(self.api.session(agent))) as adopted, \
                unittest.mock.patch.object(self.s, "terminal") as started:
            self.assertEqual(self.api.open_terminal(agent, 80, 24, group="g"), agent)
        adopted.assert_called_once_with("g", agent)
        started.assert_called_once_with(agent, 80, 24, False)
        with self.assertRaisesRegex(Refused, "not a session of a gatherer"):
            self.api.open_terminal("not a channel", 80, 24, group="g")

    def test_what_is_typed_and_its_size_reach_it_and_what_it_prints_is_read_by_where_it_ends(self):
        agent = self.opened(100, 30)
        self.ready(agent)                                   # its harness started: Esc before is not typed (`at_start`)
        _, at, _, _ = self.api.output_after(agent, -1)
        self.api.type(agent, b"\x1b")                                       # Esc, as typed
        self.until(lambda: "[got ESC]" in self.screen(agent))
        out, end, reset, code = self.api.output_after(agent, at)
        self.assertFalse(reset)
        self.assertTrue(out.decode().startswith("[got ESC]\r\n"), out)
        self.assertIsNone(code)
        self.api.type(agent, "é".encode())
        self.until(lambda: "[got é]" in self.screen(agent))
        self.api.resize(agent, 90, 20)
        self.until(lambda: "[resized 90x20]" in self.screen(agent))
        self.assertTrue(self.api.output_after(agent, end + 10_000)[2])     # past its end: all that is kept again

    def test_a_reading_that_starts_over_has_its_full_screen_drawn_again(self):
        agent = self.opened()
        with unittest.mock.patch.object(self.s, "redraw") as redrawn:
            _, end, reset, _ = self.api.output_after(agent, -1)            # all that is kept: a start over
            self.assertTrue(reset)
            redrawn.assert_called_once_with(agent)
            redrawn.reset_mock()
            self.assertFalse(self.api.output_after(agent, end)[2])
            redrawn.assert_not_called()

    def test_its_end_is_read_with_its_exit_code_then_it_has_no_terminal(self):
        agent = self.opened()
        _, at, _, _ = self.api.output_after(agent, -1)
        self.api.type(agent, b"\x04")                                       # the fake ag exits on Ctrl+D
        got = self.api.output_after(agent, at, 5)                          # waited on as it ends
        while got is not None and got[3] is None:
            got = self.api.output_after(agent, got[1], 5)
        self.assertIsNotNone(got)
        self.assertEqual(got[3], 0)
        self.until(lambda: self.api.output_after(agent, -1) is None)

    def test_what_it_refuses(self):
        agent = self.s.create("g", self.work, harness="claude").id
        self.assertIsNone(self.api.output_after(agent, -1))                 # no terminal
        with self.assertRaisesRegex(Refused, "the session has no terminal open"):
            self.api.type(agent, b"x")
        with self.assertRaisesRegex(Refused, "the session has no terminal open"):
            self.api.resize(agent, 80, 24)
        with self.assertRaisesRegex(Invalid, "isn't UTF-8"):
            self.api.type(agent, b"\xff")
        with self.assertRaisesRegex(Refused, "no session nope started from the platform"):
            self.api.open_terminal("nope", 80, 24)
        with unittest.mock.patch.object(sessions, "TERMINALS", False):
            with self.assertRaisesRegex(Refused, "pseudo-terminal"):
                self.api.open_terminal(agent, 80, 24)


if __name__ == "__main__":
    unittest.main()
